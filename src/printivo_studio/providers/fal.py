"""fal.ai: VEED and Bria video background removal through fal's queue.

Official pages used (read 2026-12-23):
  VEED model, price, schema   https://fal.ai/models/veed/video-background-removal/llms.txt
  Bria model, price, limits   https://fal.ai/models/bria/video/background-removal/llms.txt
  queue: submit/status/cancel https://fal.ai/docs/documentation/model-apis/inference/queue
  how long results are kept   https://fal.ai/docs/api-reference/inference-api/queue/result
  request headers             https://fal.ai/docs/documentation/model-apis/common-parameters
  upload, file deletion       https://fal.ai/docs/documentation/model-apis/fal-cdn
  private files, CDN token    https://fal.ai/docs/documentation/model-apis/file-access-controls
  retention                   https://fal.ai/docs/documentation/model-apis/media-expiration
  signed links                https://fal.ai/docs/platform-apis/v1/storage/files/sign
  unit price (free call)      https://fal.ai/docs/platform-apis/v1/models/pricing
  estimate (free call)        https://fal.ai/docs/platform-apis/v1/models/pricing/estimate
  charged amount              https://fal.ai/docs/platform-apis/v1/models/billing-events
  finding a lost request      https://fal.ai/docs/platform-apis/v1/models/requests/by-endpoint
  failed requests are free    https://fal.ai/docs/documentation/model-apis/pricing
  multipart upload            fal's own client, fal_client 1.1.1, client.py, class MultipartUpload
                              (https://pypi.org/project/fal-client/); the web pages name it but do not describe it
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

from . import clip
from .base import (Cancelled, CloudCancelled, CloudJob, CloudMattingProvider, CloudResult, JobStatus, Progress,
                   ProviderError, ProviderInfo, Quote, TestResult, VideoRequest, usd)
from .web import Http, error_text, parse_json

CHECKED = "2026-12-23"
KEY_NAME = "fal"                          # one key for both models
UPLOAD_HOURS = 24                         # fal deletes the sent clip after this time, whatever happens
RESULT_HOURS = 72                         # and the result after this one: enough to fetch it after a crash
PART = 10 * 1024 * 1024                   # part size of fal's own client
MAX_URL = 2083                            # maxLength of video_url in the VEED schema
PRICE_TOLERANCE = 1.02


@dataclass(frozen=True)
class Endpoints:
    queue: str = "https://queue.fal.run"
    rest: str = "https://rest.fal.ai"
    api: str = "https://api.fal.ai/v1"
    hosts: tuple[str, ...] = ("queue.fal.run", "rest.fal.ai", "api.fal.ai", ".fal.media")


class FalProvider(CloudMattingProvider):
    model = ""
    arguments: dict = {}

    def __init__(self, get_key: Callable[[], str | None], endpoints: Endpoints = Endpoints(), http: Http | None = None):
        self._get_key, self.at, self.http = get_key, endpoints, http or Http(endpoints.hosts)
        self._token: dict = {}

    # --- requests --------------------------------------------------------------------------------------------------
    def _auth(self) -> dict:
        key = self._get_key()
        if not key:
            raise ProviderError("err_no_key")
        return {"Authorization": f"Key {key}"}

    def _headers(self, hours: int | None = None) -> dict:
        head = {**self._auth(), "Accept": "application/json"}
        if hours:
            head.update(_lifecycle(hours))
        return head

    def _cdn(self, fresh: bool = False) -> dict:
        """Short-lived token for the file store, so the real key is never sent there."""
        if fresh or not self._token or self._token["until"] < time.time():
            data = self.http.json("POST", f"{self.at.rest}/storage/auth/token?storage_type=fal-cdn-v3",
                                  headers=self._headers(), json={}, retries=2)
            self._token = {"head": {"Authorization": f"{data.get('token_type', 'Bearer')} {data['token']}"},
                           "base": data.get("base_url", ""), "until": time.time() + 600}
        return self._token

    def test_connection(self) -> TestResult:
        """Reads the price list: needs a valid key, costs nothing."""
        try:
            price = self._live_price()
        except ProviderError as exc:
            return TestResult(False, exc.key, exc.params)
        if price is None:
            return TestResult(False, "err_cloud_model_missing")
        return TestResult(True, "test_ok_fal")

    def _live_price(self) -> float | None:
        data = self.http.json("GET", f"{self.at.api}/models/pricing", params={"endpoint_id": self.model},
                              headers=self._headers(), retries=1)
        for item in data.get("prices", []):
            if item.get("endpoint_id") == self.model and item.get("currency") == "USD":
                return float(item["unit_price"])
        return None

    # --- quote -----------------------------------------------------------------------------------------------------
    def _units(self, video: VideoRequest) -> float:
        raise NotImplementedError

    def _unit_price(self, live: float | None) -> tuple[float, bool]:
        """(USD per unit, was it confirmed by the live price list)."""
        raise NotImplementedError

    def _check_size(self, video: VideoRequest) -> None:
        limit = self.info
        if limit.max_seconds is not None and video.seconds >= limit.max_seconds:
            raise ProviderError("err_too_long", limit=round(limit.max_seconds), seconds=round(video.seconds, 1))
        if limit.max_side is not None and max(video.width, video.height) >= limit.max_side:
            raise ProviderError("err_too_large", limit=limit.max_side)

    def quote(self, video: VideoRequest) -> Quote:
        self._check_size(video)
        try:
            live = self._live_price()
        except ProviderError as exc:
            if exc.key in ("err_no_key", "err_key_invalid", "err_key_forbidden"):
                raise
            live = None                                       # price list not reachable: use the published price
        price, confirmed = self._unit_price(live)
        notes = [] if confirmed else [("note_list_price", {"date": CHECKED})]
        if live is not None and not confirmed:
            notes = [("note_price_changed", {"date": CHECKED})]
        return Quote(self.info.key, self.model, round(self._units(video) * price, 4), self.info.price_key,
                     {**self.info.price_params, "price": f"{price:g}"}, confirmed, tuple(notes))

    # --- upload ----------------------------------------------------------------------------------------------------
    def upload(self, clip_file: Path, video: VideoRequest, approval, progress: Progress, cancelled: Cancelled) -> dict:
        """Private upload: other people cannot open the file; the model gets a signed link that ends after a day."""
        self._require(approval, "upload")
        size = clip_file.stat().st_size
        url = (self._upload_small if size <= PART else self._upload_parts)(clip_file, size, progress, cancelled)
        remote = {"file_url": url, "uploaded": time.time()}
        try:
            signed = self.http.json("POST", f"{self.at.api}/storage/files/sign", params={"url": url},
                                    headers=self._headers(), json={"expiration_seconds": UPLOAD_HOURS * 3600},
                                    retries=2)["signed_url"]
            if len(signed) > MAX_URL:
                raise ProviderError("err_private_link", f"signed link has {len(signed)} characters")
        except (ProviderError, KeyError) as exc:
            self.discard_upload(remote)
            raise exc if isinstance(exc, ProviderError) else ProviderError("err_bad_answer", "no signed_url") from None
        return {**remote, "signed_url": signed}

    def _upload_small(self, clip_file: Path, size: int, progress: Progress, cancelled: Cancelled) -> str:
        begin = self.http.json("POST", f"{self.at.rest}/storage/upload/initiate?storage_type=fal-cdn-v3",
                               headers=self._headers(UPLOAD_HOURS), retries=2,
                               json={"file_name": "clip.mp4", "content_type": "video/mp4"})
        if cancelled():
            raise CloudCancelled
        # upload_url is already signed; our key is not sent along
        self.http.call("PUT", begin["upload_url"], data=clip_file.read_bytes(), headers={"Content-Type": "video/mp4"},
                       ok=(200, 201, 204), retries=2, timeout=(10, 600), any_host=True)
        progress(size, size)
        return begin["file_url"]

    def _upload_parts(self, clip_file: Path, size: int, progress: Progress, cancelled: Cancelled) -> str:
        token = self._cdn(fresh=True)
        begin = self.http.json("POST", f"{token['base']}/files/upload/multipart", ok=(200, 201), retries=2, headers={
            **token["head"], "Accept": "application/json", "Content-Type": "video/mp4", "X-Fal-File-Name": "clip.mp4",
            **_lifecycle(UPLOAD_HOURS)})
        access, upload_id, parts = begin["access_url"], begin["uploadId"], []
        with open(clip_file, "rb") as f:
            for number in range(1, math.ceil(size / PART) + 1):
                if cancelled():
                    raise CloudCancelled
                answer = self.http.call("PUT", f"{access}/multipart/{upload_id}/{number}", data=f.read(PART),
                                        headers={**self._cdn()["head"], "Content-Type": "video/mp4",
                                                 "Accept-Encoding": "identity"},
                                        ok=(200, 201), retries=4, timeout=(10, 600))
                parts.append({"partNumber": number, "etag": answer.headers["etag"]})
                progress(min(size, number * PART), size)
        self.http.call("POST", f"{access}/multipart/{upload_id}/complete", headers=self._cdn()["head"],
                       json={"parts": parts}, ok=(200, 201, 204), retries=2)
        return access

    def discard_upload(self, remote: dict) -> bool:
        return self._delete_file(remote.get("file_url", ""))

    def _delete_file(self, url: str) -> bool:
        try:
            self.http.call("POST", f"{self.at.rest}/storage/files/delete", headers=self._headers(),
                           json={"file_url": url}, ok=(200, 202, 204), retries=1)
            return True
        except ProviderError:
            return False

    # --- the paid request ------------------------------------------------------------------------------------------
    def _send(self, remote: dict, video: VideoRequest) -> CloudJob:
        answer = self.http.json("POST", f"{self.at.queue}/{self.model}", json=self._input(remote), headers={
            # Request texts (links only, no pictures) stay in fal's request history: without that history fal keeps a
            # result for 6 to 60 minutes only, and a paid result would be lost after a crash.
            **self._headers(RESULT_HOURS), "x-app-fal-disable-fallback": "true"})
        request_id = answer.get("request_id")
        if not request_id:
            raise ProviderError("err_bad_answer", "no request_id", sent="maybe")
        return self._job(request_id, remote, answer)

    def _input(self, remote: dict) -> dict:
        return {"video_url": remote["signed_url"], **self.arguments}

    def _job(self, request_id: str, remote: dict, answer: dict | None = None) -> CloudJob:
        owner, app = self.model.split("/")[:2]
        base = f"{self.at.queue}/{owner}/{app}/requests/{request_id}"
        links = {"status_url": f"{base}/status", "response_url": base, "cancel_url": f"{base}/cancel"}
        for name in links:
            given = (answer or {}).get(name, "")
            if given.startswith(self.at.queue + "/"):
                links[name] = given
        return CloudJob(self.info.key, request_id, {**links, "file_url": remote.get("file_url", "")})

    def check_price(self, remote: dict, approved_usd: float) -> None:
        """fal's own free estimate for this exact clip, asked just before the paid request. Some models do not support
        it; then the approved amount from the price list stands."""
        try:
            data = self.http.json("POST", f"{self.at.api}/models/pricing/estimate", headers=self._headers(),
                                  params={"expand": "account_pricing"},
                                  json={"items": [{"endpoint_id": self.model, "input": self._input(remote)}]})
            total = data["items"][0]["cost_total"] if data.get("status") == "complete" else None
        except (ProviderError, KeyError, IndexError, TypeError):
            return
        if total is not None and float(total) > approved_usd * PRICE_TOLERANCE + 0.01:
            raise ProviderError("err_price_higher", approved=usd(approved_usd), real=usd(float(total)))

    def find_lost_job(self, remote: dict, since: float) -> CloudJob | None:
        """The private link of our clip exists once in the world, so a request that contains it is ours."""
        start = datetime.fromtimestamp(since - 120, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        cursor, name = None, remote.get("file_url", "")
        for _ in range(5):
            data = self.http.json("GET", f"{self.at.api}/models/requests/by-endpoint", headers=self._headers(), retries=2,
                                  params={"endpoint_id": self.model, "start": start, "limit": 100, "expand": "payloads",
                                          **({"cursor": cursor} if cursor else {})})
            for item in data.get("items", []):
                if name and name in str((item.get("json_input") or {}).get("video_url", "")):
                    return self._job(item["request_id"], remote)
            cursor = data.get("next_cursor")
            if not cursor:
                break
        return None

    # --- progress and result ---------------------------------------------------------------------------------------
    def poll(self, job: CloudJob) -> JobStatus:
        data = self.http.json("GET", job.data["status_url"], headers=self._headers(), ok=(200, 202), retries=4)
        state = data.get("status")
        if state == "IN_QUEUE":
            return JobStatus("queued", queue_position=data.get("queue_position"))
        if state == "IN_PROGRESS":
            return JobStatus("running")
        if state != "COMPLETED":
            raise ProviderError("err_bad_answer", f"status {state}")
        if data.get("error"):
            if data.get("error_type") == "client_cancelled":
                return JobStatus("cancelled")
            return JobStatus("failed", error_key="err_cloud_failed", error_detail=str(data["error"])[:300])
        return JobStatus("done")

    def _result(self, job: CloudJob) -> tuple[list[str], str | None]:
        answer = self.http.call("GET", job.data["response_url"], headers=self._headers(), retries=4,
                                ok=(200, 400, 404, 422, 499, 500, 504))
        if answer.status_code == 404:
            raise ProviderError("err_result_gone", error_text(answer), status=404)
        if answer.status_code != 200:
            raise ProviderError("err_cloud_failed", error_text(answer), sent="rejected", status=answer.status_code,
                                reason=error_text(answer))
        video = parse_json(answer).get("video")
        files = video if isinstance(video, list) else [video] if video else []
        links = [f["url"] for f in files if isinstance(f, dict) and f.get("url")]
        if not links:
            raise ProviderError("err_bad_answer", "no video in the result")
        return links, answer.headers.get("X-Fal-Billable-Units")

    def download(self, job: CloudJob, video: VideoRequest, work: Path, out_dir: Path, segment_frames: int,
                 progress: Progress, check: Progress, cancelled: Cancelled) -> CloudResult:
        raw = work / "result.bin"
        links, units = self._result(job)
        job.data["output_urls"] = links
        if units:
            job.data["billable_units"] = units
        if not raw.exists():
            work.mkdir(parents=True, exist_ok=True)
            self._fetch(links[0], raw, progress, cancelled)
        stage = work / "segments"
        segments, facts = clip.matte_to_segments(raw, video, stage, segment_frames, check, cancelled)
        clip.publish_segments(stage, out_dir, segments)
        raw.unlink(missing_ok=True)
        notes = []
        if facts["height"] < video.height:
            notes.append({"key": "note_cloud_smaller", "params": {"width": facts["width"], "height": facts["height"]}})
        if facts["repeated_frames"]:
            notes.append({"key": "note_cloud_repeated", "params": {"count": facts["repeated_frames"]}})
        return CloudResult(segments, video.width, video.height, video.frames, facts["width"], facts["height"],
                           self.actual_cost(job), notes)

    def _fetch(self, url: str, target: Path, progress: Progress, cancelled: Cancelled) -> None:
        host = urlsplit(url).hostname or ""
        ours = any(host == h or (h.startswith(".") and host.endswith(h)) for h in self.at.hosts)
        try:
            self.http.download(url, target, headers=self._cdn()["head"] if ours else {}, progress=progress,
                               cancelled=cancelled, any_host=not ours)
        except ProviderError as exc:
            if exc.status == 404 or exc.status == 410:
                raise ProviderError("err_result_gone", exc.detail, status=exc.status) from None
            raise

    def cancel(self, job: CloudJob) -> str:
        answer = self.http.call("PUT", job.data["cancel_url"], headers=self._headers(), ok=(200, 202, 400, 404), retries=2)
        return {200: "removed", 202: "requested", 400: "finished", 404: "missing"}[answer.status_code]

    def cleanup(self, job: CloudJob) -> bool:
        return all([self._delete_file(u) for u in [job.data.get("file_url"), *job.data.get("output_urls", [])] if u])

    def actual_cost(self, job: CloudJob) -> float | None:
        """Needs a key with fal's BILLING or FULL preset. With a normal API key fal refuses, and the estimate stays."""
        try:
            data = self.http.json("GET", f"{self.at.api}/models/billing-events", headers=self._headers(),
                                  params={"request_id": job.request_id, "start": _days_ago(80)})
            events = [e for e in data.get("billing_events", []) if e.get("request_id") == job.request_id]
            return round(sum(float(e["cost_total"]) for e in events), 6) if events else None
        except (ProviderError, KeyError, TypeError, ValueError):
            return None


