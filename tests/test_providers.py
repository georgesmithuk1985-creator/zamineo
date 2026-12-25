"""Keys, money rules and cloud providers.

REAL here: FFmpeg, SQLite, HTTP over localhost, one round trip through Windows Credential Manager (own test name).
MOCKED here: fal.ai (VEED, Bria) and Google. FakeCloud below follows their documented answers. No test talks to the
internet, uses a real key, uploads a real video or costs money."""
import base64
import json
import logging
import re
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from printivo_studio.core.store import Store
from printivo_studio.media.probe import probe
from printivo_studio.media.video_io import read_frames, read_gray
from printivo_studio.providers import credentials as cred, fal, service as service_module
from printivo_studio.providers.base import CloudCancelled, CloudPaused, ProviderError, VideoRequest, source_fingerprint
from printivo_studio.providers.budget import ApprovalToken, BudgetManager
from printivo_studio.providers.gemini import GeminiImages
from printivo_studio.providers.messages import MESSAGES, explain
from printivo_studio.providers.own_server import OwnServer
from printivo_studio.providers.service import ProviderService
from printivo_studio.providers.web import Http, check_url

FAL_KEY = "11111111-2222-3333-4444-555555555555:0123456789abcdef0123456789abcdef"
GOOGLE_KEY = "AIza" + "Fake" * 8 + "123"  # made up, never a real key
W, H, SEG = 320, 180, 20


class MemoryKeyring:
    def __init__(self):
        self.data = {}

    def set_password(self, service, user, value):
        self.data[service, user] = value

    def get_password(self, service, user):
        return self.data.get((service, user))

    def delete_password(self, service, user):
        del self.data[service, user]


