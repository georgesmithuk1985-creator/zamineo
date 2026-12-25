"""Connects the window with providers/service.py: network calls stay off the GUI thread, results come back as signals.

A cloud job has two halves. The half in this file sends the clip and stores the returned matte exactly like a matte of
the local engine. Then a normal local job ("preview" or "full" with alpha_ready) builds the picture from it."""
from __future__ import annotations

import logging
import shutil
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal, Slot

from ..core.chunks import OLD_SEG, SEG, AlphaStore, save_state
from ..core.store import StoreError
from ..providers.base import CloudCancelled, CloudPaused, ProviderError
from ..providers.credentials import CredentialError
from ..providers.service import ProviderService

log = logging.getLogger("printivo.cloud")
USER_ERRORS = (ProviderError, StoreError, CredentialError)


class CloudBridge(QObject):
    _event = Signal(object)

    def __init__(self, controller, service: ProviderService | None = None):
        super().__init__(controller)
        self.c = controller
        self._closing, self._stop = threading.Event(), threading.Event()
        self.service = service or ProviderService(controller.store, sleep=self._closing.wait)
        self._event.connect(self._on_event, Qt.ConnectionType.QueuedConnection)
        self._thread: threading.Thread | None = None
        self.job_id = self.project_id = ""
        self._asking = False                                 # a price question is on its way
        self._asked: dict = {}                               # what the open price dialog is about
        self._run_tokens: dict[int, str] = {}                # approvals of this session, never written to disk
        self._drawing = 0

    @property
    def language(self) -> str:
        return self.c._v["language"]

    @property
    def busy(self) -> bool:
        return self._thread is not None

    # --- lists for the window -----------------------------------------------------------------------------------
    def refresh(self) -> None:
        self.c._set("providers", self.service.providers_view(self.language), self.c.providersChanged)
        self._refresh_budget()

    def _refresh_budget(self) -> None:
        waiting = {j["params"].get("usage") for j in self.c.store.list_jobs() if j["kind"] == "cloud"}
        self.service.release_orphans(waiting)
        self.c._set("budget", self.service.budget_view(self.language), self.c.budgetChanged)

    def engines(self) -> list[dict]:
        return self.service.engines_view(self.language)

    def engine_name(self, key: str) -> str:
        return next((e["name"] for e in self.engines() if e["key"] == key), key)

    # --- keys and limit -----------------------------------------------------------------------------------------
    def _change(self, action, ok: str = "") -> None:
        try:
            action()
        except USER_ERRORS as exc:
            self.c._error(exc)
        else:
            if ok:
                self.c._say("success", ok)
        self.refresh()
        self.c._refresh_engines()

    def save_key(self, provider: str, key: str) -> None:
        self._change(lambda: self.service.save_key(provider, key), "ok_key_saved")

    def remove_key(self, provider: str) -> None:
        self._change(lambda: self.service.remove_key(provider), "ok_key_removed")

    def set_url(self, provider: str, url: str) -> None:
        self._change(lambda: self.service.set_url(provider, url))

    def set_limit(self, limit: float) -> None:
        self._change(lambda: self.service.set_budget(limit))

    def test(self, provider: str) -> None:
        def work():
            result = self.service.test(provider, self.language)
            if result["ok"]:
                self.service.refresh_costs()
            return result

        def done(result, error):
            if error is None:
                self.c.toast.emit("success" if result["ok"] else "error", result["text"])
            self.refresh()
        self.c._run(work, done)

    # --- price and approval -------------------------------------------------------------------------------------
    def request_quote(self, project: dict, kind: str, start: int, count: int) -> None:
        """Ask for the price of one piece. The answer opens the dialog (cloudQuote), nothing is sent yet."""
        pid, engine = project["id"], project["engine"]
        if not project["background_id"]:
            return self.c._say("warning", "err_studio_missing")
        if any(j["project"] == pid and j["kind"] in ("cloud", kind) for j in self.c.store.list_jobs()):
            return self.c._say("warning", "err_busy")
        height = project["processing_height"] or self.c.setting("processing_height")
        self._ask(lambda: self.service.request_quote(engine, self.service.video_request(pid, height, start, count), self.language),
                  dict(pid=pid, engine=engine, target=kind, start=start, count=count))

    def background_quote(self, prompt: str) -> None:
        self._ask(lambda: self.service.background_quote(prompt, self.language), {})

    def _ask(self, work, about: dict) -> None:
        if self._asking:
            return
        self._asking = True

        def done(quote, error):
            self._asking = False
            if error is not None:
                return
            self.decline()                                       # an older question that is still open
            if quote["resume_id"]:                               # already sent and paid for: only fetch it
                self.c._say("info", "note_already_sent")
                return self._enqueue(quote["resume_id"], about)
            for warning in quote["warnings"]:
                self.c.toast.emit("warning", warning)
            self._asked = {**about, "token": quote["token"]}
            self.c._set("cloudQuote", quote, self.c.quoteChanged)
        self.c._run(work, done)

    def _close_question(self) -> dict:
        asked, self._asked = self._asked, {}
        if self.c._v["cloudQuote"]:
            self.c._set("cloudQuote", {}, self.c.quoteChanged)
        return asked

    def approve(self, token: str, upload: bool, cost: bool) -> None:
        asked = self._close_question()
        try:
            if not token or asked.get("token") != token:
                raise ProviderError("err_not_approved", "not the open question")
            run_token = self.service.approve(token, upload, cost)
        except USER_ERRORS as exc:
            self._drop(asked.get("token", ""))
            return self.c._error(exc)
        usage = int(run_token.partition(".")[0])
        if "pid" in asked:
            self._run_tokens[usage] = run_token
            self._enqueue(usage, asked)
        else:
            self._draw(run_token)
        self._refresh_budget()

    def decline(self) -> None:
        self._drop(self._close_question().get("token", ""))

    def _drop(self, token: str) -> None:
        try:
            self.service.decline(token)
        except USER_ERRORS as exc:                               # already gone from the ledger
            log.info("decline: %s", exc)

    def _enqueue(self, usage: int, about: dict) -> None:
        self.c._enqueue("cloud", dict(usage=usage, **{k: about[k] for k in ("engine", "target", "start", "count")}), about["pid"])

    # --- background picture -------------------------------------------------------------------------------------
    def _draw(self, run_token: str) -> None:
        self._drawing += 1
        self.c._say("info", "note_picture_started")

        def done(background, error):
            self._drawing -= 1
            self._refresh_budget()
            if error is None:
                self.c._refresh_library()
                self.c._say("success", "ok_backgrounds", n=1)
                if self.c.pid and self.c._v["page"] == "processing" and self.c._v["step"] == 2:
                    self.c.selectBackground(background["id"])
        self.c._run(lambda: self.service.generate_background(run_token, language=self.language), done)

    # --- the job ------------------------------------------------------------------------------------------------
    def start(self, job: dict, project: dict) -> None:
        c, folder = self.c, self.c.store.project_folder(project["id"], create=True)
        self.job_id, self.project_id, self._stop = job["id"], project["id"], threading.Event()
        c._job_view = dict(active=True, id=job["id"], kind="cloud", project_id=project["id"], project_name=project["name"],
                           progress=0.0, done=0, total=0, fps=0.0, paused=False, pausing=False, can_pause=False, error_text="")
        c._job_words, c._job_fault = dict(title=("kind_cloud", {}), stage_text=("stage_cloud", {})), None
        c._update_job()
        self._thread = threading.Thread(target=self._work, args=(job, project, folder), name="cloud", daemon=True)
        self._thread.start()
        c._refresh_queue()
        c._refresh_projects()

    def cancel(self) -> None:
        if self.busy and not self._stop.is_set():
            self._stop.set()
            self.c._update_job(dict(stage_text=("stage_cloud_cancel", {})))

    def _cancelled(self) -> bool:
        if self._closing.is_set():
            raise CloudPaused
        return self._stop.is_set()

    def _work(self, job: dict, project: dict, folder: Path) -> None:
        """Runs in its own thread. Only signals go back to the window."""
        try:
            result = self._fetch(job["params"], project, folder)
            self._event.emit({"type": "done", "result": result})
        except CloudPaused:
            log.info("job %s waits for the next start", job["id"])
        except CloudCancelled:
            self._event.emit({"type": "cancelled"})
        except USER_ERRORS as exc:
            log.error("cloud job %s: %s %s", job["id"], exc.key, getattr(exc, "detail", ""))
            self._event.emit({"type": "error", "key": exc.key, "params": exc.params})
        except Exception as exc:
            log.exception("cloud job %s", job["id"])
            self._event.emit({"type": "error", "key": "err_cloud_unexpected", "params": {"reason": type(exc).__name__}})

    def _fetch(self, params: dict, project: dict, folder: Path) -> dict:
        usage, service = params["usage"], self.service
        staged = folder / f"cloud_matte_{usage}"
        result = service.stored_result(usage)                    # complete before the app was closed
        if result is None:
            token = self._run_tokens.pop(usage, None) or service.resume_token(usage)
            result = service.run_matting(token, folder, staged, self._event.emit, self._cancelled)
        install_matte(folder / params["target"] / "alpha", staged, result, params["engine"], project["source_path"])
        return result

    @Slot(object)
    def _on_event(self, d: dict) -> None:
        c, kind = self.c, d["type"]
        if not self.busy or self._closing.is_set():
            return
        if kind == "stage":
            if not self._stop.is_set():
                c._update_job(dict(stage_text=(d["key"], {}), detail=None, eta_text=None), done=0, total=0, fps=0.0)
            if d["key"] in ("stage_cloud", "stage_download"):
                self._refresh_budget()
        elif kind == "progress":
            eta = d["eta"] if d["eta"] is not None else ("eta_measuring", {})
            if d["unit"] == "bytes":
                c._update_job(dict(eta_text=eta, detail=("size_of", dict(a=c.size(d["done"]), b=c.size(d["total"])))), progress=d["overall"])
            else:
                c._update_job(dict(eta_text=eta), progress=d["overall"], done=d["done"], total=d["total"], fps=d["fps"])
        elif kind == "note":
            c._update_job(dict(detail=(d["key"], d["detail"])))
        elif kind == "cancelled":
            self._end("cancelled")
        elif kind == "error":
            c._job_fault = (d["key"], d["params"])
            self._end("failed")
        elif kind == "done":
            self._received(d["result"])

    def _received(self, result: dict) -> None:
        """The matte is in place; the second half is a normal local job that comes before all others."""
        c = self.c
        try:
            job = c.store.update_job(self.job_id, result=result)
            project, p = c.store.get_project(self.project_id), job["params"]
            if project["processing_height"] != result["height"]:          # changed meanwhile; the bought matte has a fixed size
                c.store.update_project(project["id"], processing_height=result["height"])
                c._say("info", "note_quality_kept", height=result["height"])
            for note in result["notes"]:
                c._say("info", note["key"], **note["params"])
            c._save_look()
            extra = dict(start=p["start"], count=p["count"]) if p["target"] == "preview" else {}
            c.store.add_job(project["id"], p["target"], dict(engine=p["engine"], alpha_ready=True, **extra), first=True)
        except StoreError as exc:                                         # the project was deleted meanwhile
            log.warning("cloud result without a project: %s", exc)
        self._end("done")

    def _end(self, outcome: str) -> None:
        c, job, self._thread, self.project_id = self.c, self.job_id, None, ""
        self.job_id = ""
        try:
            c.store.get_job(job)
        except StoreError:                                                # deleted together with its project
            c._job_view, c._job_fault = {"active": False}, None
            c._refresh_job()
            c._refresh_queue()
            c._next_job()
        else:
            c._worker_ended(job, outcome)
        self._refresh_budget()

    def shutdown(self) -> None:
        """The clip or the result may be on its way. The job goes back into the queue and continues at the next start."""
        self._closing.set()
        self.decline()
        if self._drawing:                                                 # paid for and cannot be fetched again
            self.c.pool.waitForDone(20_000)
        if self._thread is not None:
            self._thread.join(8)
            job, self._thread = self.job_id, None
            try:
                self.c.store.update_job(job, status="queued")
            except StoreError as exc:
                log.info("shutdown: %s", exc)


