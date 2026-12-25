"""Worker process: does the heavy work outside the window, so the app never freezes and a crash loses at most one piece.

Input is one JSON file, output is one JSON object per line on stdout (see docs/en/ARCHITECTURE.md)."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from fractions import Fraction
from math import ceil
from pathlib import Path

import cv2
import numpy as np

from ..engines.registry import ENGINES, create_engine
from ..media.probe import NO_WINDOW, VideoInfo, probe
from ..media.video_io import VideoWriter, bars_above, conformed_count, read_frames, read_gray, useful_height
from ..pipeline.renderer import Look, Renderer, Studio, measure_presenter
from ..engines.common import EdgeFusion
from .chunks import AlphaStore, GrayWriter, Layout, join_segments, load_cuts, load_state, save_cuts, save_state, settle
from .flow import Cancelled, Control, JobError, Memory, Progress, die_together, emit, keep_awake, stage
from .logs import setup_logging

log = logging.getLogger("printivo.worker")
THREADS = max(2, min(8, (os.cpu_count() or 4) // 2))


def fingerprint(path: str | Path) -> str:
    st = Path(path).stat()
    return hashlib.sha1(f"{Path(path).resolve()}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:16]


def even(x: float) -> int:
    return int(round(x / 2) * 2)


def need_space(folder: Path, bytes_needed: float) -> None:
    free = shutil.disk_usage(folder).free
    if free < bytes_needed + 2e9:
        raise JobError("err_disk", json.dumps({"need_gb": round((bytes_needed + 2e9) / 1e9, 1), "free_gb": round(free / 1e9, 1)}))


def small_presenter(frame: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """The presenter alone in a 160 px grey picture, for the check of the finished file."""
    size = (160, 90)
    grey = cv2.cvtColor(cv2.resize(frame, size, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
    return (grey * (cv2.resize(alpha, size, interpolation=cv2.INTER_AREA) / np.float32(255)) + 0.5).astype(np.uint8)


class Cut:
    """Travels through the stages behind the last picture of a piece and collects their memory at exactly this place, so that the
    pictures flow on without a stop and the next piece, today or after a restart, continues without a visible seam."""

    def __init__(self, i: int, n: int):
        self.i, self.n, self.state, self.writers, self.rows = i, n, {}, {}, []

    def keep(self, name: str, state: dict) -> None:
        self.state.setdefault(name, {}).update({k: np.array(v) for k, v in state.items()})          # copies: the stages go on at once


def runs(pieces: list[int], same=lambda i: None) -> list[list[int]]:
    """Neighbours that can be made in one go."""
    out: list[list[int]] = []
    for i in pieces:
        if out and out[-1][-1] == i - 1 and same(i) == same(i - 1):
            out[-1].append(i)
        else:
            out.append([i])
    return out


class ProjectLock:
    """One worker per project. A worker whose window was ended may still be saving its place when the next one begins."""

    def __init__(self, folder: Path, seconds: float = 45.0):
        self.file, self.seconds, self.h = folder / "work.lock", seconds, None

    def __enter__(self) -> "ProjectLock":
        if sys.platform != "win32":
            return self
        import msvcrt
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.h, end = open(self.file, "a+b"), time.monotonic() + self.seconds
        while True:
            try:
                self.h.seek(0)
                msvcrt.locking(self.h.fileno(), msvcrt.LK_NBLCK, 1)              # Windows opens it again when the program ends for any reason
                return self
            except OSError:
                if time.monotonic() > end:
                    raise JobError("err_project_in_use", str(self.file)) from None
                time.sleep(0.3)

    def __exit__(self, *_) -> None:
        if self.h:
            self.h.close()


class Job:
    EXPORT = 120                                                       # pictures per piece of the finished film

    def __init__(self, data: dict, control: Control):
        self.d, self.control = data, control
        self.memory = Memory()
        self._open: set = set()                                        # files that are being written
        self.project = Path(data["project_dir"])
        if not Path(data["source"]).exists():
            raise JobError("err_source_missing", data["source"])
        self.info: VideoInfo = probe(data["source"])
        self.fps: Fraction = self.info.nominal_fps
        self.models = Path(data["models"])
        self.look = Look.from_dict(data.get("look"))
        self.ah = useful_height(self.info.width, self.info.height, int(data.get("alpha_height", 1080)))
        self.aw = even(self.ah * 16 / 9)
        self.source_id = fingerprint(data["source"])

    # --- shared pieces ---------------------------------------------------------------------------------------
    def engine(self, key: str | None = None, **options):
        key = key or self.d["engine"]
        try:
            eng = create_engine(key, self.models, **options)
        except FileNotFoundError as exc:
            raise JobError("err_model_missing", str(exc)) from exc
        except Exception as exc:                                       # graphics driver refused the model
            log.warning("GPU start failed, using the processor: %s", exc)
            emit(type="note", key="note_cpu_fallback", detail=str(exc)[:300])
            eng = create_engine(key, self.models, prefer_gpu=False, **options)
        else:
            if getattr(eng, "device_name", "").startswith("CPU"):       # ONNX Runtime changes to the processor on its own
                emit(type="note", key="note_cpu_fallback", detail="")
        emit(type="device", engine=key, device=getattr(eng, "device_name", ""))
        return eng

    def presenter(self) -> list[float] | None:
        f = self.project / "presenter.json"
        return json.loads(f.read_text("utf-8")) if f.exists() else None

    def keep_presenter(self, frame: np.ndarray, alpha: np.ndarray) -> list[float] | None:
        value = measure_presenter(frame, alpha)
        if value:
            (self.project / "presenter.json").write_text(json.dumps(value), "utf-8")
        return value

    def corrections(self):
        folder = self.project / "corrections"
        if not folder.exists() or not any(folder.iterdir()):
            return None
        from ..pipeline.corrections import CorrectionSet
        return CorrectionSet.load(folder)

    def studio(self, w: int, h: int, first: int = 0, fps: Fraction | None = None) -> Studio:
        path = self.d.get("studio")
        if not path or not Path(path).exists():
            raise JobError("err_studio_missing", str(path))
        return Studio(path, w, h, self.look, fps or self.fps, first)

    def renderer(self, w: int, h: int, studio: Studio | None, ah: int, alpha_output: bool = False) -> Renderer:
        ah = min(ah, h)
        aw = even(ah * 16 / 9)
        try:
            return Renderer(w, h, aw, ah, self.look, studio, self.presenter(), self.models, alpha_output)
        except Exception as exc:
            log.warning("GPU render failed, using the processor: %s", exc)
            emit(type="note", key="note_cpu_fallback", detail=str(exc)[:300])
            return Renderer(w, h, aw, ah, self.look, studio, self.presenter(), self.models, alpha_output, prefer_gpu=False)

    def _smooth_file(self, store: AlphaStore, repairs: list, i: int) -> Path | None:
        """Where piece i is kept after repairs and smoothing. None: nothing is changed, the matte itself is the result."""
        marks = self._marks(store, repairs, i)
        if self.look.temporal <= 0 and not any(r[2].startswith("c") for r in marks):
            return None
        return store.dir / f"smooth_{i:05d}_{self._name(store.layout, i, [self.look.temporal, marks])}.mkv"

    @staticmethod
    def _marks(store: AlphaStore, repairs: list, i: int) -> list:
        """The repairs that touch piece i."""
        lo, hi = store.first + store.layout.starts[i], store.first + store.layout.starts[i + 1]
        return [r for r in repairs if r[0] < hi and r[1] > lo]

    @staticmethod
    def _name(layout: Layout, i: int, what) -> str:
        """Short name of what is in a piece. A piece that lies elsewhere because of an earlier stop is another piece."""
        raw = json.dumps(what if layout.regular(i) else [what, layout.starts[i], layout.size(i)])
        return hashlib.sha1(raw.encode()).hexdigest()[:8]

    # --- the pictures of several pieces in one go -----------------------------------------------------------------
    def _opened(self, writer):
        self._open.add(writer)
        return writer

    def _closed(self, writer) -> None:
        self._open.discard(writer)
        writer.close()

    def _dropped(self, *writers) -> None:
        for w in writers:
            if w is not None:
                self._open.discard(w)
                w.abort()

    def _with_cuts(self, source, layout: Layout, run: list[int]):
        """source, with a Cut behind each piece. When the work is stopped, or the memory of the computer is nearly full, the
        piece ends at this picture and nothing more is begun."""
        for i in run:
            for k in range(layout.size(i)):
                if self.control.stopping() or self.memory.low():
                    if k:
                        yield Cut(i, k)
                    return
                x = next(source, None)
                if x is None:
                    raise JobError("err_frames", f"piece {i}: {k} of {layout.size(i)} frames decoded")
                yield x
            yield Cut(i, layout.size(i))

    def _finish(self, pictures, begin, commit) -> None:
        """Writes the pictures of a run. Finished pieces are closed and saved beside the work on the next one.
        begin(k) opens the film of the k-th piece of the run; commit(cut, film) saves a piece."""
        self.control.soft = True
        saving, k, film = [], 0, None
        try:
            with ThreadPoolExecutor(1, thread_name_prefix="save") as pool:
                try:
                    for x in pictures:
                        if isinstance(x, Cut):
                            saving.append(pool.submit(commit, x, film))
                            k, film = k + 1, None
                            while len(saving) > (0 if self.memory.lean else 1):           # not more than one piece behind
                                saving.pop(0).result()
                            continue
                        if film is None:
                            film = self._opened(begin(k))
                        yield film, x
                finally:
                    getattr(pictures, "close", lambda: None)()
                    for f in saving:
                        f.result()
        finally:
            self.control.soft = False
            for w in list(self._open):                                     # after an error: half pieces do not stay
                self._dropped(w)

    @staticmethod
    def _end(*things) -> None:
        for x in things:
            try:
                if x is not None:
                    x.close()
            except ValueError:                                             # its thread is still inside; it ends with the process
                log.info("a reader was still busy")

    def _pause_for_memory(self) -> None:
        """Between two runs. A stopped job ends here, with everything saved."""
        if self.control.stop.is_set():
            raise Cancelled()
        if self.memory.is_low:
            self.memory.wait(self.control)

    # --- preview and full processing ----------------------------------------------------------------------------
    def process(self, preview: bool) -> dict:
        total = conformed_count(self.info)
        first = min(max(0, int(self.d.get("start", 0))), max(0, total - 1)) if preview else 0
        count = min(int(self.d["count"]), total - first) if preview else total
        base = self.project / ("preview" if preview else "full")
        cloud = self.d.get("alpha_ready")                              # mattes delivered by a cloud provider
        if not preview and not cloud:
            need_space(self.project, count * (self.aw * self.ah * 0.06 + self.tile()[0] * self.tile()[1] * 3 * 0.012))
        meta = dict(source=self.source_id, engine=self.d["engine"], width=self.aw, height=self.ah, first=first, count=count,
                    options=self.d.get("engine_options", {}), **({"bottom": True} if bars_above(self.info) else {}))
        store = AlphaStore(base / "alpha") if cloud else AlphaStore.create(base / "alpha", **meta)
        if cloud:                                                      # the size that was ordered, even if the setting changed meanwhile
            if not store.complete:
                raise JobError("err_not_processed")
            self._like(store)
        return self._matte_and_pack(store, base, "preview" if preview else "full")

    def _like(self, store: AlphaStore) -> None:
        """Read the video in exactly the size and place in which this matte was cut."""
        self.ah, self.aw, self.info.bottom = store.height, store.width, bool(store.meta.get("bottom"))

    def tile(self) -> tuple[int, int]:
        h = int(self.d.get("tile_height", 1080))
        return even(h * 16 / 9), h

    def _pack_key(self, store: AlphaStore) -> str:
        """Changes with everything that affects the whole video. Local repairs are part of the piece names instead."""
        raw = json.dumps([store.meta, self.look.to_dict(), self.d.get("studio") or "", self.tile()], sort_keys=True)       # with "seg": another length of the pieces is another film
        return hashlib.sha1(raw.encode()).hexdigest()[:12]

    def _repairs(self, store: AlphaStore) -> list[tuple[int, int, str]]:
        """(first, end, name) of all patches and hand corrections."""
        out = [(p["first"], p["first"] + p["count"], "p" + str(p["id"])) for p in store.patches()]
        corrections = self.corrections()
        if corrections is not None:
            out += [(lo, hi, "c" + str(name)) for lo, hi, name in corrections.ranges()]
        return sorted(out)

    def _matte_and_pack(self, store: AlphaStore, base: Path, kind: str) -> dict:
        """One pass over the video: matte (if not stored yet) + three-tile comparison video + quality measurements.
        Finished pieces are kept, so a repaired second only renders its own piece again.
        "pieces": [first, end) limits the comparison video to a part (a changed look on a long video)."""
        from ..pipeline.quality import QualityMonitor
        key, repairs = self._pack_key(store), self._repairs(store)
        work = base / f"pack_{key}"
        work.mkdir(parents=True, exist_ok=True)
        part = self.d.get("pieces")
        p0, p1 = (max(0, min(int(part[0]), len(store.layout) - 1)), max(1, min(int(part[1]), len(store.layout)))) if part else (0, len(store.layout))
        partial = (p0, p1) != (0, len(store.layout))
        others = sorted((d for d in base.glob("pack_*") if d.is_dir() and d != work), key=lambda d: d.stat().st_mtime, reverse=True)
        for old in others[1 if partial else 0:]:                       # a part keeps the finished whole video of the earlier look
            shutil.rmtree(old, ignore_errors=True)

        def piece(i: int) -> Path:
            return work / f"seg_{i:05d}_{self._name(store.layout, i, self._marks(store, repairs, i))}.mp4"

        def missing() -> list[tuple[int, bool]]:
            """(piece, its matte is there) of everything that is not finished."""
            here, mattes = set(os.listdir(work)), set(os.listdir(store.dir))
            whole = [store.seg(i).name in mattes and store.state(i).name in mattes for i in range(len(store.layout))]
            return [(i, whole[i]) for i in range(p0, p1 if partial else len(store.layout))
                    if not (whole[i] and piece(i).name in here and f"state_{i:05d}.npz" in here)]
        todo = missing()
        only_blend = all(stored for _, stored in todo)                  # then the speed says nothing about the engine
        size = store.layout.size
        frames_all = sum(size(i) for i in range(p0, p1))
        progress = Progress(self.control, frames_all, frames_all - sum(size(i) for i, _ in todo))
        self._engine, self._render = None, None
        if todo:
            emit(type="stage", key="stage_models")

        def work_off(todo: list, progress: Progress) -> None:
            while todo:
                stored = dict(todo)
                for run in runs([i for i, _ in todo], stored.get):
                    self._run(store, work, run, stored[run[0]], piece, repairs, progress,
                              QualityMonitor(float(self.fps)) if self.d.get("measure", True) else None)
                    if self.control.stop.is_set() or self.memory.is_low:
                        break
                todo = missing()
                if todo:
                    self._pause_for_memory()
        work_off(todo, progress)
        engine = self._engine
        looking = time.monotonic() - self.control.paused_s
        if not partial and self.d.get("measure", True) and self.d.get("auto_repair", True) and self._look_after(store, work):
            repairs = self._repairs(store)
            again = missing()
            work_off(again, Progress(self.control, frames_all, frames_all - sum(size(i) for i, _ in again)))
        looking = time.monotonic() - self.control.paused_s - looking
        self._render = None
        if not partial:
            p1 = len(store.layout)
        start = store.first + store.layout.starts[p0]
        emit(type="stage", key="stage_joining")
        cuts = [store.layout.cuts] if store.layout.cuts else []
        whole = hashlib.sha1(json.dumps([repairs, p0, p1, *cuts] if partial or cuts else repairs).encode()).hexdigest()[:6]
        pack = base / f"pack_{key}_{whole}.mp4"
        if not pack.exists():
            join_segments([piece(i) for i in range(p0, p1)], pack, self.info, self.fps, start, frames_all)
        for old in base.glob("pack_*.mp4"):
            if old != pack:
                try:
                    old.unlink()
                except OSError:                                        # still open in the player; removed next time
                    pass
        rows = self._rows(work, start, frames_all)
        issues = QualityMonitor.analyse_stats(rows, float(self.fps)) if rows else []
        return dict(kind=kind, repaired=sum(str(p["id"]).startswith("0a") for p in store.patches()), pack=str(pack), start=start, frames=frames_all, pieces=[p0, p1] if partial else None, issues=issues, checked=len(rows),
                    engine=self.d["engine"], alpha_height=store.height, device=getattr(engine, "device_name", ""), seconds_per_frame=progress.seconds_per_frame,
                    made=progress.done - progress.first, repair_seconds=round(looking, 1), pass_through=only_blend, size_bytes=sum(f.stat().st_size for f in store.dir.iterdir()))

    def _engine_for(self, store: AlphaStore, i: int, n0: int):
        """The engine with its memory exactly as it was before frame n0."""
        if self._engine is None:
            self._engine = self.engine(**self.d.get("engine_options", {}))
        engine = self._engine
        state = load_state(store.state(i - 1)).get("engine", {}) if i else {}
        if state:
            engine.import_state(state)
        else:                                                          # let the engine settle before the first frame
            engine.reset()
            warm = min(n0, ENGINES[self.d["engine"]].warmup)
            for f in read_frames(self.info, self.aw, self.ah, n0 - warm, warm, THREADS) if warm else ():
                engine.warm(f)
        return engine

    @staticmethod
    def _rows(work: Path, first: int, count: int) -> list[dict]:
        rows, file = {}, work / "stats.jsonl"
        for line in file.read_text("utf-8").splitlines() if file.exists() else []:
            d = json.loads(line)
            rows[d["frame"]] = d                                       # a newer measurement replaces the older one
        return [rows[k] for k in sorted(rows) if first <= k < first + count]

    def check(self) -> dict:
        """Measures the finished matte again (with repairs and smoothing), without building the video again."""
        from ..pipeline.quality import QualityMonitor
        store = AlphaStore(self.project / self.d.get("base", "full") / "alpha")
        if not store.complete:
            raise JobError("err_not_processed")
        self._like(store)
        first, count = int(self.d["start"]), int(self.d["count"])
        fusion, monitor, corrections = EdgeFusion(self.look.temporal), QualityMonitor(float(self.fps)), self.corrections()
        progress, rows = Progress(self.control, count), []
        emit(type="stage", key="stage_check")
        for k, (f, a) in enumerate(zip(stage(read_frames(self.info, self.aw, self.ah, first, count, THREADS), depth=4), stage(store.read(first), depth=4))):
            x = a.astype(np.float32) / 255
            if corrections is not None:
                x = corrections.apply(first + k, f, x)
            if self.look.temporal > 0:
                x = fusion(f, x)
            rows.append(monitor.update(first + k, f, x))
            progress.step()
        return dict(kind="check", issues=QualityMonitor.analyse_stats(rows, float(self.fps)), checked=len(rows), start=first, frames=count)

    def _run(self, store: AlphaStore, work: Path, run: list[int], stored: bool, piece, repairs: list, progress: Progress, monitor) -> None:
        """Pieces that follow each other: decoder, engine, smoothing, measuring, studio and film, each in its own thread."""
        depth, (tw, th), layout = self.memory.depth, self.tile(), store.layout
        n0, total = store.first + layout.starts[run[0]], sum(layout.size(i) for i in run)
        engine = None if stored else self._engine_for(store, run[0], n0)
        studio = self.studio(tw, th, n0)
        render = self._render = self._render or self.renderer(tw, th, studio, self.ah)
        render.studio = studio
        fusion, corrections = EdgeFusion(self.look.temporal), self.corrections()
        before = work / f"state_{run[0] - 1:05d}.npz"
        state = load_state(before) if run[0] and before.exists() else {}
        fusion.import_state(state.get("fusion", {}))
        render.import_state(state.get("render", {}))
        if monitor and state.get("monitor"):
            monitor.import_state(state["monitor"])
        emit(type="stage", key="stage_compositing" if stored else "stage_matting")
        threads = max(2, THREADS // 2) if self.memory.lean else THREADS
        source = stage(read_frames(self.info, self.aw, self.ah, n0, total, threads), depth=depth(4))
        mattes = stage(store.read(n0), depth=depth(4)) if stored else None
        halves = hasattr(engine, "first")                                  # engine with two networks: both halves side by side
        gray_files, smooth_files, place = iter(run), iter(run), n0

        def followed():
            for x in self._with_cuts(source, layout, run):
                if isinstance(x, Cut):
                    x.keep("engine", engine.export_first() if halves else engine.export_state())
                    yield x
                else:
                    yield x, engine.first(x) if halves else engine.step(x)

        def matted():
            if stored:
                yield from self._with_cuts(zip(source, mattes), layout, run)
                return
            gray = None
            for x in stage(followed(), depth=depth(2)) if halves else followed():
                if isinstance(x, Cut):
                    if halves:
                        x.keep("engine", engine.export_second())
                    x.writers["gray"], gray = gray, None
                    yield x
                    continue
                f, matte = x
                if halves:
                    matte = engine.second(f, matte)
                a = (np.clip(matte.alpha, 0, 1) * 255 + 0.5).astype(np.uint8)
                if gray is None:
                    gray = self._opened(GrayWriter(store.seg(next(gray_files)), self.aw, self.ah, self.fps))
                gray.write(a)
                yield f, a

        def smoothed():
            nonlocal place
            for x in stage(matted(), depth=depth(2)):
                if isinstance(x, Cut):
                    x.keep("fusion", fusion.export_state())
                    yield x
                    continue
                f, a = x
                x = a.astype(np.float32) / 255
                if corrections is not None:
                    x = corrections.apply(place, f, x)
                if self.look.temporal > 0:
                    x = fusion(f, x)
                yield f, x
                place += 1

        def finished():                                                    # measuring runs next to the smoothing, not after it
            smooth, rows, n, fresh = None, [], n0, True
            for x in stage(smoothed(), depth=depth(2)):
                if isinstance(x, Cut):
                    x.keep("monitor", monitor.export_state() if monitor else {})
                    x.writers["smooth"], x.rows, smooth, rows, fresh = smooth, rows, None, [], True
                    yield x
                    continue
                f, x = x
                if fresh:
                    keep, fresh = self._smooth_file(store, repairs, next(smooth_files)), False
                    smooth = self._opened(GrayWriter(keep, self.aw, self.ah, self.fps)) if keep and not keep.exists() else None
                if monitor:
                    rows.append(monitor.update(n, f, x))
                a = (np.clip(x, 0, 1) * 255 + 0.5).astype(np.uint8)
                if smooth:
                    smooth.write(a)
                n += 1
                yield f, a

        def lit():
            for x in stage(finished(), depth=depth(2)):
                if isinstance(x, Cut):
                    x.keep("render", render.export_state())
                    yield x
                    continue
                f, a = x
                if render.presenter is None:
                    render.presenter = self.keep_presenter(f, a)
                    render.set_look(self.look)
                big = f if f.shape[0] == th else cv2.resize(f, (tw, th), interpolation=cv2.INTER_AREA if f.shape[0] > th else cv2.INTER_CUBIC)
                yield big, a, render.prepare(big, a)

        def commit(x: Cut, film: VideoWriter) -> None:
            i, (gray, smooth) = x.i, (x.writers.get("gray"), x.writers.get("smooth"))
            if stored and x.n < layout.size(i):                            # stopped while only the studio was drawn again: this short piece is repeated
                self._dropped(film, smooth)
                film.path.unlink(missing_ok=True)
                return
            self._closed(film)
            settle(film.path)
            if gray:
                self._closed(gray)
                if x.n < layout.size(i):
                    store.cut(i, x.n)
            if smooth:
                keep = self._smooth_file(store, repairs, i)
                if keep:
                    smooth.path = keep
                    self._closed(smooth)
                else:                                                      # after the cut nothing in this piece needs smoothing or a correction
                    self._dropped(smooth)
                for old in store.dir.glob(f"smooth_{i:05d}_*"):
                    if old != keep:
                        old.unlink(missing_ok=True)
            with open(work / "stats.jsonl", "a", encoding="utf-8") as fh:
                fh.writelines(json.dumps(r) + "\n" for r in x.rows)
            for old in work.glob(f"seg_{i:05d}_*"):
                old.unlink(missing_ok=True)
            save_state(work / f"state_{i:05d}.npz", fusion=x.state["fusion"], render=x.state["render"], monitor=x.state["monitor"])
            os.replace(film.path, piece(i))
            if gray:                                                       # last: from now on the piece counts
                save_state(store.state(i), engine=x.state["engine"])
                if i:                                                      # only the newest memory of the engine is ever needed
                    save_state(store.state(i - 1), engine={})

        def begin(k: int) -> VideoWriter:
            return VideoWriter(work / f"part_{run[k]:05d}.mp4", tw, th * 3, self.fps, crf=19, preset="veryfast", threads=THREADS, keyint=int(round(float(self.fps))))
        try:
            with closing(self._finish(stage(lit(), depth=depth(2)), begin, commit)) as pictures:
                for film, (big, a, feed) in pictures:
                    done = render.draw(feed)
                    view = a if a.shape[0] == th else cv2.resize(a, (tw, th), interpolation=cv2.INTER_LINEAR)
                    film.write(np.vstack([big, done, cv2.cvtColor(view, cv2.COLOR_GRAY2RGB)]))
                    progress.step()
        finally:
            self._end(source, mattes, studio)
            for old in work.glob("part_*.mp4"):
                old.unlink(missing_ok=True)

    # --- repair of a flagged part ------------------------------------------------------------------------------
    def _look_after(self, store: AlphaStore, work: Path) -> int:
        """Once for every matte: parts of the presenter that the network lost in a quick movement are brought back with the empty
        room, which the film itself shows (pipeline/room.py). Kept only where the measured loss really became smaller."""
        from ..pipeline.quality import QualityMonitor
        from ..pipeline.room import SAMPLES, Room, bring_back, small
        note = store.dir / "looked_after.json"
        if note.exists():
            return 0
        fps, end = float(self.fps), store.first + store.count
        rows = self._rows(work, store.first, store.count)
        places: list[list] = []                                            # [first, end, how much was lost]
        for r in rows:
            loss, n = max(r.get("lost_pct") or 0, r.get("hole_pct") or 0), r["frame"]
            if loss < 0.25:                                                # percent of the presenter: smaller things nobody sees
                continue
            if places and n - places[-1][1] < 12 and n - places[-1][0] < 90:
                places[-1][1], places[-1][2] = n + 1, places[-1][2] + loss
            else:
                places.append([n, n + 1, loss])
        budget, made, tried = max(150, store.count // 8), 0, 0            # the worst places first, never more than an eighth of the film
        reading, rooms, none = max(600, store.count // 4), 0, 0           # nor may looking for them take long
        places.sort(key=lambda p: -p[2])
        if places:
            emit(type="stage", key="stage_bring_back")

        def worth(rows) -> float:
            return sum(sum(r.get(k) or 0 for k in ("lost_pct", "hole_pct", "gain_pct", "blob_pct")) for r in rows)
        for first, last, _ in places:
            s, e = max(store.first, first - 8), min(end, last + 8)
            around = max(store.first, s - round(3 * fps)), min(end, e + round(3 * fps))
            if tried + e - s > budget or around[1] - around[0] > reading:
                continue
            if none >= 3 and not rooms:                                    # not even the three worst places have an empty room: the camera moves
                break
            tried, reading = tried + e - s, reading - (around[1] - around[0])
            step = max(1, (around[1] - around[0]) // SAMPLES)

            def pictures(last: int):
                for n, f, a in zip(range(around[0], last), stage(read_frames(self.info, self.aw, self.ah, around[0], last - around[0], THREADS), depth=4), store.read(around[0], patched=False)):
                    self.control.check()
                    yield n, f, a
            # First the quick question: is there an empty room at all? With a moving camera everything else would be for nothing.
            room = Room.learn([(small(f), a) for n, f, a in pictures(around[1]) if (n - around[0]) % step == 0])
            if room is None:                                               # the camera moves, or the presenter never leaves the place
                none += 1
                continue
            rooms += 1
            # The check knows the room better the more it has seen, so it begins with the pictures before the place.
            frames, mattes, before, lost, monitor, second = [], [], [], [], QualityMonitor(fps), QualityMonitor(fps)
            for n, f, a in pictures(e):
                f = small(f)
                row = monitor.update(n, f, a)
                if n == s - 1:
                    second = monitor.twin()
                if n >= s:
                    frames.append(f)
                    mattes.append(a)
                    before.append(row)
                    lost.append(monitor.lost)
            changed = bring_back(room, frames, mattes, lost)
            if not changed:
                continue
            new = [changed.get(k, a) for k, a in enumerate(mattes)]
            after = [second.update(s + k, f, a) for k, (f, a) in enumerate(zip(frames, new))]
            log.info("lost part at %s-%s: %.2f -> %.2f", s, e, worth(before), worth(after))
            if worth(after) > 0.7 * worth(before):
                continue
            path = store.dir / f"patch_0a{s:07d}.mkv"
            with closing(GrayWriter(path, store.width, store.height, self.fps)) as w:
                for a in new:
                    w.write(a)
            path.with_suffix(".json").write_text(json.dumps(dict(id=f"0a{s:07d}", first=s, count=e - s)), "utf-8")
            made += 1
        note.write_text(json.dumps(dict(places=len(places), repaired=made)), "utf-8")
        return made

    def reprocess(self) -> dict:
        """Second method for a short part: the engine also looks from the future (backward in time) with finer inner
        detail. The new matte is kept only if the measured problems really went down."""
        from ..pipeline.quality import QualityMonitor
        store = AlphaStore(self.project / self.d.get("base", "full") / "alpha")
        s = max(store.first, int(self.d["start"]) - 6)
        e = min(store.first + store.frames_ready, int(self.d["end"]) + 7)
        if e - s < 1:
            raise JobError("err_not_processed")
        if e - s > 120:
            raise JobError("err_part_too_long", str(e - s))
        lo, hi = max(0, s - 12), min(conformed_count(self.info), e + 12)
        emit(type="stage", key="stage_repair")
        frames = list(read_frames(self.info, self.aw, self.ah, lo, hi - lo, THREADS))
        hi = lo + len(frames)
        progress = Progress(self.control, 2 * len(frames))
        options = {"downsample": min(1.0, 1152 / self.aw)} if self.d["engine"].startswith("rvm") else {}
        engine = self.engine(**options)

        def run(seq):
            engine.reset()
            out = []
            for f in seq:
                out.append(np.clip(engine.step(f).alpha, 0, 1))
                progress.step()
            return out
        fwd, bwd = run(frames), run(frames[::-1])[::-1]
        old = [a.astype(np.float32) / 255 for _, a in zip(range(e - s), store.read(s))]
        new = []
        for k in range(s, e):
            a = (fwd[k - lo] + bwd[k - lo]) / 2
            blend = min(1.0, (k - s + 1) / 5, (e - k) / 5)                # no visible seam at both ends
            new.append((old[k - s] * (1 - blend) + a * blend).astype(np.float32))

        def problems(mattes):
            m = QualityMonitor(float(self.fps))
            rows = [m.update(k, frames[k - lo], a) for k, a in zip(range(s, e), mattes)]
            return QualityMonitor.analyse_stats(rows, float(self.fps)), rows
        (issues_old, rows_old), (issues_new, rows_new) = problems(old), problems(new)

        def flicker(rows):
            v = [r.get("flicker") for r in rows if isinstance(r.get("flicker"), (int, float))]
            return float(np.mean(v)) if v else 0.0
        before, after = (len(issues_old), flicker(rows_old)), (len(issues_new), flicker(rows_new))
        # fewer findings, or clearly calmer edges: a difference of one percent is noise, not an improvement
        better = after[0] < before[0] or (after[0] == before[0] and after[1] < 0.9 * before[1])
        if better:
            pid = f"{int(time.time())}"
            path = store.dir / f"patch_{pid}.mkv"
            w = GrayWriter(path, store.width, store.height, self.fps)
            for a in new:
                w.write((a * 255 + 0.5).astype(np.uint8))
            w.close()
            path.with_suffix(".json").write_text(json.dumps(dict(id=pid, first=s, count=e - s)), "utf-8")
        return dict(kind="reprocess", better=better, before=dict(issues=before[0], flicker=before[1]),
                    after=dict(issues=after[0], flicker=after[1]), first=s, count=e - s)

    # --- export ------------------------------------------------------------------------------------------------
    def export(self) -> dict:
        o = self.d["export"]
        h = int(o["height"])
        w = even(h * 16 / 9)
        out_fps = self.fps if o.get("fps", "source") == "source" else Fraction(str(o["fps"]))
        store = AlphaStore(self.project / "full" / "alpha")
        if not store.complete:
            raise JobError("err_not_processed")
        codec, clear = o.get("codec", "h264"), bool(o.get("alpha")) or o.get("codec") == "prores4444"
        ext = ".mov" if clear else ".mp4"
        target = Path(o["path"]).with_suffix(ext)
        target.parent.mkdir(parents=True, exist_ok=True)
        while target.exists() or target.resolve() == Path(self.info.path).resolve():       # never overwrite anything
            target = target.with_name(target.stem + "_2" + ext)
        mbps = float(o.get("bitrate_mbps") or 0) or {2160: 60, 1440: 30, 1080: 16}.get(h, 30) * (float(out_fps) / 30) ** 0.6
        if clear:
            mbps = 330 * (h / 1080) ** 2 * float(out_fps) / 30
        need_space(self.project, 2 * mbps * 1e6 / 8 * store.count / float(self.fps))
        key = hashlib.sha1(json.dumps([self._pack_key(store), self._repairs(store), h, str(out_fps), codec, clear, o.get("quality"), o.get("bitrate_mbps"), self.EXPORT]).encode()).hexdigest()[:12]
        work = self.project / f"export_{key}"
        work.mkdir(parents=True, exist_ok=True)
        for old in self.project.glob("export_*"):                          # gigabytes of an export with other settings that nobody finished
            if old != work and old.is_dir() and time.time() - max((f.stat().st_mtime for f in old.iterdir()), default=0) > 86400:
                shutil.rmtree(old, ignore_errors=True)
        step = 2 * self.EXPORT if o.get("quality") == "custom" and o.get("bitrate_mbps") else self.EXPORT      # a fixed data rate needs some time to settle
        repairs, render = self._repairs(store), None
        ready = [self._smooth_file(store, repairs, i) for i in range(len(store.layout))]          # made with the preview: exactly what was shown
        ready = ready if all(f and f.exists() for f in ready) else None
        progress = None
        emit(type="stage", key="stage_models")
        while True:
            layout, here, done = Layout(store.count, step, load_cuts(work)), set(os.listdir(work)), 0
            while done < len(layout) and {f"seg_{done:05d}{ext}", f"state_{done:05d}.npz"} <= here:
                done += 1
            progress = progress or Progress(self.control, store.count, layout.starts[done], 0.0, 0.97)
            if done == len(layout):
                break
            if self.control.stop.is_set() or self.memory.is_low:
                self._pause_for_memory()
            render = self._export_run(store, ready, work, layout, done, render, progress, w, h, out_fps, ext, clear, self._codec(o, h, out_fps))
        ratio, segments = out_fps / self.fps, len(layout)
        emit(type="stage", key="stage_joining")
        join_segments([work / f"seg_{i:05d}{ext}" for i in range(segments)], target, self.info, out_fps, hevc=codec == "h265" and not clear)
        emit(type="progress", done=store.count, total=store.count, fps=None, eta=None, overall=0.98)
        emit(type="stage", key="stage_verify")
        expected = dict(width=w, height=h, fps=str(out_fps), frames=ceil(store.count * ratio), codec="prores" if clear else {"h264": "h264", "h265": "hevc"}[codec],
                        duration=float(store.count / self.fps), audio=self.info.audio_index is not None, audio_copied=True, source_path=self.info.path, alpha=clear)
        from ..media.verify import BT709, verify_output
        expected["color"] = BT709
        people: dict = {}

        def presenter(n: int):
            i, k = layout.at(int(n / ratio))
            if i not in people:
                people.clear()
                file = work / f"person_{i:05d}.npy"
                people[i] = np.load(file) if file.exists() else ()
            return people[i][k] if k < len(people[i]) else None
        expected["presenter"] = presenter
        checks = verify_output(target, expected, quick=store.count > 2 * 60 * 30)
        shutil.rmtree(work, ignore_errors=True)                                          # only our own temporary pieces
        return dict(kind="export", start=0, path=str(target), width=w, height=h, fps=str(out_fps), frames=expected["frames"],
                    source_frames=store.count, alpha_height=store.height, checks=checks, codec=expected["codec"], size=target.stat().st_size,
                    made=progress.done - progress.first, seconds_per_frame=progress.seconds_per_frame, device=render.device_name if render else "")

    def _ready_mattes(self, store: AlphaStore, files: list[Path], n: int):
        i, local = store.layout.at(n - store.first)
        for k in range(i, len(files)):
            yield from read_gray(files[k], self.aw, self.ah, local if k == i else 0)

    def _export_run(self, store: AlphaStore, ready, work: Path, layout: Layout, first: int, render, progress: Progress, w: int, h: int, out_fps: Fraction,
                    ext: str, clear: bool, codec: dict):
        """Everything from piece `first` to the end, or to the picture where the work is stopped."""
        depth, run, n0, ratio = self.memory.depth, list(range(first, len(layout))), layout.starts[first], out_fps / self.fps
        studio = None if clear else self.studio(w, h, n0)
        render = render or self.renderer(w, h, studio, self.ah, clear)
        render.studio = studio
        fusion, corrections = EdgeFusion(self.look.temporal), self.corrections()
        state = load_state(work / f"state_{first - 1:05d}.npz") if first else {}
        fusion.import_state(state.get("fusion", {}))
        render.import_state(state.get("render", {}))
        emit(type="stage", key="stage_export")
        threads = max(2, THREADS // 2) if self.memory.lean else THREADS
        frames = stage(read_frames(self.info, w, h, n0, store.count - n0, threads), depth=depth(2))
        mattes = stage(self._ready_mattes(store, ready, store.first + n0) if ready else store.read(store.first + n0), depth=depth(4))

        def prepared():
            person, n = [], n0
            for x in self._with_cuts(zip(frames, mattes), layout, run):
                if isinstance(x, Cut):
                    x.keep("fusion", fusion.export_state())
                    x.rows, person = person, []
                    yield x
                    continue
                f, a = x
                if not ready:
                    x = a.astype(np.float32) / 255
                    if corrections is not None or self.look.temporal > 0:
                        small = f if f.shape[0] == self.ah else cv2.resize(f, (self.aw, self.ah), interpolation=cv2.INTER_AREA)
                    if corrections is not None:
                        x = corrections.apply(n, small, x)
                    if self.look.temporal > 0:
                        x = fusion(small, x)
                    a = (np.clip(x, 0, 1) * 255 + 0.5).astype(np.uint8)
                person.append(small_presenter(f, a))
                n += 1
                yield f, a

        def lit():
            for x in stage(prepared(), depth=depth(2)):
                if isinstance(x, Cut):
                    x.keep("render", render.export_state())
                    yield x
                else:
                    yield render.prepare(*x)

        def drawn():
            for x in stage(lit(), depth=depth(2)):
                yield x if isinstance(x, Cut) else render.draw(x)

        def begin(k: int) -> VideoWriter:
            return VideoWriter(work / f"seg_{run[k]:05d}.part{ext}", w, h, out_fps, threads=THREADS, alpha=clear, keyint=int(round(float(out_fps) * 2)), **codec)

        def commit(x: Cut, film: VideoWriter) -> None:
            if film.frames:
                self._closed(film)
                settle(film.path)
            else:                                                          # fewer pictures a second than the source: none falls into this short piece
                self._dropped(film)
                film.path.write_bytes(b"")
            if x.n < layout.size(x.i):
                save_cuts(work, {**layout.cuts, x.i: x.n})
            np.save(work / f"person_{x.i:05d}.npy", np.array(x.rows))
            os.replace(film.path, work / f"seg_{x.i:05d}{ext}")
            save_state(work / f"state_{x.i:05d}.npz", fusion=x.state["fusion"], render=x.state["render"])          # last: from now on the piece counts
        src = n0
        try:
            with closing(self._finish(stage(drawn(), depth=depth(2)), begin, commit)) as pictures:
                for film, picture in pictures:
                    for _ in range(ceil((src + 1) * ratio) - ceil(src * ratio)):          # exact cadence for another frame rate
                        film.write(picture)
                    src += 1
                    progress.step()
        finally:
            self._end(frames, mattes, studio)
            for old in work.glob("seg_*.part.*"):
                old.unlink(missing_ok=True)
        return render

    @staticmethod
    def _codec(o: dict, h: int, fps: Fraction) -> dict:
        if o.get("alpha") or o.get("codec") == "prores4444":
            return dict(codec="prores_ks")
        quality, mbps = o.get("quality", "youtube"), float(o.get("bitrate_mbps") or 0)
        h265 = o.get("codec") == "h265"
        base = dict(codec="libx265" if h265 else "libx264")
        if quality == "custom" and mbps > 0:
            return dict(base, bitrate_mbps=mbps, preset="medium" if not h265 else "fast")
        crf = {"youtube": 17, "max": 12, "small": 22}.get(quality, 17) + (3 if h265 else 0)
        return dict(base, crf=crf, preset={"max": "slow" if not h265 else "medium"}.get(quality, "medium" if not h265 else "fast"))

    # --- converted copy for playback -----------------------------------------------------------------------------
    def proxy(self) -> dict:
        from ..media.video_io import color_filter, fit_size
        out = self.project / "proxy.mp4"
        part = self.project / "proxy.part.mp4"
        w, h = fit_size(self.info, 1920, 1080)
        total = conformed_count(self.info)
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", self.info.path, "-map", "0:v:0",
               *(["-map", f"0:{self.info.audio_index}"] if self.info.audio_index is not None else []),
               "-vf", f"fps={self.fps}:start_time=0,{color_filter(self.info, w, h)},format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-threads", str(THREADS), "-c:a", "aac", "-b:a", "192k", "-map_metadata", "-1", "-movflags", "+faststart", "-progress", "pipe:1", str(part)]
        emit(type="stage", key="stage_proxy")
        progress = Progress(self.control, total)
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, creationflags=NO_WINDOW)
        try:
            for line in proc.stdout:
                if line.startswith("frame="):
                    progress.step(max(0, int(line[6:]) - progress.done))
            err = proc.stderr.read()
            if proc.wait() != 0:
                raise IOError(err[-400:])
        except BaseException:
            proc.kill()
            proc.wait()
            part.unlink(missing_ok=True)
            raise
        os.replace(part, out)
        return dict(kind="proxy", path=str(out))

    def run(self) -> dict:
        kind = self.d["kind"]
        if kind in ("preview", "full", "repack"):
            base = self.d.get("base", "full") if kind == "repack" else kind
            if kind == "repack":
                store = AlphaStore(self.project / base / "alpha")
                if not store.meta:
                    raise JobError("err_not_processed")
                self.d["engine"] = store.meta["engine"]
                self._like(store)
                self.d["engine_options"] = store.meta.get("options", {})
                return self._matte_and_pack(store, self.project / base, base)
            return self.process(kind == "preview")
        if kind in ("export", "reprocess"):
            store = AlphaStore(self.project / (self.d.get("base", "full") if kind == "reprocess" else "full") / "alpha")
            if store.meta:
                self._like(store)
        return {"export": self.export, "reprocess": self.reprocess, "proxy": self.proxy, "check": self.check}[kind]()


def main(job_file: str) -> int:
    data = json.loads(Path(job_file).read_text("utf-8"))
    die_together()
    setup_logging(Path(data["log_dir"]), "worker")
    import faulthandler
    crash = open(Path(data["log_dir"]) / "worker_crash.log", "a", encoding="utf-8")
    faulthandler.enable(crash)                                              # a driver crash leaves a readable trace
    # The graphics card does the work and the processor only has to hand it over in time. Beside programs that keep every core busy
    # the card would wait for each hand-over (measured: 25 % slower), so the job goes first. FFmpeg keeps the normal priority. The
    # user can choose the opposite in the settings.
    try:
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if data.get("low_priority") else psutil.ABOVE_NORMAL_PRIORITY_CLASS)
    except Exception as exc:
        log.info("priority unchanged: %s", exc)
    cv2.setNumThreads(max(2, THREADS // 2))
    keep_awake(True)                                                         # an hour long job must not end in standby
    started = time.time()
    try:
        log.info("job %s %s", data.get("id"), data["kind"])
        with ProjectLock(Path(data["project_dir"])):
            result = Job(data, Control(str(job_file) + ".control")).run()
        result["elapsed"] = time.time() - started
        if result.get("seconds_per_frame") and result.get("made"):              # models, joining, checking: what every job needs besides its pictures; repairs belong to this one film
            result["overhead"] = max(0.0, result["elapsed"] - result["seconds_per_frame"] * result["made"] - result.get("repair_seconds", 0))
        log.info("job %s done in %.1fs", data.get("id"), result["elapsed"])
        emit(type="done", result=result)
        return 0
    except Cancelled:
        log.info("job %s cancelled", data.get("id"))
        emit(type="cancelled")
        return 3
    except JobError as exc:
        log.error("job %s: %s", data.get("id"), exc)
        emit(type="error", key=exc.key, detail=exc.detail)
        return 2
    except Exception as exc:
        log.error("job %s failed\n%s", data.get("id"), traceback.format_exc())
        key = "err_memory" if isinstance(exc, MemoryError) or "memory" in str(exc).lower() else "err_unexpected"
        emit(type="error", key=key, detail=str(exc)[:600])
        return 1


if __name__ == "__main__":
    code = main(sys.argv[1])
    logging.shutdown()
    os._exit(code)                                    # do not wait for driver threads
