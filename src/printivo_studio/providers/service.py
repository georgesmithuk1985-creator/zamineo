"""Everything the window needs from the cloud, without Qt. Returns plain dicts with ready texts. ui/cloud.py uses it.

    video = service.video_request(project_id, height, first_frame, frames)
    quote = service.request_quote("fal_veed", video, language)       -> show it, with two boxes to tick
    run_token = service.approve(quote["token"], consent_upload, consent_cost)
    result = service.run_matting(run_token, work_dir, alpha_dir, emit, cancelled)       -> in a background thread
    after a restart: service.stored_result(id) or service.run_matting(service.resume_token(id), ...)
"""
from __future__ import annotations

import shutil
import secrets
import time
from fractions import Fraction
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from ..core.chunks import SEG
from ..core.store import MY_BACKGROUNDS, Store, StoreError
from .base import (CloudCancelled, CloudJob, CloudMattingProvider, CloudPaused, ProviderError, Quote, VideoRequest,
                   idempotency_key, source_fingerprint, usd)
from .budget import ApprovalToken, BudgetManager
from .clip import make_upload_clip
from .credentials import CredentialError, Credentials, mask
from .fal import KEY_NAME as FAL_KEY, UPLOAD_HOURS, FalBria, FalVeed
from .gemini import GeminiImages
from .messages import text
from .own_server import OwnServer

URL_SETTING = "own_server_url"
TESTS_SETTING = "provider_tests"
# Share of the progress bar for each step
PLACES = {"stage_cloud_prepare": (0.0, 0.2), "stage_upload": (0.2, 0.5), "stage_cloud": (0.5, 0.85),
          "stage_download": (0.85, 0.92), "stage_cloud_check": (0.92, 1.0)}
# The service did its work (and charges for it), but this result can never be used. Trying again would not change that.
UNUSABLE = ("err_result_gone", "err_cloud_no_alpha", "err_cloud_frame_count", "err_cloud_result_unreadable")
LOST_CONTACT = 15 * 60                    # seconds without any answer before the app stops asking; the job itself goes on
NOT_RECEIVED_AFTER = 30 * 60              # a request the service still does not know after this time never arrived
Emit = Callable[[dict], None]