class FakeCloud:
    """Answers like the documented fal.ai and Gemini interfaces and does real matting-like work with FFmpeg."""

    def __init__(self, work: Path):
        self.work, self.log, self.files, self.jobs, self.deleted = work, [], {}, {}, []
        self.veed_price, self.estimate, self.polls, self.frames_off, self.alpha = 0.015, None, 2, 0, True
        self.drop_submit = self.submit_error = self.image_error = 0
        self.picture = True
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def answer(self, code, data=b"", **headers):
                body = data if isinstance(data, bytes) else json.dumps(data).encode()
                self.send_response(code)
                for k, v in {"Content-Length": str(len(body)), **headers}.items():
                    self.send_header(k.replace("_", "-"), v)
                self.end_headers()
                self.wfile.write(body)

            def handle_any(self):
                url = urlsplit(self.path)
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                fake.log.append((self.command, url.path, dict(self.headers), body))
                fake.route(self, url.path, {k: v[0] for k, v in parse_qs(url.query).items()}, body)
            do_GET = do_POST = do_PUT = handle_any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def count(self, method, part):
        return sum(m == method and part in p for m, p, *_ in self.log)

    def route(self, h, path, q, body):
        data = json.loads(body) if body[:1] in (b"{", b"[") else {}
        if path.startswith("/google"):
            return self.google(h, path, data)
        if path.startswith("/cdn/"):
            return self.cdn(h, path, q, body, data)
        if h.headers.get("Authorization") != f"Key {FAL_KEY}":
            return h.answer(401, {"detail": f"No access with {h.headers.get('Authorization')}"})
        if path == "/v1/models/pricing":
            unit = {fal.FalVeed.model: (self.veed_price, "30 frames"), fal.FalBria.model: (0.14, "seconds")}[q["endpoint_id"]]
            return h.answer(200, {"prices": [{"endpoint_id": q["endpoint_id"], "unit_price": unit[0], "unit": unit[1], "currency": "USD"}]})
        if path == "/v1/models/pricing/estimate":
            if self.estimate is None:
                return h.answer(200, {"status": "not_supported", "items": []})
            return h.answer(200, {"status": "complete", "items": [{"cost_total": str(self.estimate)}]})
        if path == "/v1/models/billing-events":
            return h.answer(403, {"error": {"type": "authorization_error", "message": "needs BILLING"}})
        if path == "/v1/models/requests/by-endpoint":
            return h.answer(200, {"items": [{"request_id": k, "json_input": j["input"]} for k, j in self.jobs.items()], "next_cursor": None})
        if path == "/rest/storage/upload/initiate":
            life = json.loads(h.headers["X-Fal-Object-Lifecycle"])
            assert life["initial_acl"]["default"] == "forbid" and life["expiration_duration_seconds"] == 24 * 3600
            name = f"in{len(self.files)}.mp4"
            return h.answer(200, {"upload_url": f"{self.url}/cdn/put/{name}", "file_url": f"{self.url}/cdn/{name}"})
        if path == "/rest/storage/auth/token":
            return h.answer(200, {"token": "cdn-token", "token_type": "Bearer", "base_url": f"{self.url}/cdn"})
        if path == "/v1/storage/files/sign":
            return h.answer(200, {"signed_url": q["url"] + "?signature=abc123"})
        if path == "/rest/storage/files/delete":
            self.deleted.append(data["file_url"])
            return h.answer(200, {})
        if path.startswith("/queue/"):
            return self.queue(h, path, data)
        h.answer(404, {"detail": "unknown"})

    def cdn(self, h, path, q, body, data):
        if path.startswith("/cdn/put/"):
            assert "Authorization" not in h.headers                       # the real key must not go to the file store
            self.files[path[9:]] = body
            return h.answer(200)
        if path == "/cdn/files/upload/multipart":
            assert h.headers["Authorization"] == "Bearer cdn-token"
            self.parts = {}
            return h.answer(200, {"access_url": f"{self.url}/cdn/big.mp4", "uploadId": "u1"})
        part = re.fullmatch(r"/cdn/big\.mp4/multipart/u1/(\d+|complete)", path)
        if part and part[1] == "complete":
            assert [p["partNumber"] for p in data["parts"]] == sorted(self.parts)
            self.files["big.mp4"] = b"".join(self.parts[k] for k in sorted(self.parts))
            return h.answer(200)
        if part:
            self.parts[int(part[1])] = body
            return h.answer(200, etag=f'"e{part[1]}"')
        if h.headers.get("Authorization") != "Bearer cdn-token":
            return h.answer(403, {"detail": "forbidden"})
        content = self.files[path[5:]]
        start = int((h.headers.get("Range") or "bytes=0-")[6:-1])
        h.answer(206 if start else 200, content[start:])

    def queue(self, h, path, data):
        if h.command == "POST":
            if self.submit_error:
                return h.answer(self.submit_error, {"detail": "no"})
            assert data["video_url"].endswith("?signature=abc123") and h.headers["x-app-fal-disable-fallback"] == "true"
            rid = f"req-{len(self.jobs) + 1}"
            self.jobs[rid] = {"input": data, "polls": 0, "cancelled": False}
            if self.drop_submit:                                             # accepted, but the answer gets lost
                self.drop_submit = 0
                h.close_connection = True
                return h.connection.shutdown(socket.SHUT_RDWR)
            app = "/".join(path.split("/")[2:4])
            base = f"{self.url}/queue/{app}/requests/{rid}"
            return h.answer(200, {"request_id": rid, "status_url": base + "/status", "response_url": base, "cancel_url": base + "/cancel"})
        rid = path.split("/requests/")[1].split("/")[0]
        job = self.jobs[rid]
        if path.endswith("/cancel"):
            if job["polls"] >= self.polls:
                return h.answer(400, {"status": "ALREADY_COMPLETED"})
            job["cancelled"] = True
            return h.answer(200, {"status": "OK"})
        if path.endswith("/status"):
            job["polls"] += 1
            if job["polls"] < self.polls:
                return h.answer(200, {"status": "IN_QUEUE", "queue_position": 1})
            return h.answer(200, {"status": "COMPLETED"})
        name = f"out-{rid}.webm"
        if name not in self.files:
            self.files[name] = self.matte(job["input"]["video_url"].split("/cdn/")[1].split("?")[0])
        h.answer(200, {"video": [{"url": f"{self.url}/cdn/{name}", "content_type": "video/webm"}]}, X_Fal_Billable_Units="2")

    def matte(self, name):
        """The brightness of the picture becomes the matte, so a test can see which frame came back."""
        source, out = self.work / "in.mp4", self.work / "out.webm"
        source.write_bytes(self.files[name])
        self.received = probe(source)
        n = self.received.frame_count + self.frames_off
        chain = "[0:v]split[a][b];[b]scale=in_range=tv:out_range=pc,format=gray[m];[a][m]alphamerge,format=yuva420p" if self.alpha else "[0:v]format=yuv420p"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-filter_complex", chain, "-frames:v", str(n), "-c:v", "libvpx-vp9",
                        "-crf", "12", "-b:v", "0", "-deadline", "realtime", "-cpu-used", "8", str(out)], check=True)
        return out.read_bytes()

    def google(self, h, path, data):
        if h.headers.get("x-goog-api-key") != GOOGLE_KEY:
            error = {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}
            return h.answer(400, [error] if path.endswith("interactions") else error)
        if h.command == "GET":
            return h.answer(200, {"name": "models/gemini-nano-banana-3"})
        self.asked = data
        if self.image_error:
            return h.answer(self.image_error, {"error": {"message": "overloaded"}})
        import cv2
        jpg = cv2.imencode(".jpg", np.full((612, 1088, 3), 60, np.uint8))[1].tobytes()
        block = {"type": "image", "mime_type": "image/jpeg", "data": base64.b64encode(jpg).decode()} if self.picture else {"type": "text", "text": "no"}
        h.answer(200, {"status": "completed", "steps": [{"type": "thought", "content": []}, {"type": "model_output", "content": [block]}],
                       "usage": {"total_input_tokens": 100, "total_output_tokens": 3780, "total_thought_tokens": 200,
                                 "output_tokens_by_modality": [{"modality": "image", "tokens": 3780}]}})