class FalVeed(FalProvider):
    model = "veed/video-background-removal"
    # vp9 = one WebM with an alpha channel. refine_foreground_edges is the better and dearer setting.
    arguments = {"output_codec": "vp9", "refine_foreground_edges": True, "subject_is_person": True}
    BASE, REFINED = 0.015, 0.0225                     # USD per started 30 frames, published 2026-12-23
    info = ProviderInfo(
        key="fal_veed", name="VEED (fal.ai)", purpose_key="purpose_matting", price_key="price_veed",
        price_params={"price": "0.0225"}, retention_key="retention_fal",
        retention_params={"upload_hours": UPLOAD_HOURS, "result_hours": RESULT_HOURS}, sent_key="sent_clip",
        website="https://fal.ai/dashboard/keys", destination="fal.ai, VEED",
        sources=("https://fal.ai/models/veed/video-background-removal/llms.txt",
                 "https://fal.ai/docs/documentation/model-apis/media-expiration",
                 "https://fal.ai/docs/documentation/model-apis/file-access-controls"), checked=CHECKED)

    def _units(self, video: VideoRequest) -> float:
        return math.ceil(video.frames / 30)

    def _unit_price(self, live: float | None) -> tuple[float, bool]:
        # The price list has one number per model; on the model page it is the price without edge refinement.
        if live is None:
            return self.REFINED, False
        if any(abs(live - known) < 1e-9 for known in (self.BASE, self.REFINED)):
            return self.REFINED, True
        return max(self.REFINED, live * self.REFINED / self.BASE), False


