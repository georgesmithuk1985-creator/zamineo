"""The user's own GPU machine: a rented pod (Runpod, Vast.ai and others) or another PC, running cloud_worker/server.py.

Nothing goes to a company's AI service, but the clip does leave this PC. The host bills the machine by the hour; this
app cannot see that amount and says so.
Runpod's HTTPS address and its 100-second limit per request: https://docs.runpod.io/pods/configuration/expose-ports
(this is why the clip travels in small pieces and progress is asked for in short calls).
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from .base import (Cancelled, CloudCancelled, CloudJob, CloudMattingProvider, CloudResult, JobStatus, Progress,
                   ProviderError, ProviderInfo, Quote, TestResult, VideoRequest)
from .clip import count_frames, publish_segments
from .web import Http, check_url, parse_json

PIECE = 8 * 1024 * 1024


class OwnServer(CloudMattingProvider):
    info = ProviderInfo(
        key="own_server", name="Own GPU server", purpose_key="purpose_own_server", price_key="price_own_server",
        price_params={}, retention_key="retention_own_server", retention_params={}, sent_key="sent_clip",
        website="https://docs.runpod.io/pods/configuration/expose-ports", destination="", needs_url=True, paid=False,
        license_key="license_own_server", sources=("https://docs.runpod.io/pods/configuration/expose-ports",),
        checked="2026-12-23")

    def __init__(self, get_key: Callable[[], str | None], get_url: Callable[[], str], http: Http | None = None):
        self._get_key, self._get_url, self.http = get_key, get_url, http or Http()

    @property
    def base(self) -> str:
        url = (self._get_url() or "").strip().rstrip("/")
        if not url:
            raise ProviderError("err_no_url")
        return check_url(url)

    @property
    def host(self) -> str:
        return urlsplit(self.base).netloc

    def _call(self, method: str, path: str, **kwargs):
        token = self._get_key()
        if not token:
            raise ProviderError("err_no_key")
        headers = {"Authorization": f"Bearer {token}", **kwargs.pop("headers", {})}
        return self.http.call(method, self.base + path, headers=headers, **kwargs)

    def _json(self, method: str, path: str, **kwargs) -> dict:
        data = parse_json(self._call(method, path, **kwargs))
        if not isinstance(data, dict):
            raise ProviderError("err_not_our_server")
        return data

    def health(self) -> dict:
        data = self._json("GET", "/v1/health", retries=1)
        if data.get("service") != "printivo-cloud-worker":
            raise ProviderError("err_not_our_server")
        if data.get("api") != 1:
            raise ProviderError("err_server_version", version=data.get("api"))
        return data

    def test_connection(self) -> TestResult:
        try:
            health = self.health()
        except ProviderError as exc:
            return TestResult(False, "err_not_our_server" if exc.key == "err_not_found_remote" else exc.key, exc.params)
        if not health["default_engine"]:
            return TestResult(False, "err_server_no_engine")
        if not health["gpu"]:
            return TestResult(True, "test_ok_server_cpu", {"engine": health["default_engine"]})
        return TestResult(True, "test_ok_server", {"gpu": health["gpu"], "engine": health["default_engine"]})

    def quote(self, video: VideoRequest) -> Quote:
        health = self.health()
        engine = video.options.get("remote_engine") or health["default_engine"]
        if engine not in [e["key"] for e in health["engines"] if e["available"]]:
            raise ProviderError("err_server_no_engine")
        notes = [] if health["gpu"] else [("note_server_cpu", {})]
        return Quote(self.info.key, engine, None, "price_own_server", {}, False, tuple(notes))

    # --- transfer --------------------------------------------------------------------------------------------------
    def upload(self, clip_file: Path, video: VideoRequest, approval, progress: Progress, cancelled: Cancelled) -> dict:
        self._require(approval, "upload")
        with open(clip_file, "rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        size, job_id = clip_file.stat().st_size, f"job-{approval.usage_id}-{digest[:24]}"
        state = self._json("POST", "/v1/jobs", retries=2, json={
            "job_id": job_id, "engine": approval.row["engine"], "size": size, "sha256": digest, "width": video.width,
            "height": video.height, "fps": video.fps, "frames": video.frames,
            "segment_frames": int(video.options.get("segment_frames", 300))})
        have = int(state["received"])
        with open(clip_file, "rb") as f:
            while have < size:
                if cancelled():
                    raise CloudCancelled
                f.seek(have)
                piece = f.read(PIECE)
                answer = self._call("PUT", f"/v1/jobs/{job_id}/clip", params={"offset": have}, data=piece,
                                    headers={"X-Chunk-SHA256": hashlib.sha256(piece).hexdigest(),
                                             "Content-Type": "application/octet-stream"},
                                    ok=(200, 409), retries=5, timeout=(10, 90))
                data = parse_json(answer)
                if answer.status_code == 409 and data.get("status") != "uploading":
                    raise ProviderError("err_service_refused", str(data)[:200], reason=str(data.get("status")))
                have = int(data["received"])            # 409: the server tells where to continue
                progress(have, size)
        return {"job_id": job_id, "host": self.host}

    def discard_upload(self, remote: dict) -> bool:
        return self._delete(remote.get("job_id", ""))

    def _send(self, remote: dict, video: VideoRequest) -> CloudJob:
        self._json("POST", f"/v1/jobs/{remote['job_id']}/start", timeout=(10, 95))
        return CloudJob(self.info.key, remote["job_id"], {"host": self.host})

    def find_lost_job(self, remote: dict, since: float) -> CloudJob | None:
        """`start` may be repeated without harm: the server starts a job once."""
        try:
            return self._send(remote, None)
        except ProviderError as exc:
            if exc.status == 404:
                return None
            raise

    # --- progress and result ---------------------------------------------------------------------------------------
    def poll(self, job: CloudJob) -> JobStatus:
        data = self._status(job)
        state = {"uploading": "queued"}.get(data["status"], data["status"])
        return JobStatus(state, data["done"], data["total"], data["speed"] or None,
                         error_key="err_cloud_failed" if state == "failed" else "", error_detail=data.get("error", ""))

    def _status(self, job: CloudJob) -> dict:
        try:
            return self._json("GET", f"/v1/jobs/{job.request_id}", retries=5)
        except ProviderError as exc:
            if exc.status == 404:
                raise ProviderError("err_result_gone", exc.detail, status=404) from None
            raise

    def download(self, job: CloudJob, video: VideoRequest, work: Path, out_dir: Path, segment_frames: int,
                 progress: Progress, check: Progress, cancelled: Cancelled) -> CloudResult:
        data, stage = self._status(job), work / "segments"
        stage.mkdir(parents=True, exist_ok=True)
        total, before, segments = sum(s["size"] for s in data["segments"]), 0, []
        token = {"Authorization": f"Bearer {self._get_key()}"}
        for item in data["segments"]:
            name = f"seg_{int(item['index']):05d}.mkv"            # our own name, not one the server chose
            file = stage / name
            if not (file.exists() and _sha256(file) == item["sha256"]):
                file.unlink(missing_ok=True)
                self.http.download(f"{self.base}/v1/jobs/{job.request_id}/segments/{int(item['index'])}", file,
                                   headers=token, expected=int(item["size"]), cancelled=cancelled,
                                   progress=lambda done, _: progress(before + done, total))
                if _sha256(file) != item["sha256"]:
                    file.unlink()
                    raise ProviderError("err_download_incomplete", f"checksum of {name}")
            frames = count_frames(file)
            if frames != item["frames"]:
                raise ProviderError("err_cloud_frame_count", expected=item["frames"], got=frames)
            before += item["size"]
            segments.append({"file": name, "first_frame": int(item["first_frame"]), "frames": frames})
        got = sum(s["frames"] for s in segments)
        if got != video.frames:
            raise ProviderError("err_cloud_frame_count", expected=video.frames, got=got)
        publish_segments(stage, out_dir, segments)
        notes = [{"key": "note_server_used_cpu", "params": {}}] if data["device"].startswith("CPU") else []
        return CloudResult(segments, video.width, video.height, got, video.width, video.height, notes=notes)

    def cancel(self, job: CloudJob) -> str:
        try:
            state = self._json("POST", f"/v1/jobs/{job.request_id}/cancel", retries=2)["status"]
        except ProviderError as exc:
            if exc.status == 404:
                return "missing"
            raise
        return "finished" if state == "done" else "removed"

    def cleanup(self, job: CloudJob) -> bool:
        return self._delete(job.request_id)

    def _delete(self, job_id: str) -> bool:
        try:
            return bool(job_id) and self._json("DELETE", f"/v1/jobs/{job_id}", retries=2).get("deleted") is True
        except ProviderError:
            return False


def _sha256(path: Path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()
