"""ui/cloud.py with the real Controller, without a window.

REAL: controller, queue, library, FFmpeg; in the last test also the worker process that builds the comparison video.
MOCKED: fal.ai and Google (FakeCloud from test_providers.py)."""
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from PySide6.QtGui import QGuiApplication

from printivo_studio.core.chunks import SEG, AlphaStore
from printivo_studio.core.store import Store
from printivo_studio.core.worker import fingerprint
from printivo_studio.media.probe import probe
from printivo_studio.providers import credentials as cred
from printivo_studio.providers.messages import MESSAGES
from printivo_studio.ui import cloud as cloud_module
from printivo_studio.ui.controller import Controller
from test_providers import FAL_KEY, GOOGLE_KEY, H, W, FakeCloud, MemoryKeyring, clip, make_service  # noqa: F401


def pump(app, until, seconds=60):
    end = time.time() + seconds
    while not until():
        assert time.time() < end, "timed out"
        app.processEvents()
        time.sleep(0.01)


class Window:
    """A controller with a fake cloud; `started` collects what would go to the local worker process."""

    def __init__(self, app, cloud, keyring, real_worker=False):
        self.app, self.cloud, self.toasts, self.started, self.stages = app, cloud, [], [], []
        self.c = Controller(store=Store())
        self.c.system_timer.stop()
        self.bridge = self.c.cloud
        self.bridge.service = make_service(self.c.store, cloud, keyring)
        self.bridge.service._sleep = lambda s: self.bridge._closing.wait(0.02)
        self.c.toast.connect(lambda kind, text: self.toasts.append((kind, text)))
        self.c.jobChanged.connect(lambda: self.stages.append(self.c._v["job"].get("stage_text")))
        self.c.setLanguage("en")
        self.bridge.refresh()
        if not real_worker:
            self.c.runner.start = lambda job, data, folder: self.started.append(data)

    def quote(self, call):
        call()
        pump(self.app, lambda: not self.bridge._asking)
        return self.c._v["cloudQuote"]

    def texts(self):
        return [t for _, t in self.toasts]


