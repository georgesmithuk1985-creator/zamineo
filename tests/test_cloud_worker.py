"""Own GPU server: the real server (uvicorn on localhost), the real client, real FFmpeg.

MOCKED: the matting engine (brightness = matte) and the graphics card. NOT tested: a rented NVIDIA machine, Docker,
HTTPS through a provider's proxy."""
import hashlib
import socket
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
import requests
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "tests")]
from cloud_worker.server import Config, Worker, create_app
from printivo_studio.core.store import Store
from printivo_studio.engines.base import MattingEngine, Matte
from printivo_studio.media.probe import probe
from printivo_studio.media.video_io import read_frames, read_gray
from printivo_studio.providers import credentials as cred
from printivo_studio.providers import own_server
from printivo_studio.providers.base import CloudCancelled, ProviderError
from printivo_studio.providers.service import ProviderService
from printivo_studio.providers.web import Http
from test_providers import H, W, MemoryKeyring, clip  # noqa: F401  (clip is a fixture)

TOKEN = "test-token-of-this-automated-test"
HEAD = {"Authorization": f"Bearer {TOKEN}"}
ENGINES = [{"key": "fake", "license": "test", "temporal": True, "recommended": True, "available": True},
           {"key": "missing", "license": "test", "temporal": True, "recommended": False, "available": False}]


class FakeEngine(MattingEngine):
    delay = 0.0
    fail_at = -1
    closed = 0

    def __init__(self):
        self.n = 0

    def step(self, frame):
        time.sleep(self.delay)
        if self.n == self.fail_at:
            raise RuntimeError("graphics card out of memory")
        self.n += 1
        return Matte(frame[..., 0].astype(np.float32) / 255)

    def close(self):
        FakeEngine.closed += 1


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(FakeEngine, "delay", 0.0)
    monkeypatch.setattr(FakeEngine, "fail_at", -1)
    app = create_app(Config(TOKEN, tmp_path / "server"), lambda key: FakeEngine(), lambda: ENGINES)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    u = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=u.run, daemon=True)
    t.start()
    while not u.started:
        time.sleep(0.05)
    u.url, u.worker, u.folder = f"http://127.0.0.1:{port}", app.state.worker, tmp_path / "server"
    yield u
    u.should_exit = True
    t.join(20)


@pytest.fixture
def world(tmp_path, monkeypatch, clip, server):
    monkeypatch.setenv("PRINTIVO_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(cred, "SECURE_BACKENDS", cred.SECURE_BACKENDS | {(MemoryKeyring.__module__, "MemoryKeyring")})
    monkeypatch.setattr(own_server, "PIECE", 700)
    store = Store()

    class World:
        pass
    w = World()
    w.service = ProviderService(store, cred.Credentials(MemoryKeyring()), sleep=lambda s: time.sleep(0.05))
    w.service.providers["own_server"].http = Http(sleep=lambda s: None)
    w.service.save_key("own_server", TOKEN)
    w.service.set_url("own_server", server.url + "/")
    w.pid = store.create_project("Test", clip, processing_height=H)["id"]
    w.store, w.tmp, w.server = store, tmp_path, server
    yield w
    store.close()


def approve(w, first=10, frames=45):
    q = w.service.request_quote("own_server", w.service.video_request(w.pid, H, first, frames, segment_frames=20), "en")
    assert not q["over_limit"] and q["estimate_usd"] is None and "charges by the hour" in q["unit_text"]
    return w.service.approve(q["token"], True, True)


def run(w, token, **k):
    return w.service.run_matting(token, w.tmp / "work", w.tmp / "alpha", poll_seconds=0.05, **k)


def error(call):
    with pytest.raises(ProviderError) as e:
        call()
    return e.value


def test_complete_job(world, clip):
    seen = []
    r = run(world, approve(world), emit=seen.append)              # budget is 0: the app itself charges nothing here
    assert [s["frames"] for s in r["segments"]] == [20, 20, 5]
    want = [f[..., 0].mean() for f in read_frames(probe(clip), W, H, 10, 45)]
    got = [a.mean() for s in r["segments"] for a in read_gray(world.tmp / "alpha" / s["file"], W, H)]
    assert len(got) == 45 and np.abs(np.subtract(got, want)).max() < 1.0
    assert not list(world.server.folder.iterdir()) and not world.server.worker.jobs       # nothing is left on the server
    assert world.service.budget_view("en")["spent"] == 0 and r["notes"] == [{"key": "note_server_used_cpu", "params": {}}]


def test_token_is_needed_everywhere(server):
    assert requests.get(server.url + "/healthz").json() == {"ok": True}
    paths = (("get", "/v1/health"), ("post", "/v1/jobs"), ("put", "/v1/jobs/aaaaaaaa/clip?offset=0"), ("post", "/v1/jobs/aaaaaaaa/start"),
             ("get", "/v1/jobs/aaaaaaaa"), ("get", "/v1/jobs/aaaaaaaa/events"), ("get", "/v1/jobs/aaaaaaaa/segments/0"),
             ("post", "/v1/jobs/aaaaaaaa/cancel"), ("delete", "/v1/jobs/aaaaaaaa"))
    for method, path in paths:
        for head in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN}, {"Authorization": f"Basic {TOKEN}"}):
            assert requests.request(method, server.url + path, headers=head).status_code == 401
    for path in ("/docs", "/openapi.json", "/redoc"):
        assert requests.get(server.url + path, headers=HEAD).status_code == 404
    with pytest.raises(SystemExit):
        Worker(Config("short", server.folder))


