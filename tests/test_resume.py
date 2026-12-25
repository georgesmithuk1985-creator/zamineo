"""A job that is stopped (cancel, closed window, power cut, no memory) goes on at the picture where it was, and the result is the same as without a stop."""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from printivo_studio.core import flow, worker as W
from printivo_studio.core.chunks import AlphaStore, Layout, save_state
from printivo_studio.engines.base import Matte
from printivo_studio.media.probe import NO_WINDOW, probe
from printivo_studio.media.video_io import read_frames, read_gray

FRAMES = 150


class Memorable:
    """Stands in for the network: every matte depends on all earlier pictures, so a lost memory shows at once."""
    device_name = "test"

    def __init__(self):
        self.reset()

    def reset(self):
        self.m = None

    def warm(self, f):
        self.step(f)

    def step(self, f):
        g = f[..., 1].astype(np.float32) / 255
        self.m = g if self.m is None else 0.9 * self.m + 0.1 * g
        return Matte(np.clip(self.m * 1.4, 0, 1))

    def export_state(self):
        return {"m": self.m}

    def import_state(self, s):
        self.m = np.asarray(s["m"], np.float32) if s else None


class Halves(Memorable):
    """Like the engine with finer edges: two networks that work beside each other, both with a memory."""

    def first(self, f):
        return self.step(f).alpha

    def second(self, f, a):
        self.s = a if getattr(self, "s", None) is None else 0.8 * self.s + 0.2 * a
        return Matte(self.s)

    def export_first(self):
        return {"m": self.m}

    def export_second(self):
        return {"s": self.s}

    def import_state(self, s):
        super().import_state(s)
        self.s = np.asarray(s["s"], np.float32) if s else None


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    f = tmp_path_factory.mktemp("film") / "film.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=320x180:r=30:d={FRAMES / 30}", "-f", "lavfi", "-i", f"sine=500:d={FRAMES / 30}", "-pix_fmt", "yuv420p", str(f)],
                   check=True, creationflags=NO_WINDOW)
    return f


@pytest.fixture
def studio(tmp_path):
    import cv2
    f = tmp_path / "studio.png"
    cv2.imwrite(str(f), np.full((180, 320, 3), 90, np.uint8))
    return f


class Stop(flow.Control):
    """Cancels when so many pictures are finished (counted over the whole life of this control)."""

    def __init__(self, after=None):
        super().__init__(None)
        self.after, self.n = after, 0

    def check(self):
        self.n += 1
        if self.after and self.n >= self.after:
            self.stop.set()
        super().check()


def make(film, studio, folder, monkeypatch, kind="full", after=None, engine=Memorable, **more):
    monkeypatch.setattr(W.Job, "engine", lambda self, *a, **k: engine())
    said = []
    monkeypatch.setattr(W, "emit", lambda **m: said.append(m))
    monkeypatch.setattr(flow, "emit", lambda **m: said.append(m))
    folder.mkdir(exist_ok=True)
    job = W.Job(dict(kind=kind, source=str(film), project_dir=str(folder), models="", engine="rvm_resnet50", studio=str(studio), alpha_height=180, tile_height=180,
                     look={"temporal": .6, "relight": 0}, **more), Stop(after))
    job.said = said
    return job


def mattes(folder, name="seg"):
    store = AlphaStore(folder / "full" / "alpha")
    out = []
    for i in range(len(store.layout)):
        f = store.seg(i) if name == "seg" else next(store.dir.glob(f"smooth_{i:05d}_*"))
        out += list(read_gray(f, store.width, store.height))
    return np.array(out)