class ProviderService:
    def __init__(self, store: Store, credentials: Credentials | None = None, providers: list | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.store, self.budget, self._sleep = store, BudgetManager(store), sleep
        self._credentials = credentials
        if providers is None:
            providers = [FalVeed(lambda: self.key(FAL_KEY)), FalBria(lambda: self.key(FAL_KEY)),
                         OwnServer(lambda: self.key("own_server"), self.server_url),
                         GeminiImages(lambda: self.key("google_ai_studio"))]
        self.providers = {p.info.key: p for p in providers}

    @property
    def credentials(self) -> Credentials:
        """Raises CredentialError when Windows offers no secure store. The app itself still works then."""
        if self._credentials is None:
            self._credentials = Credentials()
        return self._credentials

    def key(self, slot: str) -> str | None:
        return self.credentials.get(slot)

    # --- keys and settings -----------------------------------------------------------------------------------------
    def _provider(self, key: str):
        if key not in self.providers:
            raise ProviderError("err_unknown_provider", key)
        return self.providers[key]

    def _slot(self, key: str) -> str:
        """Both fal.ai models use the same key."""
        self._provider(key)
        return FAL_KEY if key.startswith("fal_") else key

    def server_url(self) -> str:
        return self.store.get_setting(URL_SETTING, "")

    def set_url(self, key: str, url: str) -> None:
        from .web import check_url
        if not self._provider(key).info.needs_url:
            raise ProviderError("err_unknown_provider", key)
        url = url.strip().rstrip("/")
        if url:
            check_url(url)
        self.store.set_setting(URL_SETTING, url)
        self._forget_test(self._slot(key))

    def save_key(self, key: str, value: str) -> None:
        self.credentials.save(self._slot(key), value)
        self._forget_test(self._slot(key))

    def remove_key(self, key: str) -> None:
        self.credentials.remove(self._slot(key))
        self._forget_test(self._slot(key))

    def _forget_test(self, slot: str) -> None:
        tests = self.store.get_setting(TESTS_SETTING, {})
        self.store.set_setting(TESTS_SETTING, {k: v for k, v in tests.items() if self._slot(k) != slot})

    def test(self, key: str, language: str = "en") -> dict:
        """Blocking network call, no cost. Returns {"ok", "text"}; providers_view() then shows the same result."""
        result = self._provider(key).test_connection()
        params = {k: v for k, v in result.params.items() if isinstance(v, (str, int, float))}
        tests = self.store.get_setting(TESTS_SETTING, {})
        self.store.set_setting(TESTS_SETTING, {**tests, key: {"ok": result.ok, "key": result.key, "params": params,
                                                              "time": time.time()}})
        return {"ok": result.ok, "text": text(result.key, language, **params)}

    def providers_view(self, language: str = "en") -> list[dict]:
        tests, rows = self.store.get_setting(TESTS_SETTING, {}), []
        for key, provider in self.providers.items():
            info, test, problem, value = provider.info, tests.get(key), "", None
            try:
                value = self.key(self._slot(key))
            except CredentialError as exc:
                problem = text(exc.key, language, **exc.params)
            url = self.server_url() if info.needs_url else ""
            ready = bool(value) and (bool(url) or not info.needs_url)
            rows.append({
                "key": key, "name": text("name_own_server", language) if info.needs_url else info.name,
                "purpose": text(info.purpose_key, language), "has_key": bool(value), "masked": mask(value),
                "status": "error" if problem else "none" if not ready or not test else "ok" if test["ok"] else "error",
                "status_text": problem or (
                    text(test["key"], language, **test["params"]) if ready and test
                    else text("status_not_tested" if ready else "err_no_url" if value else "status_no_key", language)),
                "price_text": text(info.price_key, language, **info.price_params),
                "retention_text": text(info.retention_key, language, **info.retention_params),
                "what_is_sent": text(info.sent_key, language), "website": info.website, "needs_url": info.needs_url,
                "url": url, "enabled": ready, "can_generate": info.kind == "image", "sources": list(info.sources),
                "checked": info.checked})
        return rows

    def engines_view(self, language: str = "en") -> list[dict]:
        """Cloud entries for the engine list. The key is also the argument of request_quote()."""
        out = []
        for row in self.providers_view(language):
            info = self.providers[row["key"]].info
            if info.kind == "matting":
                out.append({"key": row["key"], "name": row["name"], "description": row["purpose"],
                            "license": text(info.license_key, language), "where": "cloud", "available": row["enabled"],
                            "reason": "" if row["enabled"] else row["status_text"], "recommended": False,
                            "temporal": info.temporal})
        return out

    # --- budget ----------------------------------------------------------------------------------------------------
    def set_budget(self, limit: float) -> None:
        self.budget.set_limit(limit)

    def budget_view(self, language: str = "en", rows: int = 100) -> dict:
        s = self.budget.summary()
        spent = s["spent"] + s["reserved"]
        guessed = any(r["paid"] and r["actual_usd"] is None and r["state"] in ("submitted", "finished", "unknown")
                      for r in self.store.list_usage(month=time.strftime("%Y-%m")))
        ledger = []
        for row in self.store.list_usage(limit=rows):
            if row["state"] == "quoted":
                continue
            info = self.providers[row["provider"]].info if row["provider"] in self.providers else None
            ledger.append({
                "id": row["id"], "time_text": time.strftime("%Y-%m-%d %H:%M", time.localtime(row["created"])),
                "provider": info.name if info else row["provider"], "what": text(f"what_{row['kind']}", language,
                                                                                 **row["request"].get("facts", {})),
                "estimate_text": text("cost_own_server", language) if not row["paid"]
                else usd(row["estimate_usd"]),
                # empty = the service has not reported the charged amount; the window says "unknown" then
                "actual_text": usd(row["actual_usd"]) if row["actual_usd"] is not None and row["cost_note"] == "reported"
                else text("cost_zero", language) if row["state"] == "failed" else "",
                "state": row["state"], "status_text": text(f"state_{row['state']}", language),
                "can_resume": row["state"] in ("submitted", "unknown") and row["kind"] == "matting"})
        return {"limit": s["limit"], "spent": round(spent, 4), "remaining": round(s["remaining"], 4),
                "spent_text": text("spent_about", language, usd=usd(spent)) if guessed or s["reserved"] else usd(spent),
                "limit_text": usd(s["limit"]), "ledger": ledger}

    # --- video: quote, approval ------------------------------------------------------------------------------------
    def video_request(self, project_id: str, height: int, first_frame: int = 0, frames: int | None = None,
                      segment_frames: int = SEG, **options) -> VideoRequest:
        """The piece of the project's source that would be sent. The source file is only read."""
        from ..media.probe import probe
        from ..media.video_io import conformed_count
        source = self.store.get_project(project_id)["source_path"]
        if not Path(source).is_file():
            raise ProviderError("err_file_missing", name=Path(source).name)
        info = probe(source)
        total = conformed_count(info)
        frames = min(frames or total, total - first_frame)
        if frames <= 0 or first_frame < 0:
            raise ProviderError("err_source_short", expected=first_frame + 1, got=total)
        width = round(height * 16 / 9 / 2) * 2                           # the 16:9 canvas used in the whole app
        return VideoRequest(project_id, str(source), first_frame, frames, width, height, str(Fraction(info.nominal_fps)),
                            source_fingerprint(source), {**options, "segment_frames": segment_frames})

    def request_quote(self, engine_key: str, video: VideoRequest, language: str = "en") -> dict:
        """The `cloudQuote` dict. Costs nothing and sends nothing but the key check and the price question."""
        provider = self._provider(engine_key)
        if not isinstance(provider, CloudMattingProvider):
            raise ProviderError("err_unknown_provider", engine_key)
        quote = provider.quote(video)
        what = f"{video.first_frame}+{video.frames}@{video.width}x{video.height}"
        idem = idempotency_key(video.project, f"{engine_key}/{quote.engine}", what, video.fingerprint)
        facts = {"seconds": round(video.seconds, 1), "width": video.width, "height": video.height}
        return self._quote_view(provider, quote, "matting", video.project, idem,
                                {"video": video.to_dict(), "facts": facts}, facts, language)

    def _quote_view(self, provider, quote: Quote, kind: str, project: str | None, idem: str, request: dict,
                    facts: dict, language: str) -> dict:
        info, running = provider.info, self.budget.active(idem)
        notes = [text(k, language, **p) for k, p in quote.notes]
        warnings: list[str] = []
        view = {
            "provider": text("name_own_server", language) if info.needs_url else info.name, "provider_key": info.key,
            "engine": quote.engine, "estimate_usd": quote.estimate_usd,
            "estimate_text": text("cost_own_server", language) if quote.estimate_usd is None
            else usd(quote.estimate_usd),
            "unit_text": " ".join([text(quote.unit_key, language, **quote.unit_params), *notes]),
            "destination": info.destination or getattr(provider, "host", ""),
            "retention_text": text(info.retention_key, language, **info.retention_params),
            "what_is_sent": text(info.sent_key + "_detail", language, **facts), "over_limit": False, "token": "",
            "resume_id": 0, "warnings": warnings}
        if running and running["state"] in ("submitted", "unknown"):       # paid for already: continue, do not pay again
            warnings.insert(0, text("note_already_sent", language))
            return {**view, "resume_id": running["id"]}
        if self.budget.already_finished(idem):
            warnings.insert(0, text("note_already_done", language))
        view["over_limit"] = info.paid and not self.budget.fits(quote.estimate_usd)
        if view["over_limit"]:
            limit = self.budget.limit
            warnings.insert(0, text("err_no_budget" if limit <= 0 else "err_over_budget", language, limit=usd(limit),
                                    needed=usd(quote.estimate_usd)))
        view["token"] = self.budget.add_quote(quote, kind, project, idem, info.paid, request)
        return view

    def approve(self, token: str, consent_upload: bool, consent_cost: bool) -> str:
        """Returns the token for run_matting() or generate_background()."""
        return self.budget.approve(token, consent_upload, consent_cost).value

    def decline(self, token: str) -> None:
        if token:
            self.budget.decline(token)

    def pending(self, language: str = "en") -> list[dict]:
        """Jobs that were sent before the app closed. Fetching them costs nothing more."""
        return [{"id": r["id"], "project": r["project"], "provider": r["provider"], "state": r["state"],
                 "status_text": text(f"state_{r['state']}", language),
                 "what": text(f"what_{r['kind']}", language, **r["request"].get("facts", {}))}
                for r in self.budget.pending() if r["kind"] == "matting"]

    def stored_result(self, usage_id: int) -> dict | None:
        """The result of a job that was fetched completely before the app stopped."""
        row = self.store.get_usage(usage_id)
        return row["request"].get("result") if row["state"] == "finished" else None

    def release_orphans(self, used: set[int]) -> None:
        """Approved jobs that nothing will start any more (removed from the queue) stop reserving money."""
        for row in self.store.list_usage(states=("approved",)):
            if row["kind"] == "matting" and row["id"] not in used:
                self.budget.release(row["id"], "removed")

    def resume_token(self, usage_id: int) -> str:
        return self.budget.reopen(usage_id).value

    def clear_unknown(self, usage_id: int, charged: bool) -> None:
        self.budget.clear_unknown(usage_id, charged)

    def refresh_costs(self) -> int:
        """Ask the services for charged amounts that were not known yet. Returns how many were found."""
        found = 0
        for row in self.store.list_usage(month=time.strftime("%Y-%m"), states=("finished",)):
            provider = self.providers.get(row["provider"])
            if row["actual_usd"] is None and row["request_id"] and isinstance(provider, CloudMattingProvider):
                cost = provider.actual_cost(CloudJob(row["provider"], row["request_id"], row["request"].get("job", {})))
                if cost is not None:
                    self.store.update_usage(row["id"], actual_usd=cost, cost_note="reported")
                    found += 1
        return found

    # --- video: the job itself (worker process or background thread) -------------------------------------------------
    def run_matting(self, run_token: str, work_dir: str | Path, alpha_dir: str | Path, emit: Emit = lambda e: None,
                    cancelled: Callable[[], bool] = lambda: False, poll_seconds: float = 5.0) -> dict:
        """Prepare, send, wait, fetch, check. Can be called again with the same or a resumed token after any crash:
        it continues where it was and never submits twice. Raises ProviderError or CloudCancelled. `cancelled` may
        raise CloudPaused itself: then everything stops here, but the job at the service goes on.

        Returns {"usage_id","segments":[{"file","first_frame","frames"}],"first_frame","frames","width","height",
        "native_width","native_height","actual_usd","estimate_usd","notes":[{"key","params"}]}. Frame numbers of the
        segments count from the beginning of the piece; "first_frame" is its place in the source."""
        approval = self.budget.load(run_token)
        row, provider = approval.row, self._provider(approval.provider)
        if not isinstance(provider, CloudMattingProvider) or row["kind"] != "matting":
            raise ProviderError("err_not_approved", "wrong kind of approval")
        video = VideoRequest.from_dict(row["request"]["video"])
        work = Path(work_dir) / f"cloud_{approval.usage_id}"
        steps = _Steps(emit)
        try:
            if row["state"] == "approved":
                job = self._send(provider, video, approval, work, steps, cancelled)
            else:
                job = self._found_again(provider, approval, row)
            self._wait(provider, job, approval, steps, cancelled, poll_seconds)
            steps.stage("stage_download")
            result = provider.download(job, video, work, Path(alpha_dir), int(video.options["segment_frames"]),
                                       steps.progress, steps.check, cancelled)
        except ProviderError as exc:
            if exc.sent == "rejected" and exc.key == "err_cloud_failed":
                approval.failed(exc.key)                       # the service reported a failure: nothing is charged
            elif exc.key in UNUSABLE and approval.row["state"] == "submitted":
                approval.finished(unusable=exc.key)
            raise
        notes = list(result.notes)
        if not provider.cleanup(job):
            notes.append({"key": "note_remote_not_deleted", "params": {}})
        summary = {"usage_id": approval.usage_id, "segments": result.segments, "first_frame": video.first_frame,
                "frames": result.frames, "width": result.width, "height": result.height,
                "native_width": result.native_width, "native_height": result.native_height,
                "actual_usd": result.actual_usd, "estimate_usd": row["estimate_usd"], "notes": notes}
        approval.remember(job=job.data, result=summary)
        approval.finished(actual_usd=result.actual_usd)
        shutil.rmtree(work, ignore_errors=True)
        return summary

    def _send(self, provider: CloudMattingProvider, video: VideoRequest, approval: ApprovalToken, work: Path,
              steps: "_Steps", cancelled) -> CloudJob:
        remote: dict = {}
        try:
            if not Path(video.source).is_file():
                raise ProviderError("err_file_missing", name=Path(video.source).name)
            if source_fingerprint(video.source) != video.fingerprint:
                raise ProviderError("err_cloud_source_changed")
            _check_space(work, video)
            remote = approval.row["request"].get("remote", {})
            if not remote or time.time() - remote.get("uploaded", 0) > (UPLOAD_HOURS - 4) * 3600:
                remote, clip_file = {}, work / "upload.mp4"
                if not clip_file.exists():
                    steps.stage("stage_cloud_prepare")
                    make_upload_clip(video, clip_file, steps.progress, cancelled)
                steps.stage("stage_upload")
                remote = provider.upload(clip_file, video, approval, steps.progress, cancelled)
                approval.remember(remote=remote)
            if cancelled():
                raise CloudCancelled
            provider.check_price(remote, approval.row["estimate_usd"])
            job = provider.submit(remote, video, approval)
            (work / "upload.mp4").unlink(missing_ok=True)
            return job
        except CloudCancelled:
            self._undo(provider, approval, remote, "cancelled")
            shutil.rmtree(work, ignore_errors=True)
            raise
        except ProviderError as exc:
            # A lost connection before the paid request may be tried again with the same approval.
            if approval.row["state"] == "approved" and exc.key in ("err_price_higher", "err_cloud_source_changed",
                                                                   "err_source_short", "err_over_budget"):
                self._undo(provider, approval, remote, exc.key)
            raise

    @staticmethod
    def _undo(provider: CloudMattingProvider, approval: ApprovalToken, remote: dict, why: str) -> None:
        if approval.row["state"] == "approved":
            approval.failed(why)
        if remote:
            provider.discard_upload(remote)

    def _found_again(self, provider: CloudMattingProvider, approval: ApprovalToken, row: dict) -> CloudJob:
        if row["state"] == "submitted":
            approval.require(provider.info.key, "resume")
            return CloudJob(row["provider"], row["request_id"], dict(row["request"].get("job", {})))
        sent_at = row["request"].get("sent_at", row["created"])
        job = provider.find_lost_job(row["request"].get("remote", {}), sent_at)
        if job is None:
            if time.time() - sent_at < NOT_RECEIVED_AFTER:
                raise ProviderError("err_unknown_request")
            approval.failed("not_received", actual_usd=0.0)     # the service's own list does not have it: nothing to pay
            raise ProviderError("err_not_received")
        approval.submitted(job)
        return job

    def _wait(self, provider: CloudMattingProvider, job: CloudJob, approval: ApprovalToken, steps: "_Steps", cancelled,
              poll_seconds: float) -> None:
        steps.stage("stage_cloud")
        started, asked_to_stop, last_answer = time.time(), 0.0, time.time()
        while True:
            if cancelled() and not asked_to_stop:
                answer = provider.cancel(job)
                if answer == "removed":
                    approval.failed("cancelled")
                    provider.cleanup(job)
                    raise CloudCancelled
                asked_to_stop = time.time()
            try:
                status = provider.poll(job)
            except ProviderError as exc:
                if (exc.key not in ("err_no_connection", "err_service_down", "err_too_many_requests")
                        or time.time() - last_answer > LOST_CONTACT):
                    raise
                steps.note("note_cloud_no_contact")             # the job at the service goes on without us
                self._sleep(poll_seconds)
                continue
            last_answer = time.time()
            if status.state == "done":
                if asked_to_stop:                    # too late to stop: it is paid for, the user can still fetch it
                    raise ProviderError("err_cancel_too_late")
                return
            if status.state == "cancelled":
                approval.failed("cancelled")
                raise CloudCancelled
            if status.state == "failed":
                raise ProviderError(status.error_key or "err_cloud_failed", status.error_detail, sent="rejected",
                                    reason=status.error_detail)
            if asked_to_stop and time.time() - asked_to_stop > 60:
                raise ProviderError("err_cancel_not_confirmed")
            steps.waiting(status, time.time() - started)
            self._sleep(poll_seconds)

    # --- background picture ----------------------------------------------------------------------------------------
    def background_quote(self, prompt: str, language: str = "en", size: str = "4K") -> dict:
        """The `cloudQuote` dict for one generated background. Only the description would be sent, no video."""
        from .gemini import PIXELS, check_prompt
        provider = self._provider("google_ai_studio")
        prompt = check_prompt(prompt)
        if not self.credentials.has(self._slot("google_ai_studio")):
            raise ProviderError("err_no_key")
        quote = provider.quote(prompt, size)
        idem = secrets.token_hex(16)               # the same words twice are two pictures; one approval is still one request
        return self._quote_view(provider, quote, "background", None, idem, {"prompt": prompt, "size": size},
                                {"pixels": PIXELS[size]}, language)

    def generate_background(self, run_token: str, category: str = MY_BACKGROUNDS, name: str = "",
                            language: str = "en") -> dict:
        """One paid request. Returns the new library entry. Google's answer cannot be fetched a second time."""
        approval = self.budget.load(run_token)
        request, provider = approval.row["request"], self._provider(approval.provider)
        if approval.row["kind"] != "background":
            raise ProviderError("err_not_approved", "wrong kind of approval")
        picture, mime, cost = provider.generate(request["prompt"], approval, request["size"])
        approval.finished(estimate_usd=cost, cost_note="usage" if cost is not None else None)
        suffix = {"image/png": ".png", "image/webp": ".webp"}.get(mime, ".jpg")
        if cv2.imdecode(np.frombuffer(picture, np.uint8), cv2.IMREAD_REDUCED_COLOR_8) is None:
            raise ProviderError("err_no_picture", "the picture cannot be read")
        file = self.store.root / "cache" / f"generated_{approval.usage_id}{suffix}"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(picture)                  # stays here if the import fails, because it is paid for
        entry = self.store.import_background(file, category, name or request["prompt"][:60],
                                             text("license_gemini", language))
        file.unlink(missing_ok=True)
        return entry


class _Steps:
    """Progress in the format of the worker process. `overall` moves only with measured work."""

    def __init__(self, emit: Emit):
        self.emit, self.key, self.started, self.last = emit, "", 0.0, 0.0

    def stage(self, key: str) -> None:
        self.key, self.started, self.last = key, time.time(), 0.0
        self.emit({"type": "stage", "key": key})

    def check(self, done: int, total: int) -> None:
        if self.key != "stage_cloud_check":
            self.stage("stage_cloud_check")
        self.progress(done, total)

    def note(self, key: str, **detail) -> None:
        self.emit({"type": "note", "key": key, "detail": detail})

    def progress(self, done: int, total: int, speed: float | None = None) -> None:
        now = time.time()
        if done < total and now - self.last < 0.25:
            return
        self.last = now
        low, high = PLACES[self.key]
        rate = speed if speed is not None else done / max(1e-6, now - self.started)
        self.emit({"type": "progress", "done": done, "total": total, "fps": round(rate, 2),
                   "unit": "bytes" if self.key in ("stage_upload", "stage_download") else "frames",
                   "eta": round((total - done) / rate, 1) if rate > 0 else None,
                   "overall": round(low + (high - low) * (done / total if total else 0), 4)})

    def waiting(self, status, seconds: float) -> None:
        if status.done is not None and status.total and status.state == "running":
            self.progress(status.done, status.total, status.fps)
        else:
            self.note(f"note_cloud_{status.state}", minutes=int(seconds // 60))


def _check_space(work: Path, video: VideoRequest) -> None:
    """Before anything is sent: room for the clip, the returned video and the lossless matte."""
    work.mkdir(parents=True, exist_ok=True)
    pixels = video.frames * video.width * video.height
    need, free = pixels * 0.16 + 1e9, shutil.disk_usage(work).free
    if free < need:
        raise ProviderError("err_cloud_disk", need=f"{need / 1e9:.1f}", free=f"{free / 1e9:.1f}")


__all__ = ["ProviderService", "ProviderError", "CredentialError", "StoreError", "CloudCancelled", "CloudPaused"]
