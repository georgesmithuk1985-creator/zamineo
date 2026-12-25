"""What keeps the program quick, and the camera beside other programs. No camera is opened here."""
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from printivo_studio.core.store import Store
from printivo_studio.live import devices, mf
from printivo_studio.ui.quick import QuickStore


# --- settings: from memory, written behind the click ------------------------------------------------------------------
def test_a_click_does_not_wait_for_a_slow_drive(tmp_path, monkeypatch):
    s = QuickStore(tmp_path / "library.db")
    real = Store.set_setting
    monkeypatch.setattr(Store, "set_setting", lambda self, k, v: (time.sleep(0.4), real(self, k, v))[1])
    t = time.perf_counter()
    for n in range(20):
        s.set_setting("volume", n)
    assert s.get_setting("volume") == 19 and time.perf_counter() - t < 0.1
    assert s.flush(5)
    assert Store(tmp_path / "library.db").get_setting("volume") == 19
    s.close()


def test_closing_keeps_the_last_settings(tmp_path):
    s = QuickStore(tmp_path / "library.db")
    s.set_setting("theme", "a")
    s.set_setting("theme", {"name": "b", "list": [1, 2]})
    s.close()
    again = QuickStore(tmp_path / "library.db")
    assert again.get_setting("theme") == {"name": "b", "list": [1, 2]} and again.all_settings()["theme"]["name"] == "b"
    assert again.get_setting("not there", 5) == 5
    again.close()


def test_a_setting_that_could_not_be_written_is_written_later(tmp_path, monkeypatch):
    s = QuickStore(tmp_path / "library.db")
    real, tries = Store.set_setting, []

    def sometimes(self, k, v):
        tries.append(k)
        if len(tries) == 1:
            raise OSError("drive gone")
        real(self, k, v)
    monkeypatch.setattr(Store, "set_setting", sometimes)
    s.set_setting("a", 1)
    assert s.flush(8) and len(tries) == 2 and Store(tmp_path / "library.db").get_setting("a") == 1
    s.close()


def test_a_value_handed_out_is_a_copy(tmp_path):
    s = QuickStore(tmp_path / "library.db")
    s.set_setting("d", {"x": [1]})
    s.get_setting("d")["x"].append(2)
    s.all_settings()["d"]["x"].append(3)
    assert s.get_setting("d") == {"x": [1]}
    s.close()


# --- camera -----------------------------------------------------------------------------------------------------------
F = lambda kind, w, h, fps=30.0: mf.Format(kind, w, h, fps, 0, True, 2)


@pytest.mark.parametrize("formats,height,wanted", [
    ([F("YUY2", 1920, 1080, 5), F("MJPG", 1920, 1080), F("MJPG", 4000, 3000), F("NV12", 1280, 720)], 1080, 1),      # the owner's webcam: 1080 only quick as MJPG
    ([F("YUY2", 1920, 1080, 5), F("MJPG", 1920, 1080), F("MJPG", 4000, 3000), F("NV12", 1280, 720)], 720, 3),
    ([F("H264", 1920, 1080), F("YUY2", 640, 480)], 1080, 1),                                                       # a format nobody here can read is left out
    ([F("MJPG", 1920, 1080, 60), F("MJPG", 1920, 1080, 30)], 1080, 1),
    ([F("NV12", 3840, 2160), F("NV12", 1600, 900)], 1080, 1),
    ([F("H264", 1920, 1080)], 1080, None)])
def test_best_format(formats, height, wanted):
    assert mf.best(formats, height) == wanted


def test_both_ways_of_naming_a_camera_meet():
    a = r"@device_pnp_\\?\usb#vid_eba4&pid_1303&mi_00#8&26274824&0&0000#{65e8773d-8f56-11d0-a3b9-00a0c9223196}\global"
    b = r"\\?\USB#vid_eba4&pid_1303&mi_00#8&26274824&0&0000#{e5323777-f976-4f5b-9b55-b94699c46e44}\global"
    assert mf.same_device(a) == mf.same_device(b) != mf.same_device(b.replace("1303", "1304"))


