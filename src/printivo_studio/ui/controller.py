"""The only Python object the QML interface sees (context property `app`). Contract: docs/en/ARCHITECTURE.md."""
from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import subprocess
import time
import zipfile
from fractions import Fraction
from pathlib import Path

from PySide6.QtCore import Property, QObject, QRunnable, QThreadPool, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from .. import __version__
from ..core import paths
from ..core.chunks import AlphaStore
from ..core.store import Store, StoreError
from ..engines.registry import ENGINES, missing_files
from ..media.probe import NO_WINDOW, VideoInfo, probe
from ..media.video_io import conformed_count, fit_size, read_frames, useful_height
from ..pipeline.renderer import LIMITS, Look
from .maker import LINKS, MAKER
from .messages import digits, merge
from .quick import QuickStore
from .runner import JobRunner, StillRunner, clean_stills

log = logging.getLogger("printivo.ui")
SPEEDS = "speed_102"                                        # measured seconds per picture; a new name because 1.0.2 is much faster
PRESETS = {"fast": 720, "balanced": 1080, "best": 2160}
DEFAULTS = dict(language="en", default_engine="rvm_resnet50", processing_height=1080, low_priority=False, preview_seconds=10,
                auto_qc=True, confirm_delete=True, pro_mode=False, export_folder="", theme="zamineo")
THEMES = ("zamineo", "ember", "ocean", "emerald", "ruby", "gold", "graphite", "daylight", "paper")          # palettes of qml/theme/Theme.qml
# Seconds per picture on the computer this program was made on (Ryzen 7 6800H, built-in Radeon 680M). They only fill the time
# display until this computer has measured its own speed; docs/en/HARDWARE.md says how they were measured.
FIRST_GUESS = {"rvm_resnet50:720": 0.2, "rvm_resnet50:1080": 0.24, "rvm_resnet50:2160": 0.75, "rvm_hair:720": 1.3, "rvm_hair:1080": 1.9, "rvm_hair:2160": 3.1,
               "export:2160": 0.19}
SLOW_JOB, SLOW_ENGINE = 2 * 3600, 600                        # seconds from which the program says so before the start
STUDIO_ADJUST = {"scale": "bg_scale", "x": "bg_x", "y": "bg_y", "blur": "bg_blur"}


def local(url: str) -> str:
    u = QUrl(url)
    return os.path.normpath(u.toLocalFile() if u.isLocalFile() else url)


_CPU: dict = {}


def cpu_of_others() -> int:
    """Percent of the processor that other programs used since the last call, in steps of 10. Our own window and its helpers do not count."""
    import psutil
    me = psutil.Process()
    own = 0.0
    for p in (me, *me.children(recursive=True)):
        try:
            t = p.cpu_times()
            own += max(0.0, t.user + t.system - _CPU.get(p.pid, 0.0 if "all" in _CPU else t.user + t.system))
            _CPU[p.pid] = t.user + t.system
        except psutil.Error:
            _CPU.pop(p.pid, None)
    total = psutil.cpu_times()
    busy = total.user + total.system                                     # Windows counts interrupts in the system time already
    now = busy + total.idle
    last, _CPU["all"] = _CPU.get("all"), (busy, now)
    if last is None or now - last[1] < 1:
        return 0
    return max(0, min(100, round((busy - last[0] - own) / (now - last[1]) * 10) * 10))


