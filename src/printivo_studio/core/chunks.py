"""Storage of mattes in short finished pieces. A piece counts only when its marker (state file) exists, so a crash
or power cut can never leave a half-written piece that looks complete."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import time
import zipfile
from bisect import bisect_right
from fractions import Fraction
from pathlib import Path
from typing import Iterator

import numpy as np

from ..media.probe import NO_WINDOW, VideoInfo
from ..media.video_io import read_gray

log = logging.getLogger("printivo.chunks")
SEG = int(os.environ.get("PRINTIVO_SEG", 60))          # frames per piece (2 s at 30 fps): the most that a power cut can cost
OLD_SEG = 240                                          # projects of version 1.2 and earlier keep their longer pieces


class Layout:
    """Where the pieces of a video begin. All have `size` pictures, except those that were cut short because the work was stopped there."""

    def __init__(self, count: int, size: int = SEG, cuts: dict[int, int] | None = None):
        self.count, self.piece, self.cuts, self.starts = count, size, dict(cuts or {}), [0]
        while self.starts[-1] < count:
            self.starts.append(min(count, self.starts[-1] + self.cuts.get(len(self.starts) - 1, size)))

    def __len__(self) -> int:
        return len(self.starts) - 1

    def size(self, i: int) -> int:
        return self.starts[i + 1] - self.starts[i]

    def at(self, frame: int) -> tuple[int, int]:
        """(piece, place inside it) of a frame counted from the beginning of the matte."""
        i = max(0, min(bisect_right(self.starts, frame) - 1, len(self) - 1))
        return i, frame - self.starts[i]

    def regular(self, i: int) -> bool:
        """The piece lies where it would lie without any cut."""
        return self.starts[i] == i * self.piece and self.size(i) == min(self.piece, self.count - i * self.piece)


def settle(path: Path) -> None:
    """The file is really on the drive, not only in the memory of Windows: a power cut cannot take it away again."""
    with open(path, "r+b") as f:
        os.fsync(f.fileno())


def load_cuts(folder: Path) -> dict[int, int]:
    """Without this list everything behind a short piece would be shifted, so a file that cannot be read is never taken for an empty one."""
    for _ in range(40):
        try:
            text = (folder / "cuts.json").read_bytes()
            break
        except FileNotFoundError:
            return {}
        except OSError:                                    # held by a virus scanner for a moment
            time.sleep(0.05)
    else:
        raise IOError(f"cannot read {folder / 'cuts.json'}")
    try:
        return {int(k): int(v) for k, v in json.loads(text).items() if int(v) > 0}
    except (ValueError, AttributeError):
        log.warning("cuts.json is damaged, the pictures of every piece are counted again: %s", folder)
        return _counted(folder)


def _counted(folder: Path) -> dict[int, int]:
    """Length of every finished piece, from the pieces themselves (pieces of an export: from the list of its presenter pictures)."""
    out = {}
    for f in folder.glob("seg_[0-9][0-9][0-9][0-9][0-9].*"):
        i, person = int(f.stem[4:]), folder / f"person_{f.stem[4:]}.npy"
        if person.exists():
            out[i] = len(np.load(person))
        else:
            run = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(f)],
                                 capture_output=True, text=True, creationflags=NO_WINDOW)
            out[i] = int(run.stdout.strip().strip(",") or 0)
    return {i: n for i, n in out.items() if n}


def save_cuts(folder: Path, cuts: dict[int, int]) -> None:
    part = folder / "cuts.part"
    part.write_text(json.dumps(cuts), "utf-8")
    settle(part)
    os.replace(part, folder / "cuts.json")


def save_state(path: Path, **groups: dict) -> None:
    part = path.with_suffix(".part.npz")
    np.savez_compressed(part, **{f"{g}/{k}": v for g, d in groups.items() for k, v in d.items()}, ok=np.array(1))
    settle(part)
    os.replace(part, path)


def load_state(path: Path) -> dict[str, dict]:
    """A memory that cannot be read counts as empty: the engine then looks at some pictures before the place first."""
    out: dict[str, dict] = {}
    try:
        with np.load(path, allow_pickle=False) as z:
            for key in z.files:
                if "/" in key:
                    g, k = key.split("/", 1)
                    out.setdefault(g, {})[k] = z[key]
    except (OSError, ValueError, EOFError, zipfile.BadZipFile) as exc:
        log.warning("%s cannot be read (%s), going on without it", path, exc)
        return {}
    return out


class AlphaStore:
    """<dir>/meta.json, cuts.json (pieces that are shorter than the others), seg_00000.mkv (FFV1 gray, lossless), state_00000.npz, patch_<id>.mkv + .json,
    patch_0a<frame>: made by the program itself (lost parts brought back, looked_after.json says that it was done), all others by hand;
    smooth_00000_<settings>.mkv: the same piece after repairs and smoothing, as the preview showed it; the export reads it"""

    def __init__(self, folder: str | Path):
        self.dir = Path(folder)
        meta = self.dir / "meta.json"
        self.meta = json.loads(meta.read_text("utf-8")) if meta.exists() else None
        self._layout: Layout | None = None

    @classmethod
    def create(cls, folder: str | Path, **meta) -> "AlphaStore":
        """Open the store if it was made with the same settings, else start clean. The length of the pieces does not matter:
        a matte that an older version began with longer pieces goes on with them."""
        store, meta = cls(folder), {"seg": SEG, **meta}
        if store.meta is None or {**store.meta, "seg": 0} != {**meta, "seg": 0}:
            store.dir.mkdir(parents=True, exist_ok=True)
            for f in store.dir.iterdir():
                if f.is_file() and f.name.startswith(("meta.json", "cuts.", "seg_", "state_", "patch_", "smooth_", "looked_")):      # only our own files
                    f.unlink()
            (store.dir / "meta.json").write_text(json.dumps(meta), "utf-8")
            store.meta = meta
        return store

    @property
    def layout(self) -> Layout:
        if self._layout is None:
            self._layout = Layout(self.count, int(self.meta.get("seg", OLD_SEG)), load_cuts(self.dir))
        return self._layout

    def cut(self, i: int, n: int) -> None:
        """Piece i ends after n pictures, because the work was stopped there. The next piece begins at exactly this place."""
        cuts = {k: v for k, v in self.layout.cuts.items() if k < i}
        save_cuts(self.dir, {**cuts, i: n})
        self._layout = None

    first = property(lambda s: s.meta["first"])
    count = property(lambda s: s.meta["count"])
    width = property(lambda s: s.meta["width"])
    height = property(lambda s: s.meta["height"])

    def seg(self, i: int) -> Path:
        return self.dir / f"seg_{i:05d}.mkv"

    def state(self, i: int) -> Path:
        return self.dir / f"state_{i:05d}.npz"

    def has(self, i: int) -> bool:
        return self.seg(i).exists() and self.state(i).exists()

    @property
    def finished_segments(self) -> int:
        if not self.meta:
            return 0
        names, n = set(os.listdir(self.dir)), 0                                # one look into the folder: long films have a thousand pieces
        while n < len(self.layout) and self.seg(n).name in names and self.state(n).name in names:
            n += 1
        return n

    @property
    def frames_ready(self) -> int:
        return self.layout.starts[self.finished_segments] if self.meta else 0

    @property
    def complete(self) -> bool:
        return bool(self.meta) and self.frames_ready >= self.count

    def covers(self, frame: int) -> bool:
        return bool(self.meta) and self.first <= frame < self.first + self.frames_ready

    def patches(self) -> list[dict]:
        out = []
        for f in sorted(self.dir.glob("patch_*.json")):
            d = json.loads(f.read_text("utf-8"))
            d["file"] = f.with_suffix(".mkv")
            if d["file"].exists():
                out.append(d)
        return out

    def read(self, frame: int, patched: bool = True) -> Iterator[np.ndarray]:
        """Mattes (u8) from absolute frame number `frame` to the end of what is ready."""
        patches, open_patch = self.patches() if patched else [], {}
        n = frame
        i, local = self.layout.at(frame - self.first)
        try:
            while self.has(i) and n < self.first + self.count:
                for a in read_gray(self.seg(i), self.width, self.height, local):
                    for p in patches:
                        if p["first"] <= n < p["first"] + p["count"]:
                            it = open_patch.get(p["id"])
                            if it is None:
                                it = open_patch[p["id"]] = read_gray(p["file"], self.width, self.height, n - p["first"])
                            a = next(it, a)
                    yield a
                    n += 1
                i, local = i + 1, 0
        finally:
            for it in open_patch.values():
                it.close()


class GrayWriter:
    """Lossless matte piece; appears under its final name only when it is complete."""

    def __init__(self, path: Path, width: int, height: int, fps: Fraction):
        self.path, self.part = path, path.with_name(path.stem + ".part.mkv")
        self.proc = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{width}x{height}", "-r", str(fps),
             "-i", "-", "-c:v", "ffv1", "-level", "3", "-slices", "12", "-slicecrc", "1", "-threads", "3", str(self.part)],
            stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)

    def write(self, alpha: np.ndarray) -> None:
        self.proc.stdin.write(np.ascontiguousarray(alpha).data)

    def close(self) -> None:
        self.proc.stdin.close()
        err = self.proc.stderr.read()
        if self.proc.wait() != 0:
            raise IOError("Matte writer failed: " + err.decode("utf-8", "replace")[-300:])
        settle(self.part)
        os.replace(self.part, self.path)

    def abort(self) -> None:
        self.proc.kill()
        self.proc.wait()
        self.part.unlink(missing_ok=True)


def join_segments(parts: list[Path], out: Path, info: VideoInfo | None, fps: Fraction, first: int = 0,
                  count: int | None = None, hevc: bool = False) -> None:
    """Join finished pieces without re-encoding and add the original sound track untouched."""
    listing = out.with_suffix(".txt")
    listing.write_text("".join("file '%s'\n" % str(p).replace("\\", "/").replace("'", "'\\''") for p in parts if p.stat().st_size), "utf-8")      # an empty file: no picture falls into this piece
    part = out.with_name(out.stem + ".part" + out.suffix)
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "concat", "-safe", "0", "-i", str(listing)]
    sound = info is not None and info.audio_index is not None
    if sound:
        if first:
            cmd += ["-ss", f"{float(first / fps):.6f}"]
        if count is not None:
            cmd += ["-t", f"{float(count / fps):.6f}"]
        cmd += ["-i", info.path]
    cmd += ["-map", "0:v:0", *(["-map", f"1:{info.audio_index}"] if sound else []), "-c", "copy", "-map_metadata", "-1",
            *(["-tag:v", "hvc1"] if hevc else []), "-movflags", "+faststart", str(part)]
    try:
        run = subprocess.run(cmd, capture_output=True, creationflags=NO_WINDOW)
        if run.returncode != 0:
            raise IOError("Joining failed: " + run.stderr.decode("utf-8", "replace")[-400:])
        os.replace(part, out)
    finally:
        listing.unlink(missing_ok=True)
        part.unlink(missing_ok=True)