class FakeReader:
    """Plays a camera: alone it refuses like Windows does when another program is using it."""
    taken, silent, opened, formats = True, False, [], [F("NV12", 320, 180)]

    def __init__(self, link, height, shared):
        FakeReader.opened.append(shared)
        self.shared, self.n, self.gone = shared, 0, threading.Event()
        self.format = self.formats[0]

    def read(self):
        if FakeReader.taken and not self.shared:
            raise mf.MFError("picture", -1072875772)
        if self.gone.wait(30 if FakeReader.silent else 0.01):
            raise mf.MFError("camera ended", 0)
        self.n += 1
        f = self.formats[min(self.n // 20, len(self.formats) - 1)]
        return f, self.n / 30, bytes([90]) * (f.w * f.h * 3 // 2)

    def interrupt(self):
        self.gone.set()

    def close(self):
        self.gone.set()


@pytest.fixture
def fake(monkeypatch):
    FakeReader.taken, FakeReader.silent, FakeReader.opened, FakeReader.formats = True, False, [], [F("NV12", 320, 180)]
    monkeypatch.setattr(devices, "SILENT", 0.3)
    monkeypatch.setattr(mf, "Reader", FakeReader)
    monkeypatch.setattr(mf, "running", lambda: threading.Lock())
    monkeypatch.setattr(devices.Camera, "_link", lambda self: "link")
    return FakeReader


def watch(seconds=0.4, until=None):
    said = []
    c = devices.Camera("x", 1080, lambda s, d="": said.append(s))
    c.start()
    end = time.perf_counter() + 5
    while time.perf_counter() < end and not (until(c) if until else c.count > 10):
        time.sleep(0.01)
    return c, said


def test_a_camera_that_another_program_uses_is_used_together_with_it(fake):
    c, said = watch()
    assert c.count > 10 and c.shared and said == ["on"] and fake.opened == [False, True] and c.size == (320, 180)
    assert int(np.median(c.latest.nv12)) == 90 and c.latest.full_range and not c.latest.bt709
    c.stop(), c.join(3)
    assert not c.is_alive()


def test_a_free_camera_is_opened_alone(fake):
    fake.taken = False
    c, said = watch()
    assert not c.shared and fake.opened == [False] and said == ["on"]
    c.stop(), c.join(3)


def test_another_size_from_the_other_program_does_not_stop_the_picture(fake):
    fake.formats = [F("NV12", 320, 180), F("NV12", 640, 360)]
    c, said = watch(until=lambda c: c.count > 60)
    assert "failed" not in said and "lost" not in said and len(fake.opened) >= 4
    c.stop(), c.join(3)


def test_a_silent_camera_is_opened_again(fake):
    c, _ = watch()
    before, fake.silent = len(fake.opened), True
    end = time.perf_counter() + 5
    while time.perf_counter() < end and len(fake.opened) == before:
        c.watch()
        time.sleep(0.01)
    fake.silent = False
    c.wake()                                                                                  # the wait that began while it was silent
    n, end = c.count, time.perf_counter() + 5
    while time.perf_counter() < end and c.count < n + 10:
        time.sleep(0.01)
    assert len(fake.opened) > before and c.count >= n + 10
    c.stop(), c.join(3)


def test_a_camera_that_never_sends_a_picture_is_reported(fake):
    fake.silent = True
    said = []
    c = devices.Camera("x", 1080, lambda s, d="": said.append((s, d)))
    c.start()
    end = time.perf_counter() + 6
    while time.perf_counter() < end and not said:
        c.watch()
        time.sleep(0.01)
    assert said and said[0][0] == "failed" and fake.opened[0] is False
    begin = time.perf_counter()
    c.stop(), c.join(3)
    assert not c.is_alive() and time.perf_counter() - begin < 1.5


@pytest.mark.parametrize("kind,line", [("NV12", 0), ("NV12", 384), ("YUY2", 0), ("YUY2", 704)])
def test_uncompressed_pictures_with_longer_lines(kind, line):
    w, h = 320, 180
    wide, rows = (w, h * 3 // 2) if kind == "NV12" else (w * 2, h)
    f = mf.Format(kind, w, h, 30, line, True, 2)
    data = np.full((rows, line or wide), 7, np.uint8)
    data[:, :wide] = 120
    frame = devices.Camera._raw(f, data.tobytes())
    assert (frame.width, frame.height) == (w, h) and set(np.unique(frame.to_ndarray(format="nv12", src_color_range="JPEG", dst_color_range="JPEG"))) <= {119, 120, 121}
    assert devices.Camera._raw(f, b"12") is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
def test_the_list_of_windows_can_be_read():
    assert all(c["name"] and c["link"] for c in mf.list_cameras())


# --- the window ---------------------------------------------------------------------------------------------------------
def test_nothing_turns_while_nobody_sees_it():
    """An endless animation redraws the whole window at the full rate of the monitor, also when it is hidden."""
    for f in (Path(__file__).parents[1] / "src/printivo_studio/qml").rglob("*.qml"):
        for line in f.read_text("utf-8").splitlines():
            if "loops: Animation.Infinite" in line and "running:" in line:
                rule = line.split("running:")[1].split(";")[0]
                assert "visible" in rule or "busy" in rule, (f.name, rule)
                assert "parent.visible" not in rule, (f.name, "parent of an animation is not the item")


# --- processing ---------------------------------------------------------------------------------------------------------
@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
@pytest.mark.parametrize("wanted", [None, False, True])
def test_processing_gives_way_to_other_programs_only_when_the_user_wants_it(tmp_path, wanted):
    """Beside programs that use the whole processor a job with low priority got 0 s of processor time in 5 s (measured on 24 December 2026).
    One step above normal, so that the card does not wait for the hand-over of every picture (measured on 25 December)."""
    import json
    import subprocess

    import psutil
    from printivo_studio.ui.controller import DEFAULTS
    job = dict(id="x", kind="check", log_dir=str(tmp_path))
    if wanted is not None:
        job["low_priority"] = wanted
    (tmp_path / "job.json").write_text(json.dumps(job), "utf-8")
    code = ("import sys, psutil\nfrom printivo_studio.core import worker as w\n"
            "w.Job = lambda *a: type('J', (), {'run': lambda self: {'kind': 'check'}})()\nw.main(sys.argv[1])\nprint('priority', int(psutil.Process().nice()))")
    out = subprocess.run([sys.executable, "-X", "utf8", "-c", code, str(tmp_path / "job.json")], capture_output=True, text=True, timeout=100, creationflags=0x08000000 | 0x20)
    assert out.stdout.strip().splitlines()[-1] == f"priority {int(psutil.BELOW_NORMAL_PRIORITY_CLASS if wanted else psutil.ABOVE_NORMAL_PRIORITY_CLASS)}", out.stderr[-400:]
    assert DEFAULTS["low_priority"] is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows")
@pytest.mark.parametrize("mine,expected", [(0x8000, 0x8000), (0x20, 0x20), (0x4000, 0x4000)])
def test_programs_that_read_for_the_window_keep_its_priority(mine, expected):
    """The python.exe of a virtual environment only starts another one, which changes the priority: so the real one is asked."""
    import subprocess
    tool = "import ctypes;k=ctypes.windll.kernel32;k.GetCurrentProcess.restype=ctypes.c_void_p;me=ctypes.c_void_p(k.GetCurrentProcess())"
    code = (f"{tool}\nk.SetPriorityClass(me, {mine})\nimport subprocess, sys, tempfile\nfrom printivo_studio.media.video_io import _start_reading\n"
            f"p, out = _start_reading([sys._base_executable, '-c', {tool + ';print(k.GetPriorityClass(me))'!r}], tempfile.TemporaryFile())\nprint(out.read(100).decode())\np.wait()")
    out = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True, timeout=100, creationflags=0x08000000)
    assert out.stdout.split() == [str(expected)], out.stderr[-400:]


# --- a correction is answered at once, and a film that is saved meanwhile contains it ---------------------------------------
@pytest.mark.parametrize("error", [None, OSError("disk")])
def test_saving_waits_for_a_correction_that_is_still_being_made(tmp_path, error):
    from types import SimpleNamespace
    from printivo_studio.ui.controller import Controller
    said, tasks, saved = [], [], []
    p = {"id": 4, "name": "film", "source_path": "x.mov", "pack": {"kind": "stable"}}
    store = SimpleNamespace(project_folder=lambda i: tmp_path, get_project=lambda i: p)
    c = SimpleNamespace(_current=lambda: p, store=store, pid=4, _v={"project": {"full_alpha": True}}, _correcting=set(), _waiting_export=None,
                        _say=lambda kind, key, **k: said.append(key), _run=lambda work, done: tasks.append(done), _refresh_project=lambda: None, _repack=lambda p: None,
                        _enqueue=lambda kind, data: saved.append(data["export"]["height"]))
    c.startExport = lambda options: Controller.startExport(c, options)
    options = '{"height": 1080, "folder": "%s"}' % tmp_path.as_posix()
    strokes = '[{"mode": "keep", "size": 0.1, "points": [[0.5, 0.5]]}]'
    Controller.applyCorrection(c, 3, strokes, 2)
    Controller.applyCorrection(c, 9, strokes, 2)
    assert said == ["info_correcting"] * 2                                  # at the click, before any work is done
    c.startExport(options)
    assert not saved and said[-1] == "info_queued"
    tasks[0](5, None)
    assert not saved                                                        # the second correction is still being made
    tasks[1](5 if error is None else None, error)
    assert saved == ([1080] if error is None else [])
    assert "err_export_waiting" in said if error else said[-1] == "ok_correction"
    if error:
        c.startExport(options)
        assert saved == [1080]