def install_matte(target: Path, staged: Path, result: dict, engine: str, source: str) -> None:
    """Move the received pieces to the place and form of a local matte. May be repeated after a crash at any point."""
    from ..core.worker import fingerprint
    from ..media.probe import probe
    from ..media.video_io import bars_above
    seg, old = max((s["frames"] for s in result["segments"][:1]), default=SEG), AlphaStore(target)
    if old.meta and int(old.meta.get("seg", OLD_SEG)) != seg:             # an older matte in pieces of another length: nothing of it may stay
        (target / "meta.json").unlink()
    store = AlphaStore.create(target, source=fingerprint(source), engine=engine, width=result["width"], height=result["height"],
                              first=result["first_frame"], count=result["frames"], options={}, seg=seg, **({"bottom": True} if bars_above(probe(source)) else {}))
    pieces = [staged / s["file"] for s in result["segments"]]
    if pieces and pieces[0].exists():                                     # a new matte: repairs of an older one do not fit
        for old in [*target.glob("patch_*"), *target.glob("state_*"), *target.glob("smooth_*"), *target.glob("looked_*")]:
            old.unlink()
    for i, piece in enumerate(pieces):
        if piece.exists():
            piece.replace(store.seg(i))
        if store.seg(i).exists() and not store.state(i).exists():
            save_state(store.state(i), engine={})
    if not store.complete:
        raise ProviderError("err_result_gone", f"{store.finished_segments} of {len(pieces)} pieces")
    shutil.rmtree(staged, ignore_errors=True)