@pytest.fixture
def env(tmp_path, monkeypatch, clip):
    monkeypatch.setenv("PRINTIVO_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))
    monkeypatch.setattr(cred, "SECURE_BACKENDS", cred.SECURE_BACKENDS | {(MemoryKeyring.__module__, "MemoryKeyring")})
    (tmp_path / "fake").mkdir()
    app, cloud, keyring, windows = QGuiApplication.instance() or QGuiApplication([]), FakeCloud(tmp_path / "fake"), MemoryKeyring(), []

    def window(**k):
        w = Window(app, cloud, keyring, **k)
        windows.append(w)
        return w
    window.app, window.cloud, window.tmp = app, cloud, tmp_path
    yield window
    for w in windows:
        if not w.bridge._closing.is_set():
            w.c.shutdown()
    cloud.server.shutdown()


def prepare(w, tmp, clip, engine="fal_veed"):
    import cv2
    picture = tmp / "studio.png"
    picture.write_bytes(cv2.imencode(".png", np.full((180, 320, 3), (20, 90, 200), np.uint8))[1].tobytes())
    bg = w.c.store.import_background(picture)
    p = w.c.store.create_project("Test", clip, info=Controller._facts(probe(clip)), processing_height=H, engine=engine, status="ready", background_id=bg["id"])
    w.c._refresh_library()
    w.c.openProject(p["id"])
    w.c.saveKey("fal_veed", FAL_KEY)
    w.c.setBudget(5.0)
    return p["id"]


def test_settings_through_the_controller(env):
    w = env()
    c = w.c
    cloud_engines = lambda: {e["key"]: e for e in c._v["engines"] if e["where"] == "cloud"}
    assert set(cloud_engines()) == {"fal_veed", "fal_bria", "own_server"}
    assert not cloud_engines()["fal_veed"]["available"] and cloud_engines()["fal_veed"]["reason"] == "Not connected yet"
    c.saveKey("fal_veed", FAL_KEY)
    assert cloud_engines()["fal_veed"]["available"] and c._v["providers"][0]["masked"] == "••••cdef"
    assert FAL_KEY not in json.dumps([c._v["providers"], c._v["engines"], w.toasts])
    c.testProvider("fal_veed")
    pump(env.app, lambda: c._v["providers"][0]["status"] == "ok")
    c.setProviderUrl("own_server", "http://example.com")
    assert w.toasts[-1] == ("error", MESSAGES["err_https_needed"]["en"])
    c.saveKey("own_server", "some-long-server-token-1234")
    assert cloud_engines()["own_server"]["reason"] == "Please enter the server address."
    c.setProviderUrl("own_server", "https://pod-8765.proxy.runpod.net/")
    assert cloud_engines()["own_server"]["available"] and c._v["providers"][2]["url"] == "https://pod-8765.proxy.runpod.net"
    c.setBudget(20.0)
    assert c._v["budget"]["remaining"] == 20 and c._v["budget"]["limit_text"] == "$20.00" and c._v["budget"]["spent_text"] == "$0.00"
    c.setBudget(-1.0)
    assert c._v["budget"]["limit"] == 20 and w.toasts[-1][0] == "error"
    c.removeKey("fal_veed")
    assert not cloud_engines()["fal_veed"]["available"]
    c.setLanguage("fa")
    assert c._v["providers"][0]["status_text"] == MESSAGES["status_no_key"]["fa"] and w.bridge.engine_name("own_server") == "سرور گرافیکی خودم"


def test_preview_from_question_to_local_job(env, clip):
    w = env()
    pid, c = prepare(w, env.tmp, clip), w.c
    c.setSetting("preview_seconds", 3)
    q = w.quote(lambda: c.startPreview(10))
    assert q["token"] and q["estimate_text"] == "$0.0675" and not q["over_limit"]        # 80 frames = 3 x 30
    c.declineCloud()
    assert c._v["cloudQuote"] == {} and not c.store.list_usage() and not c._v["queue"]
    q = w.quote(lambda: c.startPreview(10))
    c.approveCloud(q["token"], True, False)
    assert w.toasts[-1] == ("error", MESSAGES["err_consent_missing"]["en"]) and not env.cloud.jobs
    q = w.quote(lambda: c.startPreview(10))
    c.approveCloud(q["token"], True, True)
    assert w.bridge.busy and c._v["job"]["kind"] == "cloud" and c._v["job"]["can_pause"] is False
    c.startPreview(10)
    assert w.toasts[-1][1].startswith("This project has a running job")
    pump(env.app, lambda: w.started)
    d = w.started[0]
    assert (d["kind"], d["alpha_ready"], d["engine"], d["start"], d["count"], d["alpha_height"]) == ("preview", True, "fal_veed", 0, 90, H)
    s = AlphaStore(Path(d["project_dir"]) / "preview" / "alpha")
    assert s.complete and s.meta == dict(source=fingerprint(clip), engine="fal_veed", width=W, height=H, first=0, count=90, options={}, seg=SEG)
    assert abs(next(s.read(40)).mean() - 80 * 255 / 219) < 2
    assert not w.bridge.busy and c.store.get_project(pid)["engine"] == "fal_veed"
    for text in ("Preparing the clip", "Sending to the cloud service", "Processing in the cloud", "Receiving the result", "Checking and storing the result"):
        assert text in w.stages, text
    assert c._v["budget"]["ledger"][0]["status_text"] == "Finished" and len(env.cloud.jobs) == 1


def test_close_and_continue_without_paying_twice(env, clip):
    env.cloud.polls = 10 ** 9
    w = env()
    prepare(w, env.tmp, clip)
    q = w.quote(w.c.startProcessing)
    w.c.approveCloud(q["token"], True, True)
    pump(env.app, lambda: env.cloud.jobs and w.c._v["job"].get("detail", "").startswith("Waiting in the service"))
    started = time.time()
    w.c.shutdown()
    assert time.time() - started < 8
    env.cloud.polls = 0
    second = env()                                                # the app starts again
    assert second.c._v["queue"][0]["kind_text"] == "Cloud processing"
    second.c._next_job()
    pump(env.app, lambda: second.started)
    assert second.started[0]["kind"] == "full" and second.started[0]["alpha_ready"] is True and len(env.cloud.jobs) == 1
    assert not any(j["cancelled"] for j in env.cloud.jobs.values())


def test_crash_after_the_download(env, clip):
    """The app died after the matte was complete, before it was moved into the project."""
    w = env()
    pid = prepare(w, env.tmp, clip)
    q = w.quote(w.c.startProcessing)
    real, cloud_module.install_matte = cloud_module.install_matte, lambda *a: (_ for _ in ()).throw(RuntimeError("power cut"))
    try:
        w.c.approveCloud(q["token"], True, True)
        pump(env.app, lambda: not w.bridge.busy)
    finally:
        cloud_module.install_matte = real
    assert "Unexpected problem in the cloud part (RuntimeError)" in w.texts()[-1]
    job = next(j for j in w.c.store.list_jobs(("failed",)))
    w.c.store.update_job(job["id"], status="queued")
    w.c._next_job()
    pump(env.app, lambda: w.started)
    assert AlphaStore(w.c.store.project_folder(pid) / "full" / "alpha").complete and len(env.cloud.jobs) == 1


def test_cancel_and_failure(env, clip):
    env.cloud.polls = 10 ** 9
    w = env()
    prepare(w, env.tmp, clip)
    q = w.quote(w.c.startProcessing)
    w.c.approveCloud(q["token"], True, True)
    pump(env.app, lambda: env.cloud.jobs)
    w.c.cancelJob()
    assert w.c._v["job"]["stage_text"] == "Cancelling"
    pump(env.app, lambda: not w.bridge.busy)
    assert w.texts()[-1].startswith("The job was cancelled") and not w.started and w.c._v["job"] == {"active": False, "error_text": ""}
    env.cloud.submit_error = 402
    q = w.quote(w.c.startProcessing)
    w.c.approveCloud(q["token"], True, True)
    pump(env.app, lambda: not w.bridge.busy)
    assert w.c._v["job"]["error_text"] == MESSAGES["err_no_credit"]["en"] and w.c._v["budget"]["spent"] == 0


def test_no_question_without_studio_and_removed_job_frees_money(env, clip):
    w = env()
    pid = prepare(w, env.tmp, clip)
    w.c.store.update_project(pid, background_id=None)
    w.c.startProcessing()
    assert w.texts()[-1] == "Choose a studio first." and not w.bridge._asking
    w.c.selectBackground(w.c._v["backgrounds"][0]["id"])
    w.c.runner.proc = object()                                    # a local job is running
    q = w.quote(w.c.startProcessing)
    w.c.approveCloud(q["token"], True, True)
    assert w.c.store.list_usage()[0]["state"] == "approved" and w.c._v["budget"]["remaining"] < 5
    w.c.removeFromQueue(w.c._v["queue"][0]["id"])
    w.bridge.refresh()
    assert w.c.store.list_usage()[0]["state"] == "failed" and w.c._v["budget"]["remaining"] == 5
    w.c.runner.proc = None


def test_generated_background(env, clip):
    w = env()
    w.c.saveKey("google_ai_studio", GOOGLE_KEY)
    w.c.setBudget(1.0)
    q = w.quote(lambda: w.c.generateBackgroundQuote("wooden workshop"))
    assert q["provider"] == "Google AI Studio"
    w.c.approveCloud(q["token"], True, True)
    pump(env.app, lambda: any(b["name"] == "wooden workshop" and b["category"] == "my" for b in w.c._v["backgrounds"]))
    assert w.c._v["budget"]["spent"] > 0.11 and not list((w.c.store.root / "cache").glob("generated_*"))


def test_whole_way_with_the_real_worker(env, clip):
    w = env(real_worker=True)
    pid = prepare(w, env.tmp, clip)
    q = w.quote(w.c.startProcessing)
    w.c.approveCloud(q["token"], True, True)
    pump(env.app, lambda: w.c.store.get_project(pid)["pack"] or w.c._v["job"].get("error_text"), 300)
    p = w.c.store.get_project(pid)
    assert p["pack"]["kind"] == "full" and p["full_alpha"] and p["status"] == "processed", w.toasts
    assert probe(p["pack"]["path"]).frame_count == 90 and p["qc"]["checked"] == 90


def test_a_matte_in_longer_pieces_is_replaced_completely(tmp_path, clip):
    """A matte that version 1.2 fetched has pieces of 240 pictures. Ordered again it comes in other pieces: both must never mix."""
    from printivo_studio.core.chunks import GrayWriter, save_state
    from printivo_studio.ui.cloud import install_matte
    target = tmp_path / "alpha"
    say = dict(width=W, height=H, first_frame=0, frames=9)

    def deliver(length, value):
        staged = tmp_path / "staged"
        staged.mkdir()
        segments = []
        for i, n in enumerate(range(0, 9, length)):
            f = staged / f"p{i}.mkv"
            w = GrayWriter(f, W, H, 30)
            for _ in range(min(length, 9 - n)):
                w.write(np.full((H, W), value + n, np.uint8))
            w.close()
            segments.append(dict(file=f.name, frames=min(length, 9 - n)))
        install_matte(target, staged, dict(say, segments=segments), "fal_veed", str(clip))
    deliver(9, 10)
    save_state(target / "patch_old.npz", a={})
    deliver(4, 100)
    store = AlphaStore(target)
    assert store.complete and [round(float(a.mean())) for a in store.read(0)] == [100] * 4 + [104] * 4 + [108]
    assert [round(float(a.mean())) for a in store.read(5)] == [104] * 3 + [108]