def make_poster(pack: Path, out: Path) -> None:
    """The middle tile of a comparison video (original, result, matte below each other), a third of the way in."""
    import cv2
    info = probe(str(pack))
    w, h = info.width, info.height
    frame = next(read_frames(info, w, h, conformed_count(info) // 3, 1), None)
    if frame is None:
        raise ValueError("no picture in the comparison video")
    tile = frame[h // 3:2 * (h // 3)]
    part = out.with_suffix(".part")
    cv2.imencode(".jpg", tile[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 92])[1].tofile(str(part))
    part.replace(out)


def copy_text(text: str) -> None:
    QGuiApplication.clipboard().setText(text)


def file_url(path) -> str:
    return QUrl.fromLocalFile(str(path)).toString() if path else ""


class _Task(QRunnable):
    def __init__(self, work, signal):
        super().__init__()
        self.work, self.signal = work, signal

    def run(self):
        value = error = None
        try:
            value = self.work[0]()
        except Exception as exc:
            error = exc
            if not isinstance(exc, StoreError):
                log.exception("background task failed")
        try:
            self.signal.emit(self.work[1], value, error)
        except RuntimeError:                                 # the window was closed meanwhile
            log.info("result arrived after closing")


def _p(kind, name, signal):
    return Property(kind, lambda self: self._v[name], notify=signal)


class Controller(QObject):
    textsChanged = Signal()
    navigationChanged = Signal()
    systemChanged = Signal()
    projectsChanged = Signal()
    projectChanged = Signal()
    libraryChanged = Signal()
    enginesChanged = Signal()
    jobChanged = Signal()
    queueChanged = Signal()
    issuesChanged = Signal()
    correctionsChanged = Signal()
    exportsChanged = Signal()
    providersChanged = Signal()
    budgetChanged = Signal()
    quoteChanged = Signal()
    stillChanged = Signal()
    settingsChanged = Signal()
    toast = Signal(str, str)
    live = Property(QObject, lambda self: self._live, constant=True)
    maker = Property("QVariantMap", lambda self: MAKER, constant=True)
    _task_done = Signal(object, object, object)
    _poster_done = Signal(object, object, object)

    S = _p("QVariantMap", "S", textsChanged)
    language = _p(str, "language", textsChanged)
    rtl = _p(bool, "rtl", textsChanged)
    proMode = _p(bool, "proMode", settingsChanged)
    page = _p(str, "page", navigationChanged)
    step = _p(int, "step", navigationChanged)
    system = _p("QVariantMap", "system", systemChanged)
    projects = _p("QVariantList", "projects", projectsChanged)
    project = _p("QVariantMap", "project", projectChanged)
    categories = _p("QVariantList", "categories", libraryChanged)
    backgrounds = _p("QVariantList", "backgrounds", libraryChanged)
    engines = _p("QVariantList", "engines", enginesChanged)
    qualityPresets = _p("QVariantList", "qualityPresets", enginesChanged)
    job = _p("QVariantMap", "job", jobChanged)
    queue = _p("QVariantList", "queue", queueChanged)
    issues = _p("QVariantList", "issues", issuesChanged)
    corrections = _p("QVariantList", "corrections", correctionsChanged)
    exportsList = _p("QVariantList", "exportsList", exportsChanged)
    providers = _p("QVariantList", "providers", providersChanged)
    budget = _p("QVariantMap", "budget", budgetChanged)
    cloudQuote = _p("QVariantMap", "cloudQuote", quoteChanged)
    stillUrl = _p(str, "stillUrl", stillChanged)
    settings = _p("QVariantMap", "settings", settingsChanged)

    def __init__(self, store: Store | None = None, ui_texts: dict | None = None, parent=None):
        super().__init__(parent)
        self.store = store or QuickStore()
        self.ui_texts = ui_texts or {"fa": {}, "en": {}}
        self.models = paths.models_dir()
        if "english_first" not in self.store.all_settings():       # up to 1.1 every library began in Persian; now English comes first, once, and the choice made after that stays
            self.store.set_setting("language", "en")
            self.store.set_setting("english_first", True)
        s = {**DEFAULTS, **self.store.all_settings()}
        lang = s["language"]
        self._v = dict(S={}, language=lang, rtl=lang == "fa", proMode=bool(s["pro_mode"]), page="home", step=1, system={}, projects=[], project={},
                       categories=[], backgrounds=[], engines=[], qualityPresets=[], job={"active": False}, queue=[], issues=[], corrections=[],
                       exportsList=[], providers=[], budget={}, cloudQuote={}, stillUrl="", settings={})
        self.pid = ""
        self.gpu = ""
        self.frame = 0                                       # frame of the live view
        self.light_angle = 0.0
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self._correcting, self._waiting_export = set(), None
        self._task_done.connect(self._finish_task)
        self._poster_done.connect(self._finish_poster)
        self._posters: set[Path] = set()                                 # pictures of results that are being made or could not be made
        self._job_view, self._job_words = {"active": False}, {}
        self.runner = JobRunner(self)
        self.runner.message.connect(self._worker_message)
        self.runner.ended.connect(self._worker_ended)
        self._hold, self._stopped = False, ""                # a pause for the next job; the job that the user stopped
        cache = paths.data_root() / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        clean_stills(cache)
        self.stills = StillRunner(cache, paths.logs_dir(), self)
        self.stills.ready.connect(self._still_ready)
        self.stills.failed.connect(self._still_failed)
        self.look_timer = QTimer(self, interval=350, singleShot=True)
        self.look_timer.timeout.connect(self._save_look)
        self.pending_look: dict | None = None
        self.system_timer = QTimer(self, interval=5000)
        self.system_timer.timeout.connect(self._measure_later)
        self.measured: tuple | None = None                   # memory, room on the drive, graphics card
        from .cloud import CloudBridge
        self.cloud = CloudBridge(self)
        from .live import LiveBridge
        self._live = LiveBridge(self)
        self._load_texts()
        self._add_samples()
        self._refresh_all()
        self.system_timer.start()
        self._run(self._find_gpu, self._gpu_found)
        waiting = self.store.requeue_interrupted_jobs()
        if waiting:
            QTimer.singleShot(1500, lambda: self._say("info", "info_resumed_many" if waiting > 1 else "info_resumed"))
        QTimer.singleShot(2500, self._next_job)

    def _add_samples(self) -> None:
        folder = paths.assets_dir() / "backgrounds"
        index = folder / "index.json"
        for i in json.loads(index.read_text("utf-8")) if index.exists() else []:
            try:
                self.store.register_builtin_background(i["id"], folder / i["file"], i["category"], i["en"], i["fa"], i["license"])
            except Exception:
                log.exception("sample studio %s", i["id"])

    # --- small helpers ------------------------------------------------------------------------------------------
    def _set(self, name: str, value, signal) -> None:
        self._v[name] = value
        signal.emit()

    def t(self, key: str, **params) -> str:
        text = self._v["S"].get(key, key)
        try:
            text = text.format(**params) if params else text
        except (KeyError, IndexError):
            pass
        return self.n(text) if params else text

    def n(self, text) -> str:
        return digits(str(text), self._v["language"])

    def _say(self, kind: str, key: str, **params) -> None:
        self.toast.emit(kind, self.t(key, **params))

    def _error(self, exc: Exception) -> None:
        key = getattr(exc, "key", None)
        if key:
            self._say("error", key, **getattr(exc, "params", {}))
        else:
            self._say("error", "err_unexpected")

    def _run(self, work, then=None) -> None:
        self.pool.start(_Task((work, then), self._task_done))

    @Slot(object, object, object)
    def _finish_task(self, then, value, error) -> None:
        if error is not None:
            self._error(error)
        if then is None:
            return
        try:
            then(value, error) if then.__code__.co_argcount - (1 if hasattr(then, "__self__") else 0) == 2 else (then(value) if error is None else None)
        except StoreError as exc:
            if exc.key != "err_not_found":
                raise
            log.info("result dropped, its entry was removed meanwhile: %s", exc)

    def duration(self, seconds: float) -> str:
        s = int(round(seconds or 0))
        return self.n(f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}")

    def span(self, seconds: float) -> str:
        m = int(round(seconds / 60))
        return self.t("eta_s") if m < 1 else self.t("eta_m", m=m) if m < 60 else self.t("eta_h", h=m // 60, m=m % 60)

    def about(self, seconds: float, measured) -> str:
        """An estimate in words. Below a minute without "about": it would read "about less than a minute"."""
        t = self.span(seconds)
        return self.t(("est_about" if measured else "est_first") if round(seconds / 60) >= 1 else "est_same" if measured else "est_same_first", t=t)

    def size(self, n: float) -> str:
        return self.n(f"{n / 1e9:.1f}") + " " + self.t("gb") if n > 9e8 else self.n(f"{n / 1e6:.0f}") + " " + self.t("mb")

    def when(self, t: float) -> str:
        return self.n(time.strftime("%Y-%m-%d %H:%M", time.localtime(t)))

    def setting(self, key: str):
        return self.store.get_setting(key, DEFAULTS.get(key))

    # --- texts, system, settings --------------------------------------------------------------------------------
    def _load_texts(self) -> None:
        from ..media.verify import TEXTS as CHECKS
        from ..pipeline.quality import TEXTS as ISSUES
        from ..providers.messages import MESSAGES
        lang = self._v["language"]
        self._v["S"] = merge(lang, {**CHECKS, **ISSUES, **MESSAGES}, self.ui_texts[lang])
        self._v["rtl"] = lang == "fa"
        self.textsChanged.emit()

    def _refresh_all(self) -> None:
        self._refresh_settings()
        self._refresh_engines()
        self._refresh_system()
        self._refresh_library()
        self._refresh_projects()
        self._refresh_project()
        self._refresh_exports()
        self._refresh_queue()
        self._refresh_job()
        self.cloud.refresh()

    def _refresh_settings(self) -> None:
        d = {k: self.setting(k) for k in DEFAULTS}
        if d["export_folder"] and not Path(d["export_folder"]).is_dir():             # an unplugged drive: use the normal folder
            d["export_folder"] = ""
        d["data_root"] = str(paths.data_root())
        self._set("settings", d, self.settingsChanged)

    @staticmethod
    def _find_gpu() -> str:
        """Name of the graphics card with the most memory, from the driver entries of Windows."""
        import winreg
        cards, base = [], r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        for i in range(16):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{base}\\{i:04d}") as k:
                    name = winreg.QueryValueEx(k, "DriverDesc")[0]
                    try:
                        memory = int(winreg.QueryValueEx(k, "HardwareInformation.qwMemorySize")[0])
                    except (OSError, TypeError, ValueError):
                        memory = 0
                    cards.append((memory, name))
            except OSError:
                continue
        return max(cards)[1] if cards else ""

    def _gpu_found(self, name: str) -> None:
        self.gpu = name
        self._refresh_system()

    @staticmethod
    def _measure() -> tuple:
        import onnxruntime as ort
        import psutil
        try:
            disk = shutil.disk_usage(paths.data_root()).free / 1e9
        except OSError:
            disk = 0.0
        others = cpu_of_others()
        return psutil.virtual_memory().available / 1e9, disk, any(p in ort.get_available_providers() for p in ("DmlExecutionProvider", "CUDAExecutionProvider")), others

    def _measure_later(self) -> None:
        """A drive that wakes up or is busy can take seconds to answer: never on the thread of the window."""
        def done(values):
            self.measured = values
            self._refresh_system()
        self._run(self._measure, done)

    def _refresh_system(self) -> None:
        self.measured = self.measured or self._measure()
        (ram, disk, gpu, others), root = self.measured, paths.data_root()
        warnings = []
        if ram < 2:
            warnings.append(self.t("warn_low_ram", gb=f"{ram:.1f}"))
        if disk < 20:
            warnings.append(self.t("warn_low_disk", gb=f"{disk:.0f}"))
        d = dict(gpu=self.gpu, device=self.t("dev_gpu" if gpu else "dev_cpu"), device_note=self.gpu or platform.processor(), ram_free_gb=round(ram, 1), others_busy=others,
                 disk_free_gb=round(disk), data_root=str(root), version=__version__, warnings=warnings,
                 engine_name=self._engine_name(self.setting("default_engine")))
        if d != self._v["system"]:
            self._set("system", d, self.systemChanged)

    def _engine_name(self, key: str) -> str:
        spec = ENGINES.get(key)
        return spec.name[self._v["language"]] if spec else self.cloud.engine_name(key)

    def _refresh_engines(self) -> None:
        lang, out = self._v["language"], []
        for spec in ENGINES.values():
            missing = missing_files(spec, self.models)
            out.append(dict(key=spec.key, name=spec.name[lang], description=spec.description[lang], license=spec.license, where="local", available=not missing,
                            reason=self.t("err_model_missing") if missing else "", recommended=spec.recommended, temporal=spec.temporal))
        out += self.cloud.engines()
        self._v["engines"] = out
        self._v["qualityPresets"] = [dict(key=k, name=self.t("preset_" + k), description=self.t(f"preset_{k}_d")) for k in PRESETS]
        self.enginesChanged.emit()

    @Slot(str)
    def setLanguage(self, language: str) -> None:
        if language in ("fa", "en") and language != self._v["language"]:
            self.store.set_setting("language", language)
            self._v["language"] = language
            self._load_texts()
            self._refresh_all()

    @Slot(bool)
    def setProMode(self, on: bool) -> None:
        self.store.set_setting("pro_mode", bool(on))
        self._set("proMode", bool(on), self.settingsChanged)
        if on:
            self._request_still()
        else:
            self.stills.stop()

    @Slot(str)
    def go(self, page: str) -> None:
        if page in ("home", "projects", "library", "processing", "live", "exports", "settings", "about"):
            self._set("page", page, self.navigationChanged)

    @Slot(int)
    def goStep(self, step: int) -> None:
        if not 1 <= step <= 5 or (step > 1 and not self.pid):
            return
        self._v["page"] = "processing"
        self._set("step", step, self.navigationChanged)
        if step in (2, 3, 4, 5):
            self._request_still()

    @Slot(str, "QVariant")
    def setSetting(self, key: str, value) -> None:
        if key not in DEFAULTS:
            return
        kind = type(DEFAULTS[key])
        value = kind(value)
        if key == "default_engine" and not any(e["key"] == value and e["where"] == "local" for e in self._v["engines"]):
            return
        if key == "processing_height" and value not in PRESETS.values():
            return
        if key == "preview_seconds":
            value = min(60, max(3, value))
        if key == "export_folder" and value and not Path(value).is_dir():
            return self._say("error", "err_folder")
        if key == "theme" and value not in THEMES:
            return
        if key == "language":
            return self.setLanguage(value)
        if key == "pro_mode":
            return self.setProMode(value)
        self.store.set_setting(key, value)
        self._refresh_settings()
        self._refresh_system()

    @Slot(str)
    def chooseDataRoot(self, url: str) -> None:
        try:
            paths.set_data_root(local(url))
            self._say("success", "ok_data_root")
            self._refresh_settings()
        except Exception as exc:
            log.warning("data folder: %s", exc)
            self._error(exc) if hasattr(exc, "key") else self._say("error", "err_folder")

    @Slot()
    def saveDiagnostics(self) -> None:
        def work():
            from ..providers.credentials import redact
            out = paths.exports_dir() / f"Zamineo_diagnostics_{time.strftime('%Y%m%d_%H%M%S')}.zip"
            facts = dict(version=__version__, windows=platform.platform(), cpu=platform.processor(), gpu=self.gpu, system=self._v["system"], engines=self._v["engines"])
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("system.json", redact(json.dumps(facts, ensure_ascii=False, indent=1)))
                for f in paths.logs_dir().glob("*.log*"):
                    z.writestr(f"logs/{f.name}", redact(f.read_text("utf-8", "replace")))
            return out

        def done(out):
            self._say("success", "ok_diagnostics", path=out.name)
            self.revealPath(str(out))
        self._run(work, done)

    # --- projects -----------------------------------------------------------------------------------------------
    def _info(self, p: dict) -> dict:
        i = p["info"]
        if not i:
            return {}
        parts = [f"{i['width']}×{i['height']}", f"{i['fps_text']} {self.t('f_fps')}"]
        parts += [self.t(k) for k, on in (("f_hdr", i["hdr"]), ("f_dv", i["dolby_vision"]), ("f_vfr", i["vfr"]), ("f_no_audio", not i["audio"])) if on]
        parts.append(self.duration(i["duration"]))
        return {**i, "duration_text": self.duration(i["duration"]), "summary": self.n("  ·  ".join(parts)),
                "note": self.t("f_spatial") if i.get("skipped_audio") else ""}

    def _refresh_projects(self) -> None:
        out = []
        for p in self.store.list_projects():
            i = p["info"]
            thumb = self.store.project_folder(p["id"]) / "thumb.jpg"
            status = p["status"]
            out.append(dict(id=p["id"], name=p["name"], thumb=file_url(thumb) if thumb.exists() else "", created_text=self.when(p["created"]),
                            duration_text=self.duration(i.get("duration", 0)), status=status, status_text=self.t("status_" + status),
                            resolution=self.n(f"{i['width']}×{i['height']}") if i else ""))
        self._set("projects", out, self.projectsChanged)

    def _current(self) -> dict | None:
        try:
            return self.store.get_project(self.pid) if self.pid else None
        except StoreError:
            self.pid = ""
            return None

    def _refresh_project(self) -> None:
        p = self._current()
        if p is None:
            self._v["issues"], self._v["corrections"] = [], []
            self._set("project", {}, self.projectChanged)
            self.issuesChanged.emit()
            self.correctionsChanged.emit()
            return
        folder, info = self.store.project_folder(p["id"]), self._info(p)
        look = Look.from_dict(self.pending_look or p["look"]).to_dict()
        pack = p["pack"] or {}
        pack_ok = bool(pack.get("path")) and Path(pack["path"]).exists()
        bg = self._background(p["background_id"])
        proxy = folder / "proxy.mp4"
        issues = self.store.list_issues(p["id"]) if pack_ok else []
        alpha = AlphaStore(folder / "full" / "alpha")
        checked = p["qc"].get("checked", 0)
        open_n = sum(i["status"] == "open" for i in issues)
        height = p["processing_height"] or self.setting("processing_height")
        used = useful_height(info["width"], info["height"], height) if info else height
        repaired = p["qc"].get("repaired", 0)
        summary = (self.t("qc_summary", n=checked, m=open_n) if open_n else self.t("qc_clean", n=checked)) if checked and pack_ok else ""
        qc = dict(checked_frames=checked, flagged=open_n, summary=summary + (" " + self.t("qc_repaired", n=repaired) if summary and repaired else ""))
        d = dict(id=p["id"], name=p["name"], source_path=p["source_path"], source_missing=not Path(p["source_path"]).exists(),
                 thumb=file_url(folder / "thumb.jpg") if (folder / "thumb.jpg").exists() else "", proxy_url=file_url(proxy if proxy.exists() else p["source_path"]), has_proxy=proxy.exists(),
                 pack_url=file_url(pack["path"]) if pack_ok else "", pack_is_preview=pack.get("kind") == "preview", pack_start_frame=pack.get("start", 0),
                 pack_frames=pack.get("frames", 0), pack_stale=pack_ok and pack.get("recipe") != self._recipe(p, look), poster=self._poster(p, folder) if pack_ok else "", recipe=self._recipe(p, look),
                 has_alpha=pack_ok, full_alpha=bool(p["full_alpha"] and alpha.complete and alpha.height in (height, used)
                                                    and alpha.meta.get("engine") == (p["engine"] or self.setting("default_engine"))), status=p["status"], info=info, background_id=p["background_id"] or "",
                 background_url=bg["url"] if bg else "", look=look, processing_height=height, engine=p["engine"] or self.setting("default_engine"), qc=qc,
                 natural_match=look["color_match"] > 0 or look["relight"] > 0, quality_preset=next((k for k, v in PRESETS.items() if v == height), ""),
                 used_height=used, size_note=self._size_note(info, height, used), estimate=self._estimate(p, used))
        fps = float(Fraction(info["fps"])) if info else 30.0
        self._v["issues"] = [dict(id=i["id"], frame=i["frame"], end_frame=i["end_frame"], time_text=self.duration(i["frame"] / fps), kind=i["kind"],
                                  kind_text=self.t("issue_" + i["kind"]), severity=i["severity"], measured_text=self._measured(i), status=i["status"]) for i in issues]
        self._v["corrections"] = [dict(id=c["id"], frame=c["frame"], end_frame=c["end_frame"], time_text=self.duration(c["frame"] / fps), mode=c["mode"])
                                  for c in self.store.list_corrections(p["id"])]
        self._set("project", d, self.projectChanged)
        self.issuesChanged.emit()
        self.correctionsChanged.emit()

    def _poster(self, p: dict, folder: Path) -> str:
        """One picture of the finished result, taken out of the comparison video in the background: the save page shows what will be saved."""
        pack = Path(p["pack"]["path"])
        out = folder / f"poster_{pack.stem}.jpg"
        if out.exists():
            return file_url(out)
        if out in self._posters:
            return ""
        self._posters.add(out)

        def work() -> bool:
            make_poster(pack, out)
            for old in folder.glob("poster_*.jpg"):
                if old != out:
                    old.unlink(missing_ok=True)
            return True

        def done(value, error) -> None:
            if error is not None:                                        # stays in the list: not tried again and again
                log.warning("picture of the result: %s", error)
                return
            self._posters.discard(out)
            if self.pid == p["id"]:
                self._refresh_project()
        self.pool.start(_Task((work, done), self._poster_done))
        return ""

    @Slot(object, object, object)
    def _finish_poster(self, then, value, error) -> None:
        then(value, error)

    def _measured(self, issue: dict) -> str:
        from ..pipeline.quality import describe
        return self.n(describe(issue, self._v["language"]))

    def _recipe(self, p: dict, look: dict | None = None) -> str:
        """Everything the comparison video depends on; if it differs, the video must be refreshed."""
        corr = [(c["id"]) for c in self.store.list_corrections(p["id"])]
        return json.dumps([Look.from_dict(look or p["look"]).to_dict(), p["background_id"], corr], sort_keys=True)

    @Slot(str)
    def importVideo(self, url: str) -> None:
        path = local(url)

        def work():
            try:
                info = probe(path)
            except Exception as exc:
                raise StoreError("err_not_video", str(exc)) from exc
            p = self.store.create_project(Path(path).stem, path, info=self._facts(info), look=Look().to_dict(), engine=self.setting("default_engine"),
                                          processing_height=self.setting("processing_height"), status="ready")
            return p["id"], info

        def done(result, error):
            reading.clear()
            if error is not None:
                return
            pid, info = result
            self._say("success", "ok_imported")
            self.openProject(pid)
            self.goStep(1)
            self._refresh_projects()
            self._run(lambda: self._first_picture(pid, info), lambda made: made and (self._refresh_projects(), self._refresh_project()))
        reading = [path]
        QTimer.singleShot(500, lambda: reading and self._say("info", "info_reading"))      # only a busy computer needs that long
        self._run(work, done)

    def _first_picture(self, pid: str, info: VideoInfo) -> bool:
        """The small picture of the card. Nobody waits for it: with an HDR film it took 45 s on a completely busy computer."""
        folder = self.store.project_folder(pid)
        try:
            self._thumb(info, folder / "thumb.jpg")
        except Exception:
            if folder.exists():
                raise
            return False                                                     # deleted in the meantime
        return True

    @staticmethod
    def _facts(i: VideoInfo) -> dict:
        from ..core.worker import fingerprint
        fps = i.nominal_fps
        return dict(width=i.width, height=i.height, fps=str(fps), fps_text=f"{float(fps):.2f}".rstrip("0").rstrip("."), duration=i.duration, frames=conformed_count(i),
                    codec=i.codec, hdr=i.is_hdr, dolby_vision=i.dolby_vision, vfr=i.is_vfr, audio=i.audio_codec or "", skipped_audio=i.skipped_audio, fingerprint=fingerprint(i.path))

    @staticmethod
    def _thumb(info: VideoInfo, out: Path) -> None:
        import cv2
        w, h = fit_size(info, 960, 540)
        frame = next(read_frames(info, w, h, conformed_count(info) // 10, 1), None)
        if frame is not None:
            cv2.imencode(".jpg", frame[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tofile(str(out))

    @Slot(str)
    def openProject(self, pid: str) -> None:
        self._save_look()
        self.pid = pid
        self._v["stillUrl"] = ""
        self.stillChanged.emit()
        p = self._current()
        if p is None:
            return
        self.frame = p["preview_start"] or p["info"].get("frames", 0) // 10
        self._refresh_project()
        step = 1 if not p["background_id"] else 3 if not self._v["project"]["pack_url"] else 4
        self.goStep(step)

    @Slot()
    def closeProject(self) -> None:
        self._save_look()
        self.pid = ""
        self.stills.stop()
        self._refresh_project()
        self._v["step"] = 1
        self.go("projects")

    @Slot(str, str)
    def renameProject(self, pid: str, name: str) -> None:
        if name.strip():
            self.store.update_project(pid, name=name.strip())
            self._refresh_projects()
            self._refresh_project()

    @Slot(str)
    def deleteProject(self, pid: str) -> None:
        if (self.runner.busy and self._job_project() == pid) or (self.cloud.busy and self.cloud.project_id == pid):
            return self._say("warning", "err_busy")
        for job in self.store.list_jobs(("queued",)):                    # at once: it must not begin while the folder is deleted
            if job["project"] == pid:
                self.store.remove_job(job["id"])
        self._refresh_queue()
        if pid == self.pid:
            self.pid = ""
            self.stills.stop()
            self._refresh_project()
            self._v["step"] = 1
            if self._v["page"] == "processing":
                self.go("projects")

        def remove():
            self.store.delete_project(pid)

        def done(_):
            self._say("success", "ok_deleted")
            self._refresh_projects()
            self._refresh_queue()
        QTimer.singleShot(400, lambda: self._run(remove, done))          # gives the player time to close the file

    @Slot(str)
    def relinkSource(self, url: str) -> None:
        path, p = local(url), self._current()
        if p is None:
            return

        def work():
            info = probe(path)
            old = p["info"]
            if (info.width, info.height, conformed_count(info)) != (old["width"], old["height"], old["frames"]):
                raise StoreError("err_source_changed")
            self.store.update_project(p["id"], source_path=path)
        self._run(work, lambda _: self._refresh_project())

    @Slot()
    def makeProxy(self) -> None:
        if self.pid and not self._v["project"].get("has_proxy"):
            self._enqueue("proxy", {})

    # --- studio library -----------------------------------------------------------------------------------------
    def _background(self, bid: str | None) -> dict | None:
        return next((b for b in self._v["backgrounds"] if b["id"] == bid), None) if bid else None

    def _refresh_library(self) -> None:
        lang = self._v["language"]
        self._v["categories"] = [dict(id=c["id"], name=c["name"], count=c["count"], builtin=c["builtin"]) for c in self.store.list_categories(lang)]
        self._v["backgrounds"] = [dict(id=b["id"], name=(b["name_fa"] if lang == "fa" and b["name_fa"] else b["name"]), category=b["category"], url=file_url(b["file"]), file=b["file"],
                                       thumb=file_url(b["thumb"]), favorite=b["favorite"], kind=b["kind"], builtin=b["builtin"], width=b["width"], height=b["height"],
                                       scale=b["scale"], x=b["x"], y=b["y"], blur=b["blur"], license=b["license"]) for b in self.store.list_backgrounds()]
        self.libraryChanged.emit()

    @Slot(str)
    def selectBackground(self, bid: str) -> None:
        bg, p = self._background(bid), self._current()
        if bg is None or p is None:
            return
        look = Look.from_dict(self.pending_look or p["look"]).to_dict()
        for a, k in STUDIO_ADJUST.items():                               # the library adjustment is the starting point
            look[k] = bg[a]
        self.pending_look = None
        self.store.update_project(p["id"], background_id=bid, look=look)
        self._refresh_project()
        self._refresh_projects()
        self._request_still()

    @Slot("QVariantList", str)
    def importBackgrounds(self, urls, category: str) -> None:
        files = [local(u.toString() if isinstance(u, QUrl) else str(u)) for u in urls]
        known = {c["id"] for c in self._v["categories"]}
        category = category if category in known else "my"

        def work():
            ids, errors = [], []
            for f in files:
                try:
                    ids.append(self.store.import_background(f, category)["id"])
                except StoreError as exc:
                    errors.append(exc)
            return ids, errors

        def done(result):
            ids, errors = result
            self._refresh_library()
            for exc in errors[:2]:
                self._error(exc)
            if ids:
                self._say("success", "ok_backgrounds", n=len(ids))
                if self.pid and self._v["page"] == "processing" and self._v["step"] == 2:
                    self.selectBackground(ids[-1])
        self._run(work, done)

    def _library(self, action) -> None:
        try:
            action()
        except StoreError as exc:
            self._error(exc)
        self._refresh_library()

    @Slot(str, str)
    def renameBackground(self, bid: str, name: str) -> None:
        self._library(lambda: self.store.update_background(bid, name=name))

    @Slot(str, str)
    def setBackgroundCategory(self, bid: str, category: str) -> None:
        self._library(lambda: self.store.update_background(bid, category=category))

    @Slot(str)
    def toggleFavorite(self, bid: str) -> None:
        bg = self._background(bid)
        if bg:
            self._library(lambda: self.store.update_background(bid, favorite=not bg["favorite"]))

    @Slot(str)
    def removeBackground(self, bid: str) -> None:
        self._library(lambda: self.store.remove_background(bid))
        self._refresh_project()

    @Slot(str)
    def addCategory(self, name: str) -> None:
        self._library(lambda: self.store.add_category(name))

    @Slot(str, float, float, float, float)
    def adjustBackground(self, bid: str, scale: float, x: float, y: float, blur: float) -> None:
        clamp = lambda v, k: min(LIMITS[k][1], max(LIMITS[k][0], float(v)))
        self._library(lambda: self.store.update_background(bid, scale=clamp(scale, "bg_scale"), x=clamp(x, "bg_x"), y=clamp(y, "bg_y"), blur=clamp(blur, "bg_blur")))

    # --- look and live view -------------------------------------------------------------------------------------
    @Slot(str, float)
    def setLook(self, key: str, value: float) -> None:
        p = self._current()
        if p is None or key not in LIMITS:
            return
        self.pending_look = Look.from_dict({**(self.pending_look or p["look"]), key: value}).to_dict()
        self.look_timer.start()
        self._request_still()

    def _save_look(self) -> None:
        self.look_timer.stop()
        if self.pending_look is not None and self.pid:
            self.store.update_project(self.pid, look=self.pending_look)
            self.pending_look = None
            self._refresh_project()

    @Slot()
    def resetLook(self) -> None:
        p = self._current()
        if p:
            look = Look().to_dict()
            bg = self._background(p["background_id"])
            if bg:
                look.update({k: bg[a] for a, k in STUDIO_ADJUST.items()})
            self.pending_look = look
            self._save_look()
            self._request_still()

    @Slot(bool)
    def setNaturalMatch(self, on: bool) -> None:
        p = self._current()
        if p:
            look = Look.from_dict(self.pending_look or p["look"]).to_dict()
            look.update(color_match=0.35 if on else 0.0, relight=0.35 if on else 0.0, light_wrap=0.15 if on else 0.0, relight_angle=round(self.light_angle) if on else 0.0)
            self.pending_look = look
            self._save_look()
            self._request_still()

    @Slot(str)
    def setEngine(self, key: str) -> None:
        engine = next((e for e in self._v["engines"] if e["key"] == key), None)
        if engine and engine["available"] and self.pid:
            self.store.update_project(self.pid, engine=key)
            self._refresh_project()
            self._request_still()

    @Slot(int)
    def setProcessingHeight(self, height: int) -> None:
        if self.pid and height in PRESETS.values():
            self.store.update_project(self.pid, processing_height=height)
            self._refresh_project()
            self._request_still()

    @Slot(str)
    def setQualityPreset(self, key: str) -> None:
        if key in PRESETS:
            self.setProcessingHeight(PRESETS[key])

    @Slot(int)
    def setStillFrame(self, frame: int) -> None:
        self.frame = max(0, int(frame))
        self._request_still()

    def _request_still(self) -> None:
        p = self._current()
        if p is None or not p["background_id"] or self._v["page"] != "processing" or self.runner.busy or not Path(p["source_path"]).exists():
            return
        if self._v["step"] == 5 and not self._v["project"].get("pack_stale"):
            return                                                       # the picture of the result is there already
        if not self._v["proMode"] and self._v["step"] not in (2, 5):
            return
        bg, folder = self._background(p["background_id"]), self.store.project_folder(p["id"])
        engine = p["engine"] if p["engine"] in ENGINES else "rvm_resnet50"
        presenter = folder / "presenter.json"
        self.stills.request(dict(source=p["source_path"], frame=min(self.frame, max(0, p["info"]["frames"] - 1)), engine=engine, models=str(self.models),
                                 alpha_height=min(1080, self._used_height(p)), alpha_dirs=[str(folder / "full" / "alpha"), str(folder / "preview" / "alpha")],
                                 alpha_version=len(p["pack"].get("path", "")) if p["pack"] else 0, corrections=str(folder / "corrections"), look=self.pending_look or p["look"],
                                 studio=bg["file"], presenter=json.loads(presenter.read_text("utf-8")) if presenter.exists() else None))

    def _still_ready(self, d: dict) -> None:
        self.light_angle = float(d.get("light_angle", 0))
        self._set("stillUrl", file_url(d["path"]), self.stillChanged)

    def _still_failed(self, detail: str) -> None:
        log.warning("still view: %s", detail)
        self._v["stillUrl"] = ""
        self.stillChanged.emit()
        self._say("warning", "err_still")

    # --- jobs ---------------------------------------------------------------------------------------------------
    def _used_height(self, p: dict) -> int:
        """The size the matte is really cut in: the chosen one, but not 4K for a small video (see useful_height)."""
        chosen = p["processing_height"] or self.setting("processing_height")
        return useful_height(p["info"]["width"], p["info"]["height"], chosen) if p["info"] else chosen

    def _size_note(self, info: dict, chosen: int, used: int) -> str:
        """A small video gets two honest sentences: which size is used, and how to get a sharper picture."""
        if not info or max(info["height"], info["width"] * 9 / 16) >= 1060:
            return ""
        size = self.n(f"{info['width']}×{info['height']}")
        return (self.t("size_limited", size=size) if used < chosen else self.t("size_small", size=size)) + " " + self.t("size_original")

    def _estimate(self, p: dict, height: int) -> dict:
        speed, out = self.store.get_setting(SPEEDS, {}) or {}, dict(preview_text="", full_text="", export_text="", measured=False, disk_text="", slow_text="")
        if not p["info"]:
            return out
        frames = p["info"]["frames"]
        short = min(frames, self._preview_count(p))
        extra = lambda kind, first: min(120.0, speed.get("start:" + kind, first))         # starting, joining and checking take their time with every video
        engine = p["engine"] or self.setting("default_engine")
        spf = lambda key: speed.get(f"{key}:{height}") or FIRST_GUESS.get(f"{key}:{height}")
        if spf(engine):
            measured = f"{engine}:{height}" in speed
            words = lambda s: self.about(s, measured)
            out.update(preview_text=words(extra(engine, 12) + spf(engine) * short), full_text=words(extra(engine, 12) + spf(engine) * frames), measured=measured)
            need, stable = spf(engine) * frames, (spf("rvm_resnet50") or 0) * frames
            if stable and need > max(SLOW_ENGINE, 2 * stable):
                out["slow_text"] = self.t("est_slow_other", t=self.span(need), s=self.span(stable))
            elif need > SLOW_JOB:
                out["slow_text"] = self.t("est_slow", t=self.span(need))
        save = speed.get("export:2160")
        out["export_text"] = self.about(extra("export", 15) + (save or FIRST_GUESS["export:2160"]) * frames, save)
        out["disk_text"] = self.t("disk_text", gb=f"{max(0.1, frames * (0.06 * height * height * 16 / 9 + 75000) / 1e9):.1f}")
        return out

    def _job_project(self) -> str:
        try:
            return self.store.get_job(self.runner.job_id)["project"] if self.runner.job_id else ""
        except StoreError:
            return ""

    def _enqueue(self, kind: str, params: dict, pid: str = "") -> None:
        self._save_look()
        pid = pid or self.pid
        if not pid:
            return
        for j in self.store.list_jobs():                                 # a double click must not start a job twice
            if j["project"] == pid and j["kind"] == kind and (kind not in ("export", "reprocess") or (j["status"] == "queued" and j["params"] == params)):
                return self._say("info", "info_in_queue")
        self.store.add_job(pid, kind, params)
        if self.runner.busy or self.cloud.busy:
            self._say("info", "info_queued")
        self._refresh_queue()
        self._next_job()

    def _next_job(self) -> None:
        if self.runner.busy or self.cloud.busy:
            return
        if self.live.active and self.store.list_jobs(("queued",)):        # the graphics card belongs to the live picture; live.py calls again afterwards
            self._refresh_queue()
            return self._say("info", "live_job_waits")
        job = self.store.next_job()
        if job is None:
            self._hold = False
            self._refresh_queue()
            return
        try:
            self._start(job)
        except Exception as exc:
            log.exception("job could not start")
            self.store.update_job(job["id"], status="failed", error=str(exc)[:300])
            self._error(exc)
            QTimer.singleShot(0, self._next_job)

    def _start(self, job: dict) -> None:
        p = self.store.get_project(job["project"])
        params, folder = job["params"], self.store.project_folder(p["id"], create=True)
        if not Path(p["source_path"]).exists():
            raise StoreError("err_source_missing")
        bg = None
        if job["kind"] != "proxy":
            if not p["background_id"]:
                raise StoreError("err_studio_missing")
            bg = self.store.get_background(p["background_id"])
        if job["kind"] == "cloud":
            return self.cloud.start(job, p)
        self.stills.stop()                                               # memory for the worker
        engine = params.get("engine") or p["engine"] or self.setting("default_engine")
        data = dict(id=job["id"], kind=job["kind"], source=p["source_path"], project_dir=str(folder), models=str(self.models), log_dir=str(paths.logs_dir()),
                    engine=engine if engine in ENGINES or params.get("alpha_ready") else "rvm_resnet50", alpha_height=p["processing_height"] or self.setting("processing_height"),
                    look=p["look"], studio=bg["file"] if bg else None, low_priority=self.setting("low_priority"), measure=self.setting("auto_qc"), **{k: v for k, v in params.items() if k != "engine"})
        self._job_view = dict(active=True, id=job["id"], kind=job["kind"], project_id=p["id"], project_name=p["name"], progress=float(job["progress"] or 0), done=0, total=0, fps=0.0,
                              paused=False, pausing=False, can_pause=True, error_text="")
        self._job_words = dict(title=("kind_" + job["kind"], {}), stage_text=("stage_models", {}))
        self._job_fault = None
        self._recipe_started = self._recipe(p)
        self._update_job()
        self.runner.start(job["id"], data, folder)
        if self._hold:
            self._hold = False
            self.pauseJob()
        self._refresh_queue()
        self._refresh_projects()

    def _update_job(self, words: dict | None = None, **values) -> None:
        """words: name -> (text key, values) or seconds for a time. They are kept as keys, so that a running job changes its language too."""
        self._job_view.update(values)
        self._job_words.update(words or {})
        self._refresh_job()

    def _refresh_job(self) -> None:
        texts = {k: "" if v is None else self.span(v) if isinstance(v, (int, float)) else self.t(v[0], **v[1]) for k, v in self._job_words.items()}
        if self._job_view.get("active"):
            self._set("job", {"eta_text": "", "detail": "", **self._job_view, **texts}, self.jobChanged)
        else:
            self._set("job", {"active": False, "error_text": self.t(self._job_fault[0], **self._job_fault[1]) if self._job_fault else ""}, self.jobChanged)

    def _worker_message(self, job_id: str, d: dict) -> None:
        kind = d.get("type")
        if kind == "stage":
            if self._job_view.get("can_pause"):                              # not while it is being cancelled
                self._update_job(dict(stage_text=(d["key"], {})))
        elif kind == "progress":
            eta = d.get("eta")
            if self._job_view.get("can_pause"):
                self._job_words["eta_text"] = eta if eta is not None else ("eta_measuring", {})
            self._update_job(done=d["done"], total=d["total"], progress=d["overall"], fps=round(d.get("fps") or 0, 2))
        elif kind == "device":
            self._update_job(dict(detail=("dev_cpu" if d["device"].startswith("CPU") else "dev_gpu", {})))
        elif kind == "paused":
            self._update_job(paused=d["paused"], pausing=False)
            self.store.update_job(job_id, status="paused" if d["paused"] else "running")
            self._refresh_queue()
        elif kind == "note":
            self._say("warning", d["key"])
        elif kind == "error":
            try:
                params = json.loads(d.get("detail") or "{}")
                params = params if isinstance(params, dict) else {}
            except ValueError:
                params = {}
            log.error("job %s: %s %s", job_id, d["key"], d.get("detail"))
            self._job_fault, self._crashed = (d["key"], params), d["key"] == "err_worker"
            self.store.update_job(job_id, error=self.t(d["key"], **params))
        elif kind == "done":
            self._job_result(self.store.get_job(job_id), d["result"])

    def _job_result(self, job: dict, r: dict) -> None:
        pid, kind = job["project"], r["kind"]
        self.store.update_job(job["id"], result={k: v for k, v in r.items() if k != "issues"})
        p = self.store.get_project(pid)
        speed = self.store.get_setting(SPEEDS, {}) or {}
        if job["kind"] in ("preview", "full", "repack"):
            self.store.update_project(pid, pack=dict(path=r["pack"], kind=kind, start=r["start"], frames=r["frames"], pieces=r.get("pieces"), recipe=self._recipe_started),
                                      qc=dict(checked=r["checked"], repaired=r.get("repaired", 0)), **({"full_alpha": True, "status": "processed"} if kind == "full" else
                                                                        {"preview_start": r["start"], "preview_frames": r["frames"], **({} if p["full_alpha"] else {"status": "preview"})}))
            self.store.replace_issues(pid, r["issues"])
            if r.get("seconds_per_frame") and not r.get("pass_through"):
                speed[f"{r['engine']}:{r['alpha_height']}"] = r["seconds_per_frame"]
                if r.get("overhead"):
                    speed["start:" + r["engine"]] = r["overhead"]
                self.store.set_setting(SPEEDS, speed)
            self._say("success", "ok_part" if r.get("pieces") else "ok_" + job["kind"])
            if pid == self.pid and self._v["page"] == "processing":
                self._refresh_project()
                self.goStep(4)
        elif kind == "check":
            self.store.update_project(pid, qc={**p["qc"], "checked": r["checked"]})
            self.store.replace_issues(pid, r["issues"])
            self._say("success", "ok_check")
        elif kind == "export":
            self._export_finished(p, r)
            if r.get("seconds_per_frame"):
                speed[f"export:{r['height']}"] = r["seconds_per_frame"]
                if r.get("overhead"):
                    speed["start:export"] = r["overhead"]
                self.store.set_setting(SPEEDS, speed)
        elif kind == "reprocess":
            if r["better"]:
                issue = job["params"].get("issue")
                self._say("success", "ok_reprocess", a=f"{r['before']['flicker']:.2f}", b=f"{r['after']['flicker']:.2f}")
                self._repack_after = pid
                if issue:
                    self._fixed_issue = (pid, issue)
            else:
                self._say("info", "info_reprocess_same")
        elif kind == "proxy":
            self._say("success", "ok_proxy")
        if pid == self.pid:
            self._refresh_project()

    _job_fault: tuple | None = None                                      # (text key, values) of the last problem
    _crashed = False
    _repack_after = ""

    def _worker_ended(self, job_id: str, outcome: str) -> None:
        job = self.store.update_job(job_id, status=outcome)
        if self._crashed and not job["params"].get("retried"):
            self.store.update_job(job_id, status="queued", params={**job["params"], "retried": True})
            log.warning("job %s crashed, starting it once more", job_id)
            outcome = "again"
        self._crashed = False
        if outcome == "failed":
            self._job_fault = self._job_fault or ("err_worker", {})
            self._say("error", self._job_fault[0], **self._job_fault[1])
        else:
            self._job_fault = None
            if outcome == "cancelled":
                self._say("info", "ok_cancelled")
        self._hold = outcome == "done" and bool(self._job_view.get("pausing"))     # finished before it could stop: the click counts for the next job
        self._job_view = {"active": False}
        self._refresh_job()
        if self._repack_after:
            pid, self._repack_after = self._repack_after, ""
            pack = self.store.get_project(pid)["pack"]
            if pack:
                self._repack(self.store.get_project(pid))
        self._refresh_queue()
        self._refresh_projects()
        self._refresh_project()
        self._next_job()

    def _refresh_queue(self) -> None:
        out, jobs = [], self.store.list_jobs()
        jobs.sort(key=lambda j: j["status"] == "queued")                 # the running one first
        for j in jobs:
            try:
                name = self.store.get_project(j["project"])["name"]
            except StoreError:
                continue
            out.append(dict(id=j["id"], project_id=j["project"], project_name=name, kind=j["kind"], kind_text=self.t("kind_" + j["kind"]), status=j["status"], status_text=self.t("queue_" + j["status"])))
        self._set("queue", out, self.queueChanged)

    def _preview_count(self, p: dict) -> int:
        """Pictures of the short preview: never more than the video has."""
        return min(p["info"]["frames"], max(10, round(float(Fraction(p["info"]["fps"])) * self.setting("preview_seconds"))))

    @Slot(int)
    def startPreview(self, start: int) -> None:
        p = self._current()
        if p:
            count = self._preview_count(p)
            start = max(0, min(int(start), p["info"]["frames"] - count))
            self.frame = start
            if p["engine"] in ENGINES:
                self._enqueue("preview", dict(start=start, count=count))
            else:
                self.cloud.request_quote(p, "preview", start, count)

    @Slot()
    def startProcessing(self) -> None:
        p = self._current()
        if p:
            if p["engine"] in ENGINES:
                self._enqueue("full", {})
            else:
                self.cloud.request_quote(p, "full", 0, p["info"]["frames"])

    AROUND = 480                                                         # frames that are refreshed then
    LONG = 1800                                                          # frames: longer videos only refresh the part around the current moment

    def _repack(self, p: dict, frame: int | None = None) -> None:
        """New comparison video. After a changed look on a long video: only some seconds from `frame` on.
        A changed piece (hand correction, repair) keeps the extent that the comparison video has now."""
        pack, params = p["pack"], {"base": p["pack"]["kind"]}
        if frame is not None and pack["kind"] == "full" and p["info"]["frames"] > self.LONG:
            layout = AlphaStore(self.store.project_folder(p["id"]) / "full" / "alpha").layout
            i, _ = layout.at(max(0, int(frame)))
            j, _ = layout.at(min(layout.count - 1, layout.starts[i] + self.AROUND - 1))
            params["pieces"] = [i, j + 1]
        elif frame is None and pack.get("pieces"):
            params["pieces"] = pack["pieces"]
        self._enqueue("repack", params, p["id"])

    @Slot()
    def refreshPack(self) -> None:
        p = self._current()
        if p and p["pack"]:
            self._save_look()
            p = self._current()
            changed = json.loads(p["pack"].get("recipe") or "[0,0]")[:2] != json.loads(self._recipe(p))[:2]
            self._repack(p, self.frame if changed else None)

    @Slot()
    def pauseJob(self) -> None:
        self.runner.command("pause")
        if self.runner.busy and not self._job_view.get("paused"):
            self._update_job(pausing=True)                               # the engine stops after the picture it is working on; the click is answered now

    @Slot()
    def resumeJob(self) -> None:
        if self.live.active:                                             # goes on by itself when the camera is off
            self.live.paused_job = True
            return self._say("info", "live_job_waits")
        self._hold = False
        self.runner.command("run")
        self._update_job(paused=False, pausing=False)

    @Slot()
    def cancelJob(self) -> None:
        if self.cloud.busy:
            self.cloud.cancel()
        else:
            self._update_job(dict(stage_text=("stage_cancel", {}), eta_text=None), can_pause=False, paused=False, pausing=False) if self.runner.busy else None
            self._stopped = self.runner.job_id
            self.runner.command("cancel")

    @Slot(str)
    def removeFromQueue(self, job_id: str) -> None:
        if (job_id == self.runner.job_id and self.runner.busy) or (job_id == self.cloud.job_id and self.cloud.busy):
            return self.cancelJob()
        self.store.remove_job(job_id)
        self._refresh_queue()

    @Slot(str, int)
    def moveInQueue(self, job_id: str, steps: int) -> None:
        """-1: one place earlier, +1: one place later. Only waiting jobs move."""
        if self.store.move_job(job_id, steps):
            self._refresh_queue()

    # --- quality and corrections --------------------------------------------------------------------------------
    @Slot(int)
    def ignoreIssue(self, issue_id: int) -> None:
        self.store.set_issue_status(issue_id, "ignored")
        self._refresh_project()

    @Slot(int)
    def reprocessIssue(self, issue_id: int) -> None:
        issue, p = next((i for i in self._v["issues"] if i["id"] == issue_id), None), self._current()
        if issue and p:
            if issue["end_frame"] - issue["frame"] > 105:
                return self._say("warning", "err_part_too_long")
            self._enqueue("reprocess", dict(start=issue["frame"], end=issue["end_frame"], base=p["pack"]["kind"], issue=issue_id))

    @Slot()
    def runQualityCheck(self) -> None:
        p = self._current()
        if p and p["pack"]:
            self._enqueue("check", dict(base=p["pack"]["kind"], start=p["pack"]["start"], count=p["pack"]["frames"]))

    @Slot(int, str, int)
    def applyCorrection(self, frame: int, strokes_json: str, span: int) -> None:
        p = self._current()
        strokes = json.loads(strokes_json or "[]")
        if p is None or not strokes or not p["pack"]:
            return
        folder, base, span = self.store.project_folder(p["id"]), p["pack"]["kind"], min(90, max(0, int(span)))

        def work():
            from ..pipeline.corrections import CorrectionSet
            store = AlphaStore(folder / base / "alpha")
            lo, hi = max(store.first, frame - span), min(store.first + store.frames_ready - 1, frame + span)
            if not lo <= frame <= hi:
                raise StoreError("err_not_processed")
            info = probe(p["source_path"])
            info.bottom = bool(store.meta.get("bottom"))
            record = self.store.add_correction(p["id"], lo, hi, "mixed" if len({s["mode"] for s in strokes}) > 1 else strokes[0]["mode"], strokes)
            try:
                CorrectionSet.load(folder / "corrections").add(
                    record["id"], frame, strokes, lo, hi,
                    lambda first, n: read_frames(info, store.width, store.height, first, n), lambda first, n: (a for _, a in zip(range(n), store.read(first))))
            except Exception:
                self.store.remove_correction(record["id"])
                raise
            return hi - lo + 1

        def done(n, error):
            self._correcting.discard(token)
            if error is None:
                self._say("success", "ok_correction", n=n)
                self._refresh_project()
                self._repack(self.store.get_project(p["id"]))
            waiting, self._waiting_export = self._waiting_export, None
            if waiting:
                self.startExport(waiting) if error is None and self.pid == p["id"] else self._say("warning", "err_export_waiting")
        token = object()
        self._correcting.add(token)
        self._say("info", "info_correcting")
        self._run(work, done)

    @Slot(int)
    def undoCorrection(self, correction_id: int) -> None:
        p = self._current()
        if p:
            from ..pipeline.corrections import CorrectionSet
            CorrectionSet.load(self.store.project_folder(p["id"]) / "corrections").remove(correction_id)
            self.store.remove_correction(correction_id)
            self._refresh_project()
            if p["pack"]:
                self._repack(p)

    # --- export -------------------------------------------------------------------------------------------------
    @Slot(str)
    def startExport(self, options_json: str) -> None:
        p = self._current()
        if p is None:
            return
        if not self._v["project"]["full_alpha"]:
            return self._say("warning", "err_not_processed")
        if self._correcting:                                                 # the saved film must contain the correction
            self._waiting_export = options_json or "{}"
            return self._say("info", "info_queued")
        o = json.loads(options_json or "{}")
        height = int(o.get("height") or 2160)
        folder = Path(local(o["folder"])) if o.get("folder") else paths.exports_dir()
        if not folder.is_dir():
            return self._say("error", "err_folder")
        safe = "".join(c for c in p["name"] if c not in '<>:"/\\|?*').strip(" .") or "video"
        clear = bool(o.get("alpha")) or o.get("codec") == "prores4444"
        name = f"{safe}_studio_{'alpha' if clear else {2160: '4K', 1440: '1440p', 1080: '1080p'}.get(height, str(height))}"
        self._enqueue("export", dict(export=dict(path=str(folder / name), height=height, fps=o.get("fps", "source"), codec="prores4444" if clear else o.get("codec", "h264"),
                                                 quality=o.get("quality", "youtube"), bitrate_mbps=float(o.get("bitrate_mbps") or 0), alpha=clear)))

    def _export_finished(self, p: dict, r: dict) -> None:
        bad = sum(not c["ok"] for c in r["checks"])
        thumb = self.store.root / "exports_thumbs"
        thumb.mkdir(exist_ok=True)
        picture = thumb / f"{int(time.time() * 1000)}.jpg"
        try:
            self._thumb(probe(r["path"]), picture)
        except Exception as exc:
            log.warning("export thumb: %s", exc)
        self.store.add_export(p["id"], r["path"], thumb=picture if picture.exists() else None, size=r["size"], width=r["width"], height=r["height"], fps=r["fps"], codec=r["codec"],
                              duration=r["frames"] / float(Fraction(r["fps"])), verified=bad == 0, checks=r["checks"],
                              options=dict(alpha_height=r["alpha_height"], source_frames=r["source_frames"], frames=r["frames"], source=p["source_path"], recipe=self._recipe_started))
        self.store.update_project(p["id"], status="exported")
        self._refresh_exports()
        self._say("success", "ok_export") if not bad else self._say("warning", "warn_export_checks", n=bad)

    def _refresh_exports(self) -> None:
        names = {"h264": "H.264", "hevc": "H.265", "prores": "ProRes 4444"}
        self._set("exportsList", [dict(
            id=e["id"], project_name=e["project_name"], path=e["path"], file_name=Path(e["path"]).name, url=file_url(e["path"]), thumb=file_url(e["thumb"]), size_text=self.size(e["size"]),
            resolution=self.n(f"{e['width']}×{e['height']}"), fps=self.n(f"{float(Fraction(e['fps'])):.2f}".rstrip("0").rstrip(".")), codec_text=names.get(e["codec"], e["codec"]),
            duration_text=self.duration(e["duration"]), created_text=self.when(e["created"]), exists=e["exists"], verified=e["verified"], project_id=e["project"] or "",
            matte_resolution=self.n(f"{e['options'].get('alpha_height', 0)}p"), recipe=e["options"].get("recipe", ""),
            checks=[self._check_row(c) for c in e["checks"]],
        ) for e in self.store.list_exports()], self.exportsChanged)

    def _check_row(self, c: dict) -> dict:
        from ..media.verify import describe
        value, expected = describe(c, self._v["language"])
        return dict(name=self.t(c["name_key"]), ok=c["ok"], value=self.n(value), expected=self.n(expected), source=c["source"])

    @Slot(str)
    def verifyExport(self, export_id: str) -> None:
        e = self.store.get_export(export_id)

        def work():
            from ..media.verify import BT709, verify_output
            src, o = e["options"].get("source"), e["options"]
            info = probe(src) if src and Path(src).exists() else None
            expected = dict(width=e["width"], height=e["height"], fps=e["fps"], frames=o["frames"], codec=e["codec"], duration=e["duration"], color=BT709,
                            alpha=e["codec"] == "prores", **(dict(audio=info.audio_index is not None, audio_copied=True, source_path=src) if info else {}))
            return verify_output(e["path"], expected, quick=e["duration"] > 120)

        def done(checks):
            bad = sum(not c["ok"] for c in checks)
            self.store.update_export(export_id, checks=checks, verified=bad == 0)
            self._refresh_exports()
            self._say("success", "ok_export") if not bad else self._say("warning", "warn_export_checks", n=bad)
        self._run(work, done)

    @Slot(str)
    def removeExport(self, export_id: str) -> None:
        self.store.remove_export(export_id)
        self._refresh_exports()

    @Slot(str)
    def openManual(self, which: str = "manual") -> None:
        """manual | trouble | api, in the language of the window."""
        fa = self._v["language"] == "fa"
        name = {"manual": ("راهنمای_فارسی", "User_Manual"), "trouble": ("رفع_مشکل", "Troubleshooting"), "api": ("راهنمای_API", "API_SETUP")}[which][0 if fa else 1]
        folder = paths.app_dir() / "docs" if paths.is_frozen() else paths.app_dir() / "docs" / "manuals" / "html"
        self.openPath(str(folder / f"{name}.html"))

    @Slot(str)
    def openPath(self, path: str) -> None:
        if path.startswith("https://"):                                  # the web pages of the providers
            QDesktopServices.openUrl(QUrl(path))
            return
        if not Path(path).exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(path)):
            self._say("error", "err_play")

    @Slot(str)
    def contact(self, kind: str) -> None:
        """youtube | instagram | email: opens the page or a new letter to the maker. Without a mail program the address is copied."""
        if not QDesktopServices.openUrl(QUrl(LINKS[kind])):
            copy_text(MAKER[kind])
            self._say("warning", "about_not_opened")

    @Slot(str)
    def copyContact(self, kind: str) -> None:
        copy_text(MAKER["email"] if kind == "email" else LINKS[kind])
        self._say("success", "about_copied")

    @Slot(str)
    def revealPath(self, path: str) -> None:
        p = Path(path)
        if p.is_file():
            subprocess.Popen(["explorer", "/select,", str(p)])
        elif p.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
        else:
            self._say("error", "err_play")

    # --- cloud (details in cloud.py) ----------------------------------------------------------------------------
    @Slot(str, str)
    def saveKey(self, provider: str, key: str) -> None:
        self.cloud.save_key(provider, key)

    @Slot(str)
    def removeKey(self, provider: str) -> None:
        self.cloud.remove_key(provider)

    @Slot(str)
    def testProvider(self, provider: str) -> None:
        self.cloud.test(provider)

    @Slot(str, str)
    def setProviderUrl(self, provider: str, url: str) -> None:
        self.cloud.set_url(provider, url)

    @Slot(float)
    def setBudget(self, limit: float) -> None:
        self.cloud.set_limit(limit)

    @Slot(str)
    def requestCloudQuote(self, engine: str) -> None:
        p = self._current()
        if p:
            self.cloud.request_quote({**p, "engine": engine}, "full", 0, p["info"]["frames"])

    @Slot(str, bool, bool)
    def approveCloud(self, token: str, upload: bool, cost: bool) -> None:
        self.cloud.approve(token, upload, cost)

    @Slot()
    def declineCloud(self) -> None:
        self.cloud.decline()

    @Slot(str)
    def generateBackgroundQuote(self, prompt: str) -> None:
        self.cloud.background_quote(prompt)

    def shutdown(self) -> None:
        self._save_look()
        self.live.shutdown()
        self.stills.stop()
        if self.runner.busy:                                             # stays in the queue and continues next time
            job, outcome = self.runner.job_id, self.runner.stop_now()
            if outcome == "done":                                        # it was at its last step and finished
                self.store.update_job(job, status="done")
                if self._repack_after:
                    self._repack(self.store.get_project(self._repack_after))
            elif self._stopped == job:
                self.store.update_job(job, status="cancelled")
            else:
                self.store.update_job(job, status="queued", progress=float(self._job_view.get("progress") or 0))
        self.cloud.shutdown()
        self.pool.waitForDone(4000)
        self.store.close()