def test_connection_test(world):
    assert world.service.test("own_server", "en")["ok"]
    world.service.save_key("own_server", "another-token-that-is-wrong")
    assert not world.service.test("own_server", "en")["ok"]
    assert error(lambda: world.service.set_url("own_server", "http://203.0.113.5:8765")).key == "err_https_needed"
    world.service.set_url("own_server", "http://127.0.0.1:9")
    assert "could not be reached" in world.service.test("own_server", "en")["text"]


def create(server, data=b"x" * 1000, **k):
    job = {"job_id": "job-00000001", "engine": "fake", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "width": W, "height": H,
           "fps": "30", "frames": 45, "segment_frames": 20, **k}
    return requests.post(server.url + "/v1/jobs", json=job, headers=HEAD)


def put(server, offset, data, digest=None):
    head = {**HEAD, "X-Chunk-SHA256": digest or hashlib.sha256(data).hexdigest()}
    return requests.put(f"{server.url}/v1/jobs/job-00000001/clip", params={"offset": offset}, data=data, headers=head)


def test_broken_upload_continues(server):
    data = bytes(range(250)) * 4
    assert create(server, data).json()["received"] == 0
    assert put(server, 0, data[:400]).json()["received"] == 400
    assert create(server, data).json()["received"] == 400         # the client asks again after a restart
    again = put(server, 0, data[:400])
    assert again.status_code == 409 and again.json()["received"] == 400
    assert put(server, 400, data[400:500], "0" * 64).status_code == 422
    assert put(server, 400, data[400:] + b"more").status_code == 413
    start = requests.post(server.url + "/v1/jobs/job-00000001/start", headers=HEAD)
    assert start.status_code == 409                               # not complete yet
    assert put(server, 400, data[400:]).json()["received"] == 1000
    assert (server.folder / "job-00000001" / "clip.mp4").read_bytes() == data
    assert create(server, b"other").status_code == 409


def test_bad_orders_are_refused(server):
    for change, code in (({"job_id": "../../etc"}, 422), ({"job_id": "a"}, 422), ({"engine": "missing"}, 422), ({"engine": "rm"}, 422),
                         ({"fps": "1;rm"}, 422), ({"width": 99999}, 422), ({"size": 10 ** 12}, 413), ({"sha256": "x"}, 422)):
        assert create(server, **change).status_code == code, change
    assert not list(server.folder.iterdir())


def test_engine_failure_is_reported(world, monkeypatch):
    monkeypatch.setattr(FakeEngine, "fail_at", 25)
    token = approve(world)
    assert error(lambda: run(world, token)).key == "err_cloud_failed"
    assert world.store.list_usage()[0]["state"] == "failed"
    folder = next(world.server.folder.iterdir())
    assert not (folder / "clip.mp4").exists()                     # the person's pictures are gone in any case


def test_cancel_while_running(world, monkeypatch):
    monkeypatch.setattr(FakeEngine, "delay", 0.05)
    closed = FakeEngine.closed
    running = lambda: any(j.status == "running" and j.done > 2 for j in world.server.worker.jobs.values())
    token = approve(world)
    with pytest.raises(CloudCancelled):
        run(world, token, cancelled=running)
    end = time.time() + 15
    while time.time() < end and (list(world.server.folder.iterdir()) or FakeEngine.closed == closed):
        world.server.worker.sweep()
        time.sleep(0.1)
    assert not list(world.server.folder.iterdir()) and FakeEngine.closed == closed + 1


def test_restart_and_time_limit(tmp_path, clip):
    data = clip.read_bytes()
    config = Config(TOKEN, tmp_path / "server")
    w = Worker(config, lambda key: FakeEngine(), lambda: ENGINES)
    folder = tmp_path / "server" / "job-00000001"
    from cloud_worker.server import Job
    job = Job("job-00000001", "fake", len(data), hashlib.sha256(data).hexdigest(), W, H, "30", 90, 50, time.time(), status="running", done=50)
    folder.mkdir()
    (folder / "clip.mp4").write_bytes(data)
    w.save(job)
    again = Worker(config, lambda key: FakeEngine(), lambda: ENGINES)      # the machine restarted in the middle
    assert again.jobs["job-00000001"].status == "queued"
    again.start()
    end = time.time() + 40
    while again.jobs["job-00000001"].status not in ("done", "failed") and time.time() < end:
        time.sleep(0.1)
    j = again.jobs["job-00000001"]
    assert (j.status, j.done, [s["frames"] for s in j.segments]) == ("done", 90, [50, 40]) and not (folder / "clip.mp4").exists()
    assert again.sweep() == 0 and folder.exists()
    assert again.sweep(time.time() + 25 * 3600) == 1 and not folder.exists()
    again.stop()


def test_progress_stream(world, monkeypatch):
    monkeypatch.setattr(FakeEngine, "delay", 0.03)
    seen = []
    run(world, approve(world, 0, 60), emit=seen.append)
    frames = [e["done"] for e in seen if e["type"] == "progress" and e["total"] == 60 and e["unit"] == "frames" and 0.5 <= e["overall"] < 0.85]
    assert frames == sorted(frames) and any(0 < n < 60 for n in frames)