class FalBria(FalProvider):
    model = "bria/video/background-removal"
    arguments = {"background_color": "Transparent", "output_container_and_codec": "webm_vp9", "preserve_audio": False}
    PRICE = 0.14                                      # USD per second, published 2026-12-23
    info = ProviderInfo(
        key="fal_bria", name="Bria (fal.ai)", purpose_key="purpose_matting_short", price_key="price_bria",
        price_params={"price": "0.14"}, retention_key="retention_fal",
        retention_params={"upload_hours": UPLOAD_HOURS, "result_hours": RESULT_HOURS}, sent_key="sent_clip",
        website="https://fal.ai/dashboard/keys", destination="fal.ai, Bria",
        sources=("https://fal.ai/models/bria/video/background-removal/llms.txt",
                 "https://fal.ai/docs/documentation/model-apis/media-expiration"), checked=CHECKED,
        max_seconds=30, max_side=4000)

    def _units(self, video: VideoRequest) -> float:
        return math.ceil(video.seconds)

    def _unit_price(self, live: float | None) -> tuple[float, bool]:
        return (self.PRICE, False) if live is None else (live, abs(live - self.PRICE) < 1e-9)


def _lifecycle(hours: int) -> dict:
    """Private and self-deleting. Both header names, as in fal's own client: the file store reads one, the API the other."""
    value = json.dumps({"expiration_duration_seconds": hours * 3600, "initial_acl": {"default": "forbid", "rules": []}})
    return {"X-Fal-Object-Lifecycle": value, "X-Fal-Object-Lifecycle-Preference": value}


def _days_ago(days: int) -> str:
    return datetime.fromtimestamp(time.time() - days * 86400, timezone.utc).strftime("%Y-%m-%d")