@pytest.mark.parametrize("engine", [Memorable, Halves])
def test_stopped_twice_gives_the_same_film(film, studio, tmp_path, monkeypatch, engine):
    whole = make(film, studio, tmp_path / "whole", monkeypatch, engine=engine).run()
    done = 0
    for after in (23, 71):                                                                          # in the first piece, and in a later one
        job = make(film, studio, tmp_path / "parts", monkeypatch, after=after, engine=engine)
        with pytest.raises(flow.Cancelled):
            job.run()
        ready = AlphaStore(tmp_path / "parts/full/alpha").frames_ready
        assert ready >= done + after, "a finished picture was lost"
        done = ready
    job = make(film, studio, tmp_path / "parts", monkeypatch, engine=engine)
    again = job.run()
    first = next(m["done"] for m in job.said if m["type"] == "progress")
    assert first == done, "the display goes on where it was, before the first new picture is finished"
    assert len(AlphaStore(tmp_path / "parts/full/alpha").layout.cuts) == 2
    assert (mattes(tmp_path / "whole") == mattes(tmp_path / "parts")).all()
    assert (mattes(tmp_path / "whole", "smooth") == mattes(tmp_path / "parts", "smooth")).all()
    assert whole["frames"] == again["frames"] == FRAMES and whole["checked"] == again["checked"] == FRAMES
    assert [i["kind"] for i in whole["issues"]] == [i["kind"] for i in again["issues"]]
    a, b = (list(read_frames(probe(r["pack"]), 320, 540)) for r in (whole, again))
    assert len(a) == len(b) == FRAMES and max(float(np.abs(x.astype(int) - y).mean()) for x, y in zip(a, b)) < 4


def test_a_repair_after_a_stop_changes_only_its_piece(film, studio, tmp_path, monkeypatch):
    with pytest.raises(flow.Cancelled):
        make(film, studio, tmp_path / "p", monkeypatch, after=30).run()
    make(film, studio, tmp_path / "p", monkeypatch).run()
    store = AlphaStore(tmp_path / "p/full/alpha")
    before = {f: f.stat().st_mtime_ns for f in (tmp_path / "p/full").glob("pack_*/seg_*")}
    w = W.GrayWriter(store.dir / "patch_1.mkv", store.width, store.height, 30)
    for _ in range(4):
        w.write(np.full((store.height, store.width), 255, np.uint8))
    w.close()
    (store.dir / "patch_1.json").write_text(json.dumps(dict(id="1", first=80, count=4)))
    out = make(film, studio, tmp_path / "p", monkeypatch, kind="repack", base="full").run()
    after = {f: f.stat().st_mtime_ns for f in (tmp_path / "p/full").glob("pack_*/seg_*")}
    i, _ = store.layout.at(80)
    assert out["frames"] == FRAMES and out["pass_through"]
    assert {f.name[:9] for f in after if f not in before} == {f"seg_{i:05d}"}
    picture = list(read_frames(probe(out["pack"]), 320, 540))
    assert picture[81][400:500].mean() > 250 and picture[70][400:500].mean() < 250                  # the matte tile is white only where the patch is


def test_the_export_goes_on_at_the_same_picture(film, studio, tmp_path, monkeypatch):
    make(film, studio, tmp_path / "p", monkeypatch).run()
    o = lambda name: dict(height=180, fps="source", codec="h264", quality="max", path=str(tmp_path / name))
    whole = make(film, studio, tmp_path / "p", monkeypatch, kind="export", export=o("whole.mp4")).run()
    with pytest.raises(flow.Cancelled):
        make(film, studio, tmp_path / "p", monkeypatch, kind="export", export=o("parts.mp4"), after=47).run()
    job = make(film, studio, tmp_path / "p", monkeypatch, kind="export", export=o("parts.mp4"))
    parts = job.run()
    assert next(m["done"] for m in job.said if m["type"] == "progress") > 47
    a, b = (list(read_frames(probe(r["path"]), 320, 180)) for r in (whole, parts))
    assert len(a) == len(b) == FRAMES and max(float(np.abs(x.astype(int) - y).mean()) for x, y in zip(a, b)) < 2
    assert all(c["ok"] for c in parts["checks"] if "froz" not in json.dumps(c).lower()), parts["checks"]


