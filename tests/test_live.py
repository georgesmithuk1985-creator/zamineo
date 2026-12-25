"""The page "Live": picture work, recording, broadcast and the whole helper process. A clip made here plays the part of camera and
microphone; the broadcast goes to a receiver on this computer. No camera is opened and nothing leaves the computer."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import av
import numpy as np
import pytest

from printivo_studio.live.blend import LiveBlend, NoGraphics, cover
from printivo_studio.live.sinks import Sink
from printivo_studio.pipeline.renderer import Look

ROOT = Path(__file__).resolve().parents[1]
KEY = "secret-key-4711"
APP = os.environ.get("PRINTIVO_APP")                                             # folder of a finished program: the whole helper is tested there


def nv12(w, h, y, cb=128, cr=128):
    a = np.empty((h * 3 // 2, w), np.uint8)
    a[:h], a[h:, 0::2], a[h:, 1::2] = y, cb, cr
    return a


@pytest.fixture(scope="module")
def blend():
    try:
        return LiveBlend(1280, 720, (768, 432))
    except NoGraphics:
        pytest.skip("no graphics card with OpenCL")


RED = 16 + 219 * (0.2126 * 200 + 0.7152 * 40 + 0.0722 * 40) / 255                # the studio of this test as BT.709 brightness


@pytest.mark.parametrize("w,h", [(1280, 720), (1920, 1080), (640, 480)])
def test_person_and_studio_keep_their_colours(blend, w, h):
    """Every wide camera fills the picture; where the mask is 1 the camera is seen, where it is 0 the studio."""
    blend.set_studio(np.full((720, 1280, 3), (200, 40, 40), np.uint8))
    shot, rgb = blend.camera(nv12(w, h, 120))
    assert rgb.shape == (432, 768, 3) and abs(int(rgb.mean()) - round((120 - 16) * 255 / 219)) <= 2
    mask = np.zeros((432, 768), np.float16)
    mask[:, :384] = 1
    out = blend.finish(shot, mask, Look(), None)
    assert out.shape == (1080, 1280)
    left, right = out[4:716, 4:560], out[4:716, 720:1276]
    assert abs(float(left.mean()) - 120) < 2 and left.std() < 2                  # the camera, unchanged
    assert abs(float(right.mean()) - RED) < 3 and right.std() < 2


def test_upright_phone_picture_is_shown_whole(blend):
    blend.set_studio(np.full((720, 1280, 3), (200, 40, 40), np.uint8))
    shot, _ = blend.camera(nv12(720, 1280, 120))
    out = blend.finish(shot, np.ones((432, 768), np.float16), Look(), None)
    assert abs(float(out[4:716, 450:830].mean()) - 120) < 2 and abs(float(out[4:716, 4:420].mean()) - RED) < 3


def test_size_place_and_light(blend):
    blend.set_studio(np.full((720, 1280, 3), (200, 40, 40), np.uint8))
    shot, _ = blend.camera(nv12(1280, 720, 120))
    ones = np.ones((432, 768), np.float16)
    out = blend.finish(shot, ones, Look(fg_scale=0.5, fg_x=0.2), None)           # half size, standing on the lower edge, moved to the right
    assert abs(float(out[400:700, 620:1180].mean()) - 120) < 2 and abs(float(out[20:330].mean()) - RED) < 3 and abs(float(out[400:700, 20:540].mean()) - RED) < 3
    assert float(blend.finish(shot, ones, Look(exposure=0.5), None)[:720].mean()) > 135


def test_cover_never_leaves_an_empty_edge():
    for w, h in ((1920, 1080), (640, 480), (1280, 800), (2560, 1080)):
        x, y, sx, sy = cover(w, h)
        assert min(x, y) >= -1e-6 and x + sx <= 1 + 1e-6 and y + sy <= 1 + 1e-6 and abs((sx * w) / (sy * h) - 16 / 9) < 0.01


def feed(sink, seconds, fps=30):
    picture, start, n, at = nv12(1280, 720, 90), time.perf_counter(), 0, 0
    at = int((start - sink.epoch) * 48000)
    while time.perf_counter() - start < seconds:
        t = start + n / fps
        time.sleep(max(0, t - time.perf_counter()))
        p = picture.copy()
        p[:, (n * 8) % 1200:(n * 8) % 1200 + 60] = 200
        sink.video(t, p)
        want = int((t - sink.epoch) * 48000)
        if want > at:
            sink.audio(at, np.full((2, want - at), 0.1, np.float32))
            at = want
        n += 1


def packets(file, kind):
    with av.open(str(file)) as c:
        s = getattr(c.streams, kind)[0]
        return [float(p.pts * p.time_base) for p in c.demux(s) if p.pts is not None]


@pytest.mark.parametrize("fps", [30, 17])
def test_recording_has_a_steady_rate_and_begins_at_zero(tmp_path, fps):
    s = Sink(str(tmp_path / "a.mp4"), (1280, 720), 6_000_000, time.perf_counter())
    s.start()
    feed(s, 3, fps)
    assert s.finish()
    v, a = sorted(packets(tmp_path / "a.mp4", "video")), packets(tmp_path / "a.mp4", "audio")
    assert v[0] == 0 and abs(a[0]) < 0.03 and max(np.diff(v)) < 0.034 and 2.5 < v[-1] < 3.4 and abs(v[-1] - a[-1]) < 0.25


def test_recording_survives_a_crash(tmp_path):
    code = (f"import sys,time,os;sys.path[:0]=[r'{ROOT / 'tests'}',r'{ROOT / 'src'}'];from test_live import *;"
            f"s=Sink(r'{tmp_path / 'c.mp4'}',(1280,720),6_000_000,time.perf_counter());s.start();feed(s,6);os._exit(9)")
    assert subprocess.run([sys.executable, "-X", "utf8", "-c", code], stdin=subprocess.DEVNULL, timeout=60).returncode == 9
    assert sorted(packets(tmp_path / "c.mp4", "video"))[-1] > 3


def test_broadcast_connects_again_and_never_shows_the_key(tmp_path):
    url, said = f"rtmp://127.0.0.1:19377/live2/{KEY}", []
    s = Sink(url, (1280, 720), 3_000_000, time.perf_counter(), True, on_state=lambda state, detail="": said.append((state, detail)), hide=KEY)
    s.start()
    work = threading.Thread(target=feed, args=(s, 22))
    work.start()
    listen = lambda n: subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-listen", "1", "-i", url, "-c", "copy", str(tmp_path / f"{n}.mkv")], stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait = lambda n: next((True for _ in range(120) if [x for x, _ in said].count("on") >= n or time.sleep(0.1)), False)
    time.sleep(1.5)                                                              # nobody answers yet
    first = listen(1)
    ok1 = wait(1)
    time.sleep(2)
    first.kill()                                                                 # the server goes away in the middle
    first.wait()
    second = listen(2)
    ok2 = wait(2)
    work.join()
    s.finish()
    try:
        second.wait(8)
    finally:
        second.kill()
    assert ok1 and ok2 and s.breaks >= 1, said
    assert KEY not in json.dumps(said)
    assert len(packets(tmp_path / "2.mkv", "video")) > 30


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """8 s: a white field and a beep at the start of every second one."""
    f = tmp_path_factory.mktemp("clip") / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=30", "-f", "lavfi", "-i", "aevalsrc='0.5*sin(6283*t)*lt(mod(t,2),0.2)':s=48000:d=30",
                    "-vf", "drawbox=x=100:y=100:w=500:h=300:color=black:t=fill,drawbox=x=100:y=100:w=500:h=300:color=white:t=fill:enable='lt(mod(t,2),0.2)'",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(f)], check=True, stdin=subprocess.DEVNULL)
    return f


def beeps_and_flashes(file):
    sound, start = [], 0.0
    with av.open(str(file)) as c:
        r = av.AudioResampler("flt", "mono", 48000)
        for n, f in enumerate(c.decode(audio=0)):
            start = float(f.pts * f.time_base) if n == 0 else start
            sound += [q.to_ndarray().ravel() for q in r.resample(f)]
    x = np.convolve(np.abs(np.concatenate(sound)), np.ones(96) / 96, "same") > 0.05
    at = np.flatnonzero(x[1:] & ~x[:-1]) / 48000 + start
    beeps = [t for i, t in enumerate(at) if i == 0 or t - at[i - 1] > 1]
    with av.open(str(file)) as c:
        light = [(float(f.pts * f.time_base), f.to_ndarray(format="gray")[150:350, 150:550].mean()) for f in c.decode(video=0)]
    return beeps, [b[0] for a, b in zip(light, light[1:]) if b[1] > 128 > a[1]], light[-1][0]


# One clip stands in for camera and microphone, and each of the two begins it when it is ready: up to 0.9 s apart on a busy computer. Real devices
# have no beginning, their pictures and sounds carry the time of their arrival. So the helper is started with both waiting for each other.
TOGETHER = """import os, runpy, sys, threading, time, av
clip, opened, both = sys.argv.pop(1), av.open, threading.Barrier(2, timeout=30)
def wait_for_the_other(file, *a, **k):
    box = opened(file, *a, **k)
    if file == clip:
        both.wait()
    return box