@pytest.fixture(scope="session")
def clip(tmp_path_factory):
    """90 frames at 30 fps; the brightness of every frame tells its number."""
    file = tmp_path_factory.mktemp("clip") / "IMG_0001.MOV"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=black:s={W}x{H}:r=30:d=3,format=gray,geq=lum='16+2*N'", "-f", "lavfi", "-i", "sine=440:d=3",
                    "-c:v", "libx264", "-crf", "8", "-pix_fmt", "yuv420p", "-c:a", "aac", "-metadata", "location=+51.5-000.1/", str(file)], check=True)
    return file


@pytest.fixture
def world(tmp_path, monkeypatch, clip):
    monkeypatch.setenv("PRINTIVO_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(cred, "SECURE_BACKENDS", cred.SECURE_BACKENDS | {(MemoryKeyring.__module__, "MemoryKeyring")})
    (tmp_path / "fake").mkdir()
    cloud = FakeCloud(tmp_path / "fake")
    store = Store()
    service = make_service(store, cloud)
    service.save_key("fal_veed", FAL_KEY)
    service.save_key("google_ai_studio", GOOGLE_KEY)
    service.set_budget(5)
    project = store.create_project("Test", clip, processing_height=H)

    class World:
        pass
    w = World()
    w.cloud, w.store, w.service, w.pid, w.tmp = cloud, store, service, project["id"], tmp_path
    yield w
    cloud.server.shutdown()
    store.close()


def make_service(store, cloud, keyring=None):
    creds = cred.Credentials(keyring or MemoryKeyring())
    at = fal.Endpoints(cloud.url + "/queue", cloud.url + "/rest", cloud.url + "/v1", ("127.0.0.1",))
    quiet = lambda hosts=(): Http(hosts, sleep=lambda s: None)
    service = ProviderService(store, creds, sleep=lambda s: None)
    key = lambda slot: (lambda: service.key(slot))
    service.providers = {p.info.key: p for p in (
        fal.FalVeed(key("fal"), at, quiet(at.hosts)), fal.FalBria(key("fal"), at, quiet(at.hosts)),
        OwnServer(key("own_server"), service.server_url, quiet()),
        GeminiImages(key("google_ai_studio"), cloud.url + "/google", quiet(("127.0.0.1",))))}
    return service


def ask(w, engine="fal_veed", first=10, frames=45, **k):
    return w.service.request_quote(engine, w.service.video_request(w.pid, H, first, frames, segment_frames=SEG, **k), "en")


def run(w, token, **k):
    return w.service.run_matting(token, w.tmp / "work", w.tmp / "alpha", poll_seconds=0, **k)


def error(call):
    with pytest.raises((ProviderError, cred.CredentialError)) as e:
        call()
    return e.value


def ledger(w):
    return w.store.list_usage()[0]


# --- keys --------------------------------------------------------------------------------------------------------------
def test_insecure_keyring_is_refused():
    class PlaintextKeyring(MemoryKeyring):
        pass
    assert error(lambda: cred.Credentials(PlaintextKeyring())).key == "err_no_secure_storage"


def test_keys_are_masked_and_never_logged(world, caplog):
    rows = {r["key"]: r for r in world.service.providers_view("en")}
    assert rows["fal_veed"]["masked"] == "••••cdef" and rows["fal_bria"]["has_key"] and not rows["own_server"]["has_key"]
    assert rows["google_ai_studio"]["can_generate"] and not rows["fal_veed"]["can_generate"]
    assert FAL_KEY not in json.dumps(rows) and GOOGLE_KEY not in json.dumps(rows)
    cred.install_redaction()
    with caplog.at_level(logging.INFO):
        logging.info("Authorization: Key %s and %s", FAL_KEY, {"x-goog-api-key": GOOGLE_KEY})
        logging.info("bearer abcdefghijklmnopqrstuvwx https://x.y/?token=secretsecret&a=1")
        try:
            raise ValueError(f"bad {FAL_KEY}")
        except ValueError:
            logging.exception("failed")
    for secret in (FAL_KEY, GOOGLE_KEY, "abcdefghijklmnopqrstuvwx", "secretsecret"):
        assert secret not in caplog.text
    assert "[hidden]" in caplog.text and "&a=1" in caplog.text
    library = world.store.path.read_bytes()
    assert FAL_KEY.encode() not in library and GOOGLE_KEY.encode() not in library


def test_wrong_key_gives_a_clear_text_without_the_key(world):
    wrong = "99999999-2222-3333-4444-555555555555:ffffffffffffffffffffffffffffffff"
    world.service.save_key("fal_bria", wrong)                     # the fake answer repeats the key on purpose
    assert world.service.test("fal_veed", "en") == {"ok": False, "text": MESSAGES["err_key_invalid"]["en"]}
    row = world.service.providers_view("en")[0]
    assert row["status"] == "error" and row["status_text"] == MESSAGES["err_key_invalid"]["en"]
    exc = error(lambda: ask(world))
    assert exc.key == "err_key_invalid" and wrong not in str(exc) + exc.detail
    for bad in ("", "کلید من", "a" * 3000):
        assert error(lambda: world.service.save_key("fal_veed", bad)).key == "err_key_format"
    world.service.save_key("google_ai_studio", "AIzaWrongWrongWrongWrongWrong")
    assert world.service.test("google_ai_studio", "en")["text"] == MESSAGES["err_key_invalid"]["en"]
    world.service.remove_key("fal_veed")
    assert not world.service.providers_view("en")[1]["has_key"]
    assert error(lambda: ask(world)).key == "err_no_key"


def test_connection_test_is_free(world):
    assert world.service.test("fal_veed", "en")["ok"] and world.service.test("google_ai_studio", "en")["ok"]
    assert {m for m, *_ in world.cloud.log} == {"GET"}


def test_keys_saved_under_the_old_name_still_work(monkeypatch):
    ring = MemoryKeyring()
    monkeypatch.setattr(cred, "is_secure", lambda b: True)
    ring.set_password("PrintivoAIStudio", "fal", FAL_KEY)
    keys = cred.Credentials(ring, "Zamineo", "PrintivoAIStudio")
    assert keys.get("fal") == FAL_KEY and keys.has("fal") and not keys.has("google")
    keys.save("fal", FAL_KEY[::-1])
    assert keys.get("fal") == FAL_KEY[::-1]
    keys.remove("fal")                                                       # both, or the old key would come back
    assert not ring.data and not keys.has("fal")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Credential Manager")
def test_real_windows_credential_manager():
    real = cred.Credentials(service="PrintivoAIStudio-automated-test")
    try:
        real.save("fal", "  test-value-1234567890 \n")
        assert real.get("fal") == "test-value-1234567890" and real.masked("fal") == "••••7890"
    finally:
        real.remove("fal")
    assert not real.has("fal")


# --- web addresses -----------------------------------------------------------------------------------------------------
def test_only_https_and_known_hosts():
    assert check_url("http://localhost:8765") and check_url("https://pod-8765.proxy.runpod.net")
    hosts = fal.Endpoints().hosts
    assert check_url("https://v3b.fal.media/files/x", hosts)
    for url, key in (("http://example.com", "err_https_needed"), ("ftp://example.com", "err_bad_url"), ("https://a:b@example.com", "err_bad_url"),
                     ("http://127.0.0.1.example.com", "err_https_needed")):
        assert error(lambda: check_url(url)).key == key
    for url in ("https://evilfal.media/x", "https://queue.fal.run.evil.com/x", "https://example.com"):
        assert error(lambda: check_url(url, hosts)).key == "err_unexpected_host"


# --- money rules -------------------------------------------------------------------------------------------------------
def test_nothing_paid_without_limit_and_both_consents(world):
    world.service.set_budget(0)
    q = ask(world)
    assert q["over_limit"] and q["warnings"] == [MESSAGES["err_no_budget"]["en"]]
    assert error(lambda: world.service.approve(q["token"], True, True)).key == "err_no_budget"
    world.service.set_budget(5)
    for upload, cost in ((True, False), (False, True), (1, "yes")):
        assert error(lambda: world.service.approve(q["token"], upload, cost)).key == "err_consent_missing"
    for token in ("", "1", "1.x", f"{q['token']}x"):
        assert error(lambda: world.service.approve(token, True, True)).key == "err_not_approved"
    with pytest.raises(TypeError):
        ApprovalToken(world.service.budget, 1, "fal_veed", "x")
    provider = world.service.providers["fal_veed"]
    video = world.service.video_request(world.pid, H, 0, 30)
    for fake in (None, "token", q["token"], True):
        assert error(lambda: provider.upload(world.tmp / "x", video, fake, None, None)).key == "err_not_approved"
        assert error(lambda: provider.submit({"signed_url": "x"}, video, fake)).key == "err_not_approved"
        assert error(lambda: world.service.providers["google_ai_studio"].generate("room", fake)).key == "err_not_approved"
    assert world.cloud.count("POST", "") == 0                     # nothing was uploaded or submitted
    for bad in (-1, float("nan"), 1e9):
        assert error(lambda: world.service.set_budget(bad)).key == "err_budget_value"


def test_limit_counts_reserved_and_spent_money(world):
    world.service.set_budget(0.05)
    a, b = ask(world, first=0, frames=45), ask(world, first=45, frames=45)
    assert a["estimate_usd"] == 0.045 and a["estimate_text"] == "$0.045" and not b["over_limit"]
    run_token = world.service.approve(a["token"], True, True)
    exc = error(lambda: world.service.approve(b["token"], True, True))
    assert exc.key == "err_over_budget" and explain(exc, "en") == "This job costs $0.045 and would go over the monthly limit of $0.05."
    world.service.set_budget(0.01)                                # lowered after the approval: the upload must not start
    assert error(lambda: run(world, run_token)).key == "err_over_budget"
    assert world.cloud.count("POST", "storage") == 0


def test_one_submit_even_with_many_callers(world):
    token = world.service.budget.load(world.service.approve(ask(world)["token"], True, True))
    wins = []

    def go():
        try:
            token.begin_submit()
            wins.append(1)
        except ProviderError as exc:
            assert exc.key == "err_already_sent"
    threads = [threading.Thread(target=go) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(wins) == 1


def test_old_quote_and_old_approval_expire(world, monkeypatch):
    q, later = ask(world), time.time() + 31 * 60
    run_token = world.service.approve(ask(world, first=0)["token"], True, True)
    monkeypatch.setattr("printivo_studio.providers.budget.time.time", lambda: later)
    assert error(lambda: world.service.approve(q["token"], True, True)).key == "err_quote_expired"
    usage = int(run_token.split(".")[0])
    later += 24 * 3600
    assert error(lambda: world.service.resume_token(usage)).key == "err_quote_expired"
    assert world.store.get_usage(usage)["state"] == "failed" and world.service.budget.summary()["reserved"] == 0


# --- fal.ai, complete run against the fake ------------------------------------------------------------------------------
def test_complete_veed_job(world, clip):
    before, seen = clip.read_bytes(), []
    q = ask(world)
    assert (q["provider"], q["destination"], q["over_limit"]) == ("VEED (fal.ai)", "fal.ai, VEED", False)
    assert "1.5 seconds" in q["what_is_sent"] and "90 days" in q["retention_text"] and "$0.0225 per 30 frames" in q["unit_text"]
    r = run(world, world.service.approve(q["token"], True, True), emit=seen.append)
    sent = world.cloud.received
    assert (sent.width, sent.height, sent.frame_count, sent.audio_codec) == (W, H, 45, None)       # picture only, exact range
    assert b"+51.5" not in world.cloud.files["in0.mp4"] and b"IMG_0001" not in world.cloud.files["in0.mp4"]
    assert [s["frames"] for s in r["segments"]] == [20, 20, 5] and r["first_frame"] == 10 and r["frames"] == 45
    # Frame n of the matte must be frame 10 + n of the source, with the right value.
    want = [f[..., 0].mean() for f in read_frames(probe(clip), W, H, 10, 45)]
    got = [a.mean() for s in r["segments"] for a in read_gray(world.tmp / "alpha" / s["file"], W, H)]
    assert len(got) == 45 and np.abs(np.subtract(got, want)).max() < 1.0
    body = world.cloud.jobs["req-1"]["input"]
    assert body["refine_foreground_edges"] is True and body["output_codec"] == "vp9"
    assert sorted(world.cloud.deleted) == [f"{world.cloud.url}/cdn/in0.mp4", f"{world.cloud.url}/cdn/out-req-1.webm"]
    row = ledger(world)
    assert row["state"] == "finished" and row["actual_usd"] is None and row["cost_note"] == "estimate"
    view = world.service.budget_view("en")
    assert view["spent"] == 0.045 and view["spent_text"] == "about $0.045" and view["ledger"][0]["actual_text"] == ""
    assert world.service.stored_result(r["usage_id"]) == r and not (world.tmp / "work" / f"cloud_{r['usage_id']}").exists()
    stages = [e["key"] for e in seen if e["type"] == "stage"]
    assert stages == ["stage_cloud_prepare", "stage_upload", "stage_cloud", "stage_download", "stage_cloud_check"]
    bar = [e["overall"] for e in seen if e["type"] == "progress"]
    assert bar == sorted(bar) and bar[-1] == 1.0
    assert clip.read_bytes() == before
    assert ask(world)["warnings"] == [MESSAGES["note_already_done"]["en"]]


def test_large_upload_in_parts(world, monkeypatch):
    monkeypatch.setattr(fal, "PART", 700)
    run(world, world.service.approve(ask(world)["token"], True, True))
    assert world.cloud.count("PUT", "/multipart/") >= 2 and world.cloud.received.frame_count == 45


def test_lost_answer_is_found_again_and_not_paid_twice(world):
    q = ask(world)
    world.cloud.drop_submit = 1
    assert error(lambda: run(world, world.service.approve(q["token"], True, True))).key == "err_no_connection"
    usage = ledger(world)["id"]
    assert ledger(world)["state"] == "unknown" and world.service.budget.summary()["spent"] == 0.045
    again = ask(world)
    assert again["token"] == "" and again["resume_id"] == usage
    r = run(world, world.service.resume_token(usage))
    assert r["frames"] == 45 and len(world.cloud.jobs) == 1 and ledger(world)["state"] == "finished"


def test_request_that_never_arrived(world):
    q = ask(world)
    world.cloud.drop_submit = 1
    error(lambda: run(world, world.service.approve(q["token"], True, True)))
    world.cloud.jobs.clear()
    usage = ledger(world)["id"]
    assert error(lambda: run(world, world.service.resume_token(usage))).key == "err_unknown_request"
    row = world.store.get_usage(usage)
    world.store.update_usage(usage, request={**row["request"], "sent_at": time.time() - 3600})
    assert error(lambda: run(world, world.service.resume_token(usage))).key == "err_not_received"
    assert ledger(world)["state"] == "failed" and world.service.budget.summary()["spent"] == 0


def test_closing_the_app_and_continuing(world):
    calls = {"n": 0}

    def closing():
        if world.cloud.jobs:
            calls["n"] += 1
            if calls["n"] > 1:
                raise CloudPaused
        return False
    with pytest.raises(CloudPaused):
        run(world, world.service.approve(ask(world)["token"], True, True), cancelled=closing)
    assert ledger(world)["state"] == "submitted" and not any(j["cancelled"] for j in world.cloud.jobs.values())
    usage = ledger(world)["id"]
    restarted = make_service(world.store, world.cloud)
    restarted.save_key("fal_veed", FAL_KEY)
    assert [p["id"] for p in restarted.pending("en")] == [usage]
    world.service = restarted
    assert run(world, restarted.resume_token(usage))["frames"] == 45 and len(world.cloud.jobs) == 1


def test_cancel_before_and_after_submitting(world):
    world.cloud.polls = 5
    with pytest.raises(CloudCancelled):
        run(world, world.service.approve(ask(world)["token"], True, True), cancelled=lambda: world.cloud.count("PUT", "/cdn/put") > 0)
    assert not world.cloud.jobs and len(world.cloud.deleted) == 1
    with pytest.raises(CloudCancelled):
        run(world, world.service.approve(ask(world)["token"], True, True), cancelled=lambda: bool(world.cloud.jobs))
    assert world.cloud.jobs["req-1"]["cancelled"] and ledger(world)["state"] == "failed"
    assert world.service.budget.summary() == {"limit": 5.0, "spent": 0, "reserved": 0, "remaining": 5.0}


def test_cancel_too_late_keeps_the_paid_result(world):
    world.cloud.polls = 0
    token = world.service.approve(ask(world)["token"], True, True)
    assert error(lambda: run(world, token, cancelled=lambda: bool(world.cloud.jobs))).key == "err_cancel_too_late"
    assert ledger(world)["state"] == "submitted"
    assert run(world, world.service.resume_token(ledger(world)["id"]))["frames"] == 45


def test_price_change_stops_before_the_paid_request(world):
    world.cloud.estimate = 0.9
    token = world.service.approve(ask(world)["token"], True, True)
    exc = error(lambda: run(world, token))
    assert exc.key == "err_price_higher" and "$0.90" in explain(exc, "en")
    assert not world.cloud.jobs and world.cloud.deleted and ledger(world)["state"] == "failed"
    world.cloud.veed_price = 0.03                                 # the list price doubled
    q = ask(world)
    assert q["estimate_usd"] == 0.09 and MESSAGES["note_price_changed"]["en"][:20] in q["unit_text"]


@pytest.mark.parametrize("status,key,state", [(422, "err_service_refused", "failed"), (402, "err_no_credit", "failed"), (503, "err_service_down", "unknown")])
def test_refused_submit(world, status, key, state):
    world.cloud.submit_error = status
    assert error(lambda: run(world, world.service.approve(ask(world)["token"], True, True))).key == key
    assert ledger(world)["state"] == state and world.cloud.count("POST", "/queue/") == 1      # never repeated


@pytest.mark.parametrize("off,ok", [(-1, True), (-6, False)])
def test_wrong_length_is_not_hidden(world, off, ok):
    world.cloud.frames_off = off
    token = world.service.approve(ask(world)["token"], True, True)
    if ok:
        r = run(world, token)
        assert r["frames"] == 45 and {"key": "note_cloud_repeated", "params": {"count": 1}} in r["notes"]
    else:
        exc = error(lambda: run(world, token))
        assert exc.key == "err_cloud_frame_count" and exc.params == {"expected": 45, "got": 39}
        assert ledger(world)["state"] == "finished" and not list((world.tmp / "alpha").glob("*.mkv"))


def test_result_without_alpha_is_refused(world):
    world.cloud.alpha = False
    assert error(lambda: run(world, world.service.approve(ask(world)["token"], True, True))).key == "err_cloud_no_alpha"


def test_changed_source_is_not_sent(world, clip, tmp_path):
    copy = tmp_path / "copy.mov"
    copy.write_bytes(clip.read_bytes())
    world.store.update_project(world.pid, source_path=str(copy))
    token = world.service.approve(ask(world)["token"], True, True)
    copy.write_bytes(copy.read_bytes() + b"0")
    assert error(lambda: run(world, token)).key == "err_cloud_source_changed"
    assert world.cloud.count("POST", "storage") == 0


def test_bria_limits_and_job(world):
    video = VideoRequest(world.pid, "x", 0, 900, W, H, "30", "f", {"segment_frames": SEG})
    assert error(lambda: world.service.request_quote("fal_bria", video)).key == "err_too_long"
    q = ask(world, "fal_bria")
    assert q["estimate_usd"] == 0.28                              # 1.5 s, counted as 2 s
    assert run(world, world.service.approve(q["token"], True, True))["frames"] == 45
    assert world.cloud.jobs["req-1"]["input"]["background_color"] == "Transparent"


# --- Google ------------------------------------------------------------------------------------------------------------
def test_background_picture(world):
    q = world.service.background_quote("  warm wooden   workshop ", "en")
    assert q["what_is_sent"].startswith("Only your description") and 0.11 < q["estimate_usd"] < 0.15
    token = world.service.approve(q["token"], True, True)
    b = world.service.generate_background(token, language="en")
    assert (b["width"], b["height"], b["category"], b["name"]) == (1088, 612, "my", "warm wooden workshop") and "Gemini" in b["license"]
    assert world.cloud.asked["store"] is False and world.cloud.asked["input"][0]["text"].endswith("warm wooden workshop")
    row = ledger(world)
    assert row["state"] == "finished" and row["estimate_usd"] == round(100 * 1.5e-6 + 200 * 7.5e-6 + 3780 * 30e-6, 6) and row["cost_note"] == "usage"
    assert error(lambda: world.service.generate_background(token)).key == "err_not_approved"          # one approval, one picture
    assert world.service.background_quote("warm wooden workshop", "en")["token"]


def test_background_errors(world):
    world.cloud.image_error = 503
    token = world.service.approve(world.service.background_quote("room")["token"], True, True)
    assert error(lambda: world.service.generate_background(token)).key == "err_service_down"
    assert ledger(world)["state"] == "failed" and world.cloud.count("POST", "interactions") == 1
    world.cloud.image_error, world.cloud.picture = 0, False
    token = world.service.approve(world.service.background_quote("room")["token"], True, True)
    assert error(lambda: world.service.generate_background(token)).key == "err_no_picture"
    for bad, key in (("  ", "err_empty_prompt"), ("x" * 3000, "err_long_prompt")):
        assert error(lambda: world.service.background_quote(bad)).key == key


# --- texts -------------------------------------------------------------------------------------------------------------
def test_texts_are_complete():
    from printivo_studio.ui.messages import TEXTS
    marks = lambda s: set(re.findall(r"{(\w+)}", s))
    assert not set(MESSAGES) & set(TEXTS)                         # the controller merges both
    for key, entry in MESSAGES.items():
        assert set(entry) == {"fa", "en"} and marks(entry["fa"]) == marks(entry["en"]), key
        assert "—" not in entry["fa"] + entry["en"] and re.search("[آ-ی]", entry["fa"]), key


def test_only_commercial_services_are_offered():
    folder = Path(service_module.__file__).parents[1]
    code = "".join(f.read_text("utf-8").lower() for f in folder.rglob("*.py"))
    assert not re.search(r"matanyone|rmbg|\bgvm\b", code)