def test_when_other_programs_need_the_memory(film, studio, tmp_path, monkeypatch):
    whole = make(film, studio, tmp_path / "whole", monkeypatch).run()
    job = make(film, studio, tmp_path / "p", monkeypatch)
    free = iter([8e9] * 3 + [0.6e9] * 2)
    job.memory = flow.Memory(lambda: next(free, 9e9))
    monkeypatch.setattr(flow.time, "monotonic", (lambda real: lambda c=[0.0]: c.__setitem__(0, c[0] + .12) or real() + c[0])(flow.time.monotonic))      # a second passes every few pictures
    out = job.run()
    assert job.memory.breaks == 1 and job.memory.lean and [m["key"] for m in job.said if m["type"] == "note"] == ["note_memory"]
    assert out["frames"] == whole["frames"] and (mattes(tmp_path / "whole") == mattes(tmp_path / "p")).all()


def test_the_window_was_ended_from_outside(monkeypatch):
    class Closed:
        def write(self, _):
            raise OSError(22, "Invalid argument")

        def flush(self):
            pass
    monkeypatch.setattr(flow, "window_gone", flow.threading.Event())
    monkeypatch.setattr(sys, "stdout", Closed())
    c = flow.Control(None)
    assert not c.stopping()
    flow.emit(type="progress")                                                                      # no error, the job ends by itself
    c.asked = 0
    assert c.stopping()
    with pytest.raises(flow.Cancelled):
        c.check()


def test_a_matte_of_an_older_version_keeps_its_long_pieces(tmp_path):
    meta = dict(source="s", engine="e", first=0, count=600, width=64, height=36)
    old = AlphaStore.create(tmp_path / "a", **meta, seg=240)
    old.seg(0).write_bytes(b"x")
    save_state(old.state(0), engine={})
    now = AlphaStore.create(tmp_path / "a", **meta)
    assert now.frames_ready == 240 and len(now.layout) == 3
    (tmp_path / "a" / "meta.json").write_text(json.dumps(meta))                                     # even older: the length was not written down
    assert AlphaStore(tmp_path / "a").frames_ready == 240


def test_layout():
    a = Layout(150, 60)
    assert a.starts == [0, 60, 120, 150] and a.at(0) == (0, 0) and a.at(119) == (1, 59) and a.at(149) == (2, 29) and all(a.regular(i) for i in range(3))
    b = Layout(150, 60, {0: 23, 2: 5})
    assert b.starts == [0, 23, 83, 88, 148, 150] and b.at(23) == (1, 0) and b.at(149) == (4, 1) and not any(b.regular(i) for i in range(5))
    assert W.runs([0, 1, 2, 5, 6, 9]) == [[0, 1, 2], [5, 6], [9]] and W.runs([0, 1, 2], {0: True}.get) == [[0], [1, 2]]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_two_workers_never_write_into_one_project(tmp_path):
    code = "import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from printivo_studio.core.worker import ProjectLock\nwith ProjectLock(Path(sys.argv[2])): print('in', flush=True); sys.stdin.read()"
    other = subprocess.Popen([sys.executable, "-c", code, str(Path(W.__file__).parents[2]), str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ))
    assert other.stdout.readline().strip() == "in"
    with pytest.raises(flow.JobError):
        W.ProjectLock(tmp_path, 0.5).__enter__()
    other.kill()                                                                                    # like a power cut: the lock opens by itself
    other.wait()
    with W.ProjectLock(tmp_path, 5):
        pass


def test_a_damaged_list_of_short_pieces_is_counted_again(film, studio, tmp_path, monkeypatch):
    make(film, studio, tmp_path / "whole", monkeypatch).run()
    with pytest.raises(flow.Cancelled):
        make(film, studio, tmp_path / "p", monkeypatch, after=80).run()
    store = AlphaStore(tmp_path / "p/full/alpha")
    ready, cuts = store.frames_ready, store.dir / "cuts.json"
    cuts.write_bytes(b"\0" * 12)                                                                    # what a power cut leaves behind
    store.state(store.finished_segments - 1).write_bytes(b"")
    assert AlphaStore(store.dir).frames_ready == ready
    make(film, studio, tmp_path / "p", monkeypatch).run()
    a, b = mattes(tmp_path / "whole"), mattes(tmp_path / "p")
    assert len(a) == len(b) == FRAMES and (a[:ready] == b[:ready]).all() and np.abs(a[-20:].astype(int) - b[-20:]).mean() < 6