av.open = wait_for_the_other
if os.environ.get("TEST_SLOW_START"):                      # proof that the start of the engine does not matter
    from printivo_studio.live import session
    get = session.Engines.get
    session.Engines.get = lambda *a: (time.sleep(float(os.environ["TEST_SLOW_START"])), get(*a))[1]
runpy.run_module("printivo_studio", run_name="__main__", alter_sys=True)
"""


@pytest.mark.parametrize("slow", ["", "0.9"])
def test_the_whole_helper(tmp_path, clip, slow):
    """Camera on, record both files, change the look, mute, lose the window without a word: both files are complete, sound and picture fit."""
    studio = sorted((ROOT / "assets" / "backgrounds").glob("*.jpg"))[0]
    env = os.environ if APP else {**os.environ, "PYTHONPATH": str(ROOT / "src"), "TEST_SLOW_START": slow}
    (tmp_path / "together.py").write_text(TOGETHER, "utf-8")
    program = [f"{APP}/ZamineoWorker.exe"] if APP else [sys.executable, "-X", "utf8", str(tmp_path / "together.py"), str(clip)]
    p = subprocess.Popen([*program, "--live", str(tmp_path / "logs"), str(Path(APP or ROOT) / "models")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                         encoding="utf-8", env=env)
    got = []
    threading.Thread(target=lambda: [got.append(json.loads(x)) for x in p.stdout], daemon=True).start()
    send = lambda **k: (p.stdin.write(json.dumps(k) + "\n"), p.stdin.flush())
    until = lambda f, limit: next((True for _ in range(limit * 20) if any(f(d) for d in list(got)) or time.sleep(0.05)), False)
    state = lambda what, value: (lambda d: d.get("type") == "state" and d["what"] == what and d["state"] == value)
    try:
        send(cmd="warm", height=720, quality="light")                            # as the page does it
        assert until(lambda d: d.get("type") == "warm", 40), got[-3:]
        send(cmd="start", camera=f"file:{clip}", microphone=f"file:{clip}", height=720, quality="light", studio=str(studio), look={})
        assert until(state("camera", "on"), 25), got[-3:]
        send(cmd="record", path=str(tmp_path / "r.mp4"), camera_path=str(tmp_path / "r_camera.mp4"))
        assert until(state("record", "on"), 10)
        time.sleep(5)
        send(cmd="set", look={"fg_scale": 0.8, "shadow": 0.6, "light_wrap": 0.5, "color_match": 0.7, "bg_blur": 0.3})
        time.sleep(3)
        numbers = [d for d in got if d["type"] == "numbers"]
        p.stdin.close()                                                          # the window is gone
        assert p.wait(25) == 0
    finally:
        p.kill()
    assert numbers[-1]["record_s"] > 6 and numbers[-1]["fps"] > 3
    beeps, flashes, end = beeps_and_flashes(tmp_path / "r_camera.mp4")
    assert len(beeps) >= 3 and len(flashes) >= 3 and end > 6.5
    late = [min((b - f for b in beeps), key=abs) for f in flashes]
    print("sound minus picture, ms:", [round(x * 1000) for x in late])
    assert max(late) - min(late) < 0.04                                          # never drifts
    assert APP or max(abs(x) for x in late) < 0.08                               # the finished program cannot be started with both together
    assert sorted(packets(tmp_path / "r.mp4", "video"))[-1] > 6.5
    assert not [d for d in got if d["type"] == "problem"]
