"""The empty room: live from a photograph (live/room.py), in a film learned from the film itself (pipeline/room.py)."""
import numpy as np
import pytest

from printivo_studio.live.room import SHOTS, LiveRoom
from printivo_studio.pipeline import room as film

W, H = 1280, 720
YELLOW, SKIN, SHIRT = (240, 195, 20), (205, 150, 125), (40, 60, 90)
rng = np.random.default_rng(3)
WALL = np.clip(np.linspace(90, 150, W)[None, :, None] + rng.normal(0, 6, (H // 8, W // 8, 1)).repeat(8, 0).repeat(8, 1), 0, 255).repeat(3, 2)


def scene(x=0, person=True, chair=0, shirt=SHIRT):
    """Picture, right matte and place of the chair. The chair stands behind the head and looks out on the right."""
    p, m, c = WALL.copy(), np.zeros((H, W), np.float32), np.zeros((H, W), bool)
    c[150:420, 640 + chair:800 + chair] = True
    p[c] = YELLOW
    if person:
        yy, xx = np.mgrid[:H, :W]
        body = (xx > 420 + x) & (xx < 860 + x) & (yy > 420)
        head = ((xx - 640 - x) / 95) ** 2 + ((yy - 290) / 135) ** 2 < 1
        p[body], p[head] = shirt, SKIN
        m[body | head] = 1
        c &= m == 0
    return np.clip(p + rng.normal(0, 1.5, (H, W, 3)), 0, 255).astype(np.uint8), m, c


def photographed():
    r = LiveRoom(W, H)
    r.photograph()
    for _ in range(SHOTS):
        assert not r.ready
        r(scene(person=False)[0], np.zeros((H, W), np.float16))
    assert r.ready and r.presenter == 0
    return r


@pytest.mark.parametrize("chair", [0, 40])                                       # where it was photographed, and turned with the presenter
def test_the_chair_goes_and_the_presenter_stays(chair):
    r = photographed()
    for i in range(16):
        rgb, right, seat = scene(x=i * 2, chair=chair)
        out = r(rgb, (right + seat).astype(np.float16))                          # the network took the chair along
    inside = np.zeros((H, W), bool)
    inside[160:410, 648 + chair:792 + chair] = True
    assert out[seat & inside].mean() < 0.12
    assert np.abs(out - right)[right > 0].mean() < 0.01


def test_a_shirt_in_the_colour_of_the_chair_stays():
    r = photographed()
    for i in range(16):
        rgb, right, _ = scene(x=i * 2, shirt=YELLOW)
        out = r(rgb, right.astype(np.float16))
    assert np.abs(out - right).mean() < 0.004


def test_without_a_photograph_nothing_is_touched():
    r = LiveRoom(W, H)
    rgb, right, seat = scene()
    m = (right + seat).astype(np.float16)
    assert r(rgb, m) is m
    r = photographed()
    r.forget()
    assert not r.ready and r(rgb, m) is m


def test_somebody_in_the_picture_is_noticed():
    r = LiveRoom(W, H)
    r.photograph()
    for _ in range(SHOTS):
        rgb, right, _ = scene()
        r(rgb, right.astype(np.float16))
    assert r.presenter > 0.08


# --- a film -----------------------------------------------------------------------------------------------------
def frames(n, step=24, lost=()):
    """A presenter who walks through a still room; in the pictures `lost` the matte has no lower body."""
    out, right, matte = [], [], []
    for i in range(n):
        rgb, m, _ = scene(x=i * step - 380, chair=-560)
        out.append(rgb), right.append((m * 255).astype(np.uint8))
        a = right[-1].copy()
        if i in lost:
            a[560:] = 0
        matte.append(a)
    return out, right, matte


def test_the_room_is_learned_and_lost_parts_come_back():
    n, lost = 32, list(range(12, 17))
    pictures, right, matte = frames(n, lost=lost)
    room = film.Room.learn([(pictures[i], matte[i]) for i in range(0, n, 2)])
    assert room is not None
    marks = [(r > a).astype(np.uint8)[::4, ::4] for r, a in zip(right, matte)]   # as the quality check gives them: small
    marks[13][:] = marks[15][:] = 0                                              # it does not see every one of them
    back = film.bring_back(room, pictures, matte, marks)
    assert set(lost) <= set(back)
    for i in lost:
        before = np.abs(matte[i].astype(int) - right[i]).mean()
        after = np.abs(np.asarray(back[i]).astype(int) - right[i]).mean()
        assert after < before * 0.25, (i, before, after)


def test_a_moving_camera_gives_no_room():
    pictures, _, matte = frames(24)
    assert film.Room.learn([(np.roll(p, i * 23, axis=1), np.roll(m, i * 23, axis=1)) for i, (p, m) in enumerate(zip(pictures, matte))]) is None


# --- the whole job ----------------------------------------------------------------------------------------------
LOST = range(60, 66)


class Forgets:
    """Stands in for the network: knows the presenter by the colours, but loses the lower body at one place of the film."""
    device_name = "test"

    def reset(self):
        pass

    def warm(self, f):
        pass

    def step(self, f):
        from printivo_studio.engines.base import Matte
        x = f.astype(int)
        a = ((x.max(-1) - x.min(-1)) > 26).astype(np.float32)                    # the room is grey
        at = np.flatnonzero(a[-20:].mean(0) > 0.5)
        if len(at) and LOST[0] * 8 - 380 + 420 - 4 <= at[0] * W / f.shape[1] < LOST[-1] * 8 - 380 + 420 + 4:
            a[int(f.shape[0] * 0.78):] = 0
        return Matte(a)

    def export_state(self):
        return {}

    def import_state(self, s):
        pass


def test_a_job_brings_lost_parts_back_once(tmp_path, monkeypatch):
    import subprocess

    import cv2
    from test_resume import make

    from printivo_studio.core.chunks import AlphaStore
    from printivo_studio.media.probe import NO_WINDOW
    film_file, studio = tmp_path / "film.mp4", tmp_path / "studio.png"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "640x360", "-r", "30", "-i", "-", "-c:v", "libx264", "-crf", "8", "-pix_fmt", "yuv420p",
                          str(film_file)], stdin=subprocess.PIPE, creationflags=NO_WINDOW)
    right = []
    for i in range(120):
        rgb, m, _ = scene(x=i * 8 - 380, chair=-3000)
        p.stdin.write(cv2.resize(rgb, (640, 360), interpolation=cv2.INTER_AREA).tobytes())
        right.append(m)
    p.stdin.close()
    assert p.wait(30) == 0
    cv2.imwrite(str(studio), np.full((360, 640, 3), 90, np.uint8))
    out = make(film_file, studio, tmp_path / "p", monkeypatch, engine=Forgets).run()
    assert out["repair_seconds"] > 0
    assert out["repaired"] == 1 and not [i for i in out["issues"] if i["kind"] in ("lost", "hole")], out["issues"]
    store = AlphaStore(tmp_path / "p/full/alpha")
    assert store.complete and (store.dir / "looked_after.json").exists()
    good, raw = (list(store.read(0, patched=x)) for x in (True, False))
    size = (store.width, store.height)
    for n in LOST:
        want = cv2.resize(right[n], size, interpolation=cv2.INTER_AREA) * 255
        assert np.abs(good[n] - want).mean() < 0.3 * np.abs(raw[n] - want).mean(), n
    again = make(film_file, studio, tmp_path / "p", monkeypatch, engine=Forgets)
    assert again.run()["repaired"] == 1 and "stage_bring_back" not in [m.get("key") for m in again.said]


def test_no_time_is_lost_where_nothing_can_be_brought_back(tmp_path, monkeypatch):
    """A moving camera shows no empty room: three places are looked at, the slow comparison never starts."""
    from types import SimpleNamespace

    from printivo_studio.core import worker
    from printivo_studio.pipeline import quality, room
    asked, checked = [], []
    monkeypatch.setattr(room.Room, "learn", classmethod(lambda cls, pairs: asked.append(len(pairs))))
    monkeypatch.setattr(quality.QualityMonitor, "update", lambda self, *a: checked.append(a))
    monkeypatch.setattr(worker, "read_frames", lambda info, w, h, first, count, threads: (np.zeros((36, 64, 3), np.uint8) for _ in range(count)))
    monkeypatch.setattr(worker, "emit", lambda **m: None)
    job = worker.Job.__new__(worker.Job)
    job.info, job.aw, job.ah, job.fps, job.control = None, 64, 36, 30, SimpleNamespace(check=lambda: None)
    job._rows = lambda work, first, count: [dict(frame=n, lost_pct=5.0 if n % 200 < 5 else 0.0) for n in range(count)]
    store = SimpleNamespace(dir=tmp_path, first=0, count=6000, read=lambda first, patched: (np.zeros((36, 64), np.uint8) for _ in range(6000 - first)))
    assert job._look_after(store, tmp_path) == 0
    assert len(asked) == 3 and not checked and (tmp_path / "looked_after.json").exists()


def test_camera_switched_off_during_the_photograph(monkeypatch):
    """Half a photograph is thrown away: the next session would complete it with the presenter in the picture."""
    import threading

    from printivo_studio.live import session
    monkeypatch.setattr(session, "tell", lambda **k: None)
    s = session.Session.__new__(session.Session)
    s.room, s.ending, s.photo_at = LiveRoom(W, H), threading.Event(), 0.0
    wait = s.ending.wait

    def shots(seconds):
        s.room(scene(person=False)[0], np.zeros((H, W), np.float16))                # some pictures arrive, then the camera goes off
        s.ending.set()
        return wait(seconds)
    s.ending.wait = shots
    s._photo()
    for _ in range(SHOTS):
        rgb, right, _ = scene()
        s.room(rgb, right.astype(np.float16))
    assert not s.room.ready