def test_a_list_that_is_held_is_not_taken_for_an_empty_one(tmp_path, monkeypatch):
    from printivo_studio.core import chunks
    chunks.save_cuts(tmp_path, {1: 7})
    monkeypatch.setattr(chunks.time, "sleep", lambda s: None)
    real, times = Path.read_bytes, [3]

    def held(self):
        if times[0]:
            times[0] -= 1
            raise PermissionError(13, "held")
        return real(self)
    monkeypatch.setattr(Path, "read_bytes", held)
    assert chunks.load_cuts(tmp_path) == {1: 7}
    times[0] = 1000
    with pytest.raises(OSError):
        chunks.load_cuts(tmp_path)


def test_an_export_piece_without_a_picture(film, studio, tmp_path, monkeypatch):
    make(film, studio, tmp_path / "p", monkeypatch).run()
    monkeypatch.setattr(W.Job, "EXPORT", 149)                                                       # the last piece has one picture, at an odd place: none is left of it at half the speed
    out = make(film, studio, tmp_path / "p", monkeypatch, kind="export", export=dict(height=180, fps="15", codec="h264", quality="max", path=str(tmp_path / "half.mp4"))).run()
    assert out["frames"] == 75 == len(list(read_frames(probe(out["path"]), 320, 180)))
    assert all(c["ok"] for c in out["checks"] if "froz" not in json.dumps(c).lower()), out["checks"]


def test_old_pieces_of_other_exports_go_and_new_ones_stay(film, studio, tmp_path, monkeypatch):
    make(film, studio, tmp_path / "p", monkeypatch).run()
    old, new = tmp_path / "p/export_old", tmp_path / "p/export_new"
    for d, age in ((old, 3 * 86400), (new, 60)):
        d.mkdir()
        (d / "seg_00000.mp4").write_bytes(b"x")
        os.utime(d / "seg_00000.mp4", (flow.time.time() - age,) * 2)
    make(film, studio, tmp_path / "p", monkeypatch, kind="export", export=dict(height=180, fps="source", codec="h264", quality="max", path=str(tmp_path / "x.mp4"))).run()
    assert not old.exists() and new.exists()


def test_a_stop_before_a_corrected_place_without_smoothing(film, studio, tmp_path, monkeypatch):
    """Smoothing off, a correction only behind the place where the work stops: the short piece needs no second file."""
    for name, after in (("whole", None), ("p", 30)):
        folder = tmp_path / name
        (folder / "corrections").mkdir(parents=True)
        cor = [dict(id=1, frame=50, first=48, last=52, mode="keep", strokes=[dict(points=[[.5, .5], [.6, .5]], size=.1)])]
        job = make(film, studio, folder, monkeypatch, after=after)
        job.look = type(job.look)(**{**job.look.__dict__, "temporal": 0.0}) if hasattr(job.look, "__dict__") else job.look
        monkeypatch.setattr(W.Job, "_smooth_file", lambda self, store, repairs, i, cor=cor: store.dir / f"smooth_{i:05d}_t.mkv" if store.layout.starts[i] <= 50 < store.layout.starts[i + 1] else None)
        if after:
            with pytest.raises(flow.Cancelled):
                job.run()
            store = AlphaStore(folder / "full/alpha")
            assert store.layout.size(0) < 48 and store.has(0) and not list(store.dir.glob("smooth_*"))


def test_a_paused_job_notices_that_its_window_is_gone(tmp_path, monkeypatch):
    word = tmp_path / "job.control"
    word.write_text("pause")
    said = []

    def emit(**m):
        said.append(m["type"])
        if len(said) > 2:                                                                           # the pipe to the window breaks during the pause
            flow.window_gone.set()
    monkeypatch.setattr(flow, "window_gone", flow.threading.Event())
    monkeypatch.setattr(flow, "emit", emit)
    monkeypatch.setattr(flow.time, "sleep", lambda s: None)
    monkeypatch.setattr(flow.time, "monotonic", lambda c=[100.0]: c.__setitem__(0, c[0] + .5) or c[0])
    with pytest.raises(flow.Cancelled):
        flow.Control(word).check()
    assert said[:3] == ["paused", "alive", "alive"]
