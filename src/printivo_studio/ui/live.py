"""The page "Live": connects the window (app.live) with the live helper process of live/session.py.

The camera, the picture work, the recording and the broadcast all run in the helper. This file only sends commands, shows
the newest picture out of shared memory and keeps the settings."""
from __future__ import annotations

import ctypes
import filecmp
import json
import logging
import os
import sys
import time
from multiprocessing import shared_memory
from pathlib import Path

import numpy as np
from PySide6.QtCore import Property, QObject, QProcess, QSize, QTimer, Signal, Slot
from PySide6.QtMultimedia import QMediaDevices, QVideoFrame, QVideoFrameFormat         # must be loaded before the page hands over its video sink

from ..core import paths
from ..pipeline.renderer import LIMITS, Look
from ..providers.credentials import CredentialError, Credentials
from .runner import LineReader, _process, worker_command

log = logging.getLogger("printivo.live")
YOUTUBE = "rtmps://a.rtmps.youtube.com:443/live2"
OPTIONS = dict(live_camera="", live_microphone="auto", live_studio="", live_height=1080, live_quality="exact", live_gain=0.0, live_delay=0, live_mirror=True,
               live_raw=False, live_devices={"cameras": [], "microphones": []}, live_platform="youtube", live_address="", live_bitrate=6.0, live_look={})
RESTART = {"camera", "microphone", "height", "quality"}
CHOICES = dict(height=(1080, 720), quality=("exact", "light"), platform=("youtube", "custom"), bitrate=(3.0, 4.5, 6.0, 8.0))
RANGES = dict(gain=(-20, 20), delay=(-300, 500))
LOOK_KEYS = ("fg_scale", "fg_x", "fg_y", "bg_blur", "bg_scale", "bg_x", "bg_y", "shadow", "light_wrap", "color_match", "exposure", "temperature", "edge_shift")
SLOTS, MEMORY = 4, 4 * 1920 * 1080 * 3 // 2
CLSID = r"Software\Classes\CLSID\{D6BCD9B2-8F3C-47D0-B25B-FF4BAE5C606B}\InprocServer32"
OWN_CAMERA = "Zamineo Camera"
ENOUGH = 24                                                 # pictures a second


def native_dir() -> Path:
    return paths.app_dir() / "camera" if paths.is_frozen() else paths.app_dir() / "native" / "bin"


def camera_state() -> str:
    """store | unsupported | missing | ready: whether Windows knows the virtual camera of this version."""
    if paths.is_packaged():                                 # setting it up needs the administrator, so the Store version comes without it
        return "store"
    if sys.platform != "win32" or sys.getwindowsversion().build < 22000 or not (native_dir() / "ZamineoCamera.exe").is_file():
        return "unsupported"
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLSID, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            file = winreg.QueryValueEx(k, None)[0]
        return "ready" if filecmp.cmp(file, native_dir() / "ZamineoVCam.dll", shallow=False) else "missing"
    except OSError:
        return "missing"


def run_as_admin(exe: Path, argument: str) -> int:
    """Windows asks the user first. Returns the exit code, -1 when the user said no."""
    class Info(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_ulong), ("fMask", ctypes.c_ulong), ("hwnd", ctypes.c_void_p), ("lpVerb", ctypes.c_wchar_p), ("lpFile", ctypes.c_wchar_p),
                    ("lpParameters", ctypes.c_wchar_p), ("lpDirectory", ctypes.c_wchar_p), ("nShow", ctypes.c_int), ("hInstApp", ctypes.c_void_p),
                    ("lpIDList", ctypes.c_void_p), ("lpClass", ctypes.c_wchar_p), ("hkeyClass", ctypes.c_void_p), ("dwHotKey", ctypes.c_ulong),
                    ("hIcon", ctypes.c_void_p), ("hProcess", ctypes.c_void_p)]
    i = Info(fMask=0x40, lpVerb="runas", lpFile=str(exe), lpParameters=argument, nShow=0)      # 0x40: give the process back
    i.cbSize = ctypes.sizeof(i)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(i)):
        return -1
    k, code = ctypes.windll.kernel32, ctypes.c_ulong(1)
    k.WaitForSingleObject(ctypes.c_void_p(i.hProcess), 60_000)
    k.GetExitCodeProcess(ctypes.c_void_p(i.hProcess), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(i.hProcess))
    return code.value


_leaving: list[QProcess] = []                                # helpers that have finished their work and are on their way out


class LiveBridge(QObject):
    changed = Signal()
    optionsChanged = Signal()
    levelChanged = Signal()
    recordingsChanged = Signal()

    view = Property("QVariantMap", lambda self: self._view, notify=changed)
    options = Property("QVariantMap", lambda self: self._options, notify=optionsChanged)
    level = Property(float, lambda self: self._level, notify=levelChanged)
    recordings = Property("QVariantList", lambda self: self._recordings, notify=recordingsChanged)

    def __init__(self, controller):
        super().__init__(controller)
        self.c = controller
        self._view: dict = {}
        self._options: dict = {}
        self._recordings: list = []
        self._level = 0.0
        self.proc: QProcess | None = None
        self.memory: shared_memory.SharedMemory | None = None
        self.goodbye = self.closing = False
        self.sink = None
        self.format = None
        self.devices: dict = self._get("devices")                # those of the last time, until the helper has looked: the button works at once
        self.searching = not self.devices["cameras"]
        self.watch: QMediaDevices | None = None
        self.muted = self.paused_job = self.page_open = False
        self.slow = 0
        self._reset()
        self.virtual_state = camera_state()
        self.virtual_busy = False
        self.save_timer = QTimer(self, interval=400, singleShot=True)
        self.save_timer.timeout.connect(self._save_look)
        self.idle = QTimer(self, interval=60_000, singleShot=True)
        self.idle.timeout.connect(self._quit_if_idle)
        self.ready_timer = QTimer(self, interval=260, singleShot=True)         # after the page has arrived
        self.ready_timer.timeout.connect(self._get_ready)
        self.plug_timer = QTimer(self, interval=700, singleShot=True)          # Windows reports one device several times
        self.plug_timer.timeout.connect(self.refreshDevices)
        self.look = Look.from_dict(self._get("look")).to_dict()
        controller.textsChanged.connect(self._texts_changed)

    def _reset(self) -> None:
        self.states = {"session": "off", "camera": "", "microphone": "", "record": "off", "broadcast": "off", "virtual": "off", "room": "off"}
        self.room_left = 0
        self.numbers: dict = {}
        self.camera_detail = ""
        self.error = ""
        self.device = ""
        self.record_path = ""

    # --- settings -----------------------------------------------------------------------------------------------
    def _get(self, key: str):
        return self.c.store.get_setting("live_" + key, OPTIONS["live_" + key])

    def _put(self, key: str, value) -> None:
        self.c.store.set_setting("live_" + key, value)

    def studio(self) -> dict | None:
        """The chosen studio, or the first one of the library."""
        return self.c._background(self._get("studio")) or next(iter(self.c._v["backgrounds"]), None)

    def _device(self, kind: str) -> str:
        items, wish = self.devices[kind + "s"], os.environ.get("PRINTIVO_LIVE_CLIP") or self._get(kind)      # tests play a clip instead of a camera
        if kind == "microphone" and wish == "none":
            return ""
        if kind == "microphone" and wish == "auto":          # the one built into the chosen camera, if it has one
            name = next((d["name"] for d in self.devices["cameras"] if d["id"] == self._device("camera")), "")
            own = next((d["id"] for d in items if name and name in d["name"]), "")
            if own:
                return own
        return wish if wish.startswith("file:") or any(d["id"] == wish for d in items) else items[0]["id"] if items else ""

    @property
    def active(self) -> bool:
        return self.states["session"] in ("loading", "on")

    def _job_running(self) -> bool:
        return bool(self.c.runner.busy and not self.paused_job and not self.c._v["job"].get("paused") and not self.c._v["job"].get("pausing"))

    @property
    def sending(self) -> bool:
        return any(self.states[k] not in ("off", "failed", "missing") for k in ("record", "broadcast"))

    def folder(self) -> Path:
        return Path(self.c.setting("export_folder") or paths.data_root() / "exports") / "Live"

    # --- what the window shows ----------------------------------------------------------------------------------
    def _texts_changed(self) -> None:
        if self._options:
            self._refresh_options()
            self._refresh()
            self._refresh_recordings()

    def _refresh_options(self, only_news: bool = False) -> None:
        t, studio = self.c.t, self.studio()
        o = {k: self._get(k) for k in ("height", "quality", "gain", "delay", "mirror", "raw", "platform", "address", "bitrate")}
        o.update(camera=self._device("camera"), microphone=self._device("microphone") or "none", studio=studio["id"] if studio else "", look=dict(self.look),
                 cameras=[dict(key=d["id"], label=d["name"]) for d in self.devices["cameras"]] or [dict(key="", label=t("live_searching" if self.searching else "live_no_camera"))],
                 microphones=[dict(key=d["id"], label=d["name"]) for d in self.devices["microphones"]] + [dict(key="none", label=t("live_no_mic"))],
                 key_hint=self._key_hint(), searching=self.searching, has_camera=bool(self.devices["cameras"]) or self._device("camera").startswith("file:"))
        if only_news and o == self._options:                # nothing happened: an open list stays as it is
            return
        self._options = o
        self.optionsChanged.emit()

    def _key_hint(self) -> str:
        try:
            return Credentials().masked("live_" + self._get("platform"))
        except CredentialError:
            return ""

    def _hint(self) -> str:
        """Honest words when fewer pictures than promised arrive, with what helps."""
        n = self.numbers
        if self.states["session"] != "on" or self.states["camera"] != "on" or self.slow < 8:
            return ""
        if n.get("camera_fps", 30) < ENOUGH:
            return self.c.t("live_hint_dark", n=round(n["camera_fps"]))
        step = "light" if self._get("quality") == "exact" else "small" if self._get("height") > 720 else "programs"
        return self.c.t("live_hint_" + step, n=round(n.get("fps", 0)))

    def _refresh(self) -> None:
        n, s, c = self.numbers, self.states, self.c
        v = dict(session=s["session"], camera=s["camera"], microphone=s["microphone"], record=s["record"], broadcast=s["broadcast"], virtual=s["virtual"], room=s["room"], room_left=self.room_left,
                 active=self.active, on=s["session"] == "on", sending=self.sending, muted=self.muted, error=self.error, hint=self._hint(),
                 record_time=n.get("record_s", 0.0), record_size=c.size(n["record_bytes"]) if n.get("record_bytes") else "", live_time=n.get("live_s", 0.0),
                 live_rate=n.get("live_mbit", 0.0), live_dropped=n.get("live_dropped", 0), live_breaks=n.get("live_breaks", 0), fps=n.get("fps", 0.0), delay=n.get("delay_ms", 0),
                 virtual_state=self.virtual_state, virtual_busy=self.virtual_busy, job_running=self._job_running(), device=self.device,
                 camera_text=self._camera_text())
        if v != self._view:
            self._view = v
            self.changed.emit()

    def _camera_text(self) -> str:
        if self.states["session"] == "loading":
            return self.c.t("live_loading")
        if self.states["camera"] == "failed" and "80070005" in self.camera_detail:
            return self.c.t("live_err_denied") if self.active else ""
        return self.c.t({"failed": "live_err_camera", "lost": "live_err_lost"}.get(self.states["camera"], "live_waiting")) if self.states["camera"] != "on" and self.active else ""

    def _refresh_recordings(self) -> None:
        folder = self.folder()

        def look():                                          # beside the window: the drive may be slow
            try:
                found = [(f, f.stat()) for f in folder.glob("Live_*.mp4")]
            except OSError:
                return []
            return sorted(((f, s.st_mtime, s.st_size) for f, s in found), key=lambda x: x[1], reverse=True)[:30]
        self.c._run(look, self._show_recordings)

    def _show_recordings(self, files: list) -> None:
        busy = self.record_path if self.states["record"] not in ("off", "failed") else ""
        self._recordings = [dict(path=str(f), name=f.stem, when=self.c.when(at), size=self.c.size(size), raw=f.stem.endswith("_camera"))
                            for f, at, size in files if not (busy and f.stem.startswith(Path(busy).stem))]
        self.recordingsChanged.emit()

    # --- helper process -----------------------------------------------------------------------------------------
    def _send(self, cmd: str, **values) -> None:
        if self.proc:
            self.proc.write((json.dumps({"cmd": cmd, **values}) + "\n").encode())

    def _ensure(self) -> None:
        if self.proc:
            return
        self.reader, self.goodbye = LineReader(), False
        self.proc = _process(self)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.readyReadStandardError.connect(self._errors)
        self.proc.finished.connect(self._ended)
        self.proc.errorOccurred.connect(self._broken)
        program, args = worker_command("--live", str(paths.logs_dir()), str(self.c.models))
        self.proc.start(program, args)

    def _errors(self) -> None:
        if self.proc:
            log.info("helper: %s", bytes(self.proc.readAllStandardError()).decode("utf-8", "replace")[-1200:])

    def _broken(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._ended()

    def _ended(self, *_) -> None:
        if self.proc is None or self.closing:
            return
        self._read()
        was_active = self.active
        self.proc.deleteLater()
        self.proc = None
        self._reset()
        if was_active:                                       # a crash: say so, the recording is safe up to the last seconds
            self.states["session"] = "failed"
            self.error = self.c.t("live_err_crash")
            self.c.toast.emit("error", self.error)
        self._after()

    def _after(self) -> None:
        """The camera is off again."""
        self._level = 0.0
        self.levelChanged.emit()
        self._clear_picture()
        self._refresh()
        self._refresh_recordings()
        if self.paused_job:
            self.paused_job = False
            self.c.resumeJob()
        QTimer.singleShot(0, self.c._next_job)
        self.idle.start()

    def _quit_if_idle(self) -> None:
        if self.proc and not self.active and not self.page_open:
            self._send("quit")
            self._let_go()
            self._reset()
            self._refresh()

    def _let_go(self) -> None:
        """The helper has finished its work. The drivers may need seconds to let it go: nobody waits for that, and a new one can start."""
        p, self.proc = self.proc, None
        for signal in (p.finished, p.readyReadStandardOutput, p.readyReadStandardError, p.errorOccurred):
            signal.disconnect()
        p.setParent(None)
        _leaving.append(p)
        p.finished.connect(lambda *_: _leaving.remove(p) if p in _leaving else None)

    # --- messages -----------------------------------------------------------------------------------------------
    def _read(self) -> None:
        slot = None
        for d in self.reader.feed(bytes(self.proc.readAllStandardOutput())):
            kind = d.get("type")
            if kind == "picture":
                slot = d["slot"]                             # only the newest one is worth showing
            elif kind == "level":
                self._level = d["value"]
                self.levelChanged.emit()
            elif kind == "numbers":
                self.numbers = d
                self.slow = self.slow + 1 if min(d["fps"], d.get("camera_fps", 30)) < ENOUGH else 0
                self._refresh()
            elif kind == "devices":
                self.devices = dict(cameras=[x for x in d["cameras"] if x["name"] != OWN_CAMERA], microphones=d["microphones"])
                self.searching = False
                self._put("devices", self.devices)
                self._refresh_options(only_news=True)
            elif kind == "bye":
                self.goodbye = True
            elif kind == "problem":
                log.warning("live: %s %s", d["key"], d.get("detail", ""))
                self.c._say("error", d["key"])
            elif kind == "state":
                self._state(d)
        if slot is not None:
            self._show(slot)

    def _state(self, d: dict) -> None:
        what, state, before = d["what"], d["state"], self.states[d["what"]]
        self.states[what] = state
        if what == "room":
            self.room_left = d.get("left", 0)
        if what == "camera":
            self.camera_detail = d.get("detail", "")
        if d.get("detail"):
            log.info("live %s %s: %s", what, state, d["detail"])
        say = self.c._say
        if what == "session":
            self.device = d.get("device", self.device)
            if state == "failed":
                self.error = self.c.t(d.get("key", "live_err_start"))
                self.c.toast.emit("error", self.error)
                self._send("stop")
            if state in ("off", "failed"):
                for k in ("record", "broadcast", "virtual", "room"):
                    self.states[k] = "off"
                self.states["camera"] = self.states["microphone"] = ""
                self.numbers = {}
                if not self.restarting:
                    return self._after()
            if state == "on":
                self.restarting = False
        elif what == "record":
            if state == "off" and before in ("on", "opening", "ending"):
                say("success", "live_ok_saved")
            elif state == "failed":
                say("error", "live_err_record")
            if state in ("off", "failed"):
                self._refresh_recordings()
        elif what == "broadcast":
            if state == "on" and before in ("connecting", "refused"):
                say("success", "live_ok_broadcast")
            elif state == "refused" and before != "refused":
                say("error", "live_err_refused")
            elif state == "retry" and before == "on":
                say("warning", "live_err_broken")
            elif state == "on" and before == "retry":
                say("success", "live_ok_again")
        elif what == "virtual" and state in ("failed", "missing"):
            self.virtual_state = camera_state()
            say("error", "live_err_virtual")
        elif what == "room" and before == "wait" and state in ("ready", "person", "failed"):
            say(*{"ready": ("success", "live_ok_room"), "person": ("warning", "live_err_person"), "failed": ("error", "live_err_room")}[state])
        elif what == "microphone" and state == "lost" and before != "lost":
            say("warning", "live_err_mic")
        self._refresh()

    # --- preview ------------------------------------------------------------------------------------------------
    @Slot(QObject)
    def setSink(self, sink) -> None:
        self.sink = sink

    def _show(self, slot: int) -> None:
        if self.sink is None or self.memory is None or self.states["session"] != "on":
            return
        h = self.height
        w, n = h * 16 // 9, h * (h * 16 // 9)
        if self.format is None or self.format.frameHeight() != h:
            self.format = QVideoFrameFormat(QSize(w, h), QVideoFrameFormat.PixelFormat.Format_NV12)
            self.format.setColorSpace(QVideoFrameFormat.ColorSpace.ColorSpace_BT709)
            self.format.setColorRange(QVideoFrameFormat.ColorRange.ColorRange_Video)
        frame = QVideoFrame(self.format)
        if not frame.map(QVideoFrame.MapMode.WriteOnly):
            return
        data, start = np.frombuffer(self.memory.buf, np.uint8), slot * n * 3 // 2
        for plane, at, rows in ((0, start, h), (1, start + n, h // 2)):
            line = frame.bytesPerLine(plane)
            target = np.frombuffer(frame.bits(plane), np.uint8, line * rows).reshape(rows, line)
            target[:, :w] = data[at:at + rows * w].reshape(rows, w)
        del data, target
        frame.unmap()
        try:
            self.sink.setVideoFrame(frame)
        except RuntimeError:                                 # the page was closed meanwhile
            self.sink = None

    def _clear_picture(self) -> None:
        if self.sink is not None:
            try:
                self.sink.setVideoFrame(QVideoFrame())
            except RuntimeError:
                self.sink = None

    # --- called by the page -------------------------------------------------------------------------------------
    restarting = False
    height = 1080

    @Slot()
    def open(self) -> None:
        """The page is shown."""
        self.page_open = True
        self.idle.stop()
        self.ready_timer.start()
        self._refresh_options()
        self._refresh()
        self._refresh_recordings()

    def _get_ready(self) -> None:
        """Devices are looked up and the engine is loaded while the user looks at the page, so that the camera is on right after the click."""
        self.virtual_state = camera_state()
        if self.watch is None:                               # a camera or microphone that is plugged in or taken out shows up by itself
            self.watch = QMediaDevices(self)
            self.watch.videoInputsChanged.connect(self.plug_timer.start)
            self.watch.audioInputsChanged.connect(self.plug_timer.start)
        self._ensure()
        self._send("devices")
        self._warm()
        self._refresh()

    def _warm(self) -> None:
        if self.proc and not self.active and not self._job_running():
            self._send("warm", height=self._get("height"), quality=self._get("quality"))

    @Slot()
    def close(self) -> None:
        self.page_open, self.sink = False, None
        self.ready_timer.stop()
        self.idle.start()

    @Slot()
    def refreshDevices(self) -> None:
        if self.page_open or self.active:
            self._ensure()
            self._send("devices")

    @Slot()
    def start(self) -> None:
        """Switches the camera on. A running job makes room and goes on afterwards."""
        studio, camera = self.studio(), self._device("camera")
        if not studio:
            return self.c._say("warning", "err_studio_missing")
        if not camera:
            return self.c._say("warning", "live_no_camera")
        if self._job_running():                              # one that the user paused stays paused
            self.paused_job = True
            self.c.pauseJob()
        self.c.stills.stop()                                 # memory of the graphics card
        self._ensure()
        if self.memory is None:
            self.memory = shared_memory.SharedMemory(create=True, size=MEMORY)
        self.restarting, self.error, self.slow, self.numbers = self.active, "", 0, {}
        self.states["session"], self.height = "loading", self._get("height")
        self._send("start", camera=camera, microphone=self._device("microphone"), height=self.height, quality=self._get("quality"), studio=studio["file"], look=self.look,
                   memory=self.memory.name, gain=self._get("gain"), delay=self._get("delay"), muted=self.muted)
        self._refresh()

    @Slot()
    def stop(self) -> None:
        self.restarting = False
        if self.active:
            if self.states["record"] in ("on", "opening"):
                self.states["record"] = "ending"
            self._send("stop")
            self._refresh()

    @Slot(str, "QVariant")
    def setOption(self, key: str, value) -> None:
        if "live_" + key not in OPTIONS or key == "look":
            return
        if key in RESTART and self.active and (self.sending or self.states["session"] == "loading"):
            return self.c._say("warning", "live_err_locked")
        if key == "address":
            value = str(value).strip()
            if value and not value.lower().startswith(("rtmp://", "rtmps://")):
                return self.c._say("warning", "live_err_address")
        if key in ("height", "quality", "platform", "bitrate"):
            value = type(OPTIONS["live_" + key])(value)
            if value not in CHOICES[key]:
                return
        elif key in RANGES:
            value = type(OPTIONS["live_" + key])(min(RANGES[key][1], max(RANGES[key][0], float(value))))
        elif key in ("mirror", "raw"):
            value = bool(value)
        self._put(key, value)
        if key == "studio" and self.studio():
            self._send("set", studio=self.studio()["file"])
        elif key in RANGES:
            self._send("set", **{key: value})
        elif key in RESTART and self.active:
            self.start()
        elif key == "quality":
            self._warm()
        self._refresh_options()

    @Slot(str, float)
    def setLook(self, key: str, value: float) -> None:
        if key in LOOK_KEYS:
            self.look[key] = min(LIMITS[key][1], max(LIMITS[key][0], float(value)))
            self._send("set", look=self.look)
            self.save_timer.start()

    @Slot()
    def resetLook(self) -> None:
        self.look = Look().to_dict()
        self._send("set", look=self.look)
        self._save_look()

    def _save_look(self) -> None:
        self._put("look", self.look)
        self._refresh_options()

    @Slot(bool)
    def photographRoom(self, on: bool) -> None:
        """A picture of the room without presenter, five seconds later. With off: forget it."""
        if self.states["session"] != "on" or on and self.states["camera"] != "on":
            return
        if on and self.sending:                              # the presenter would step out of a recording or a broadcast
            return self.c._say("warning", "live_err_locked")
        self._send("room", on=bool(on), wait=5)

    @Slot(bool)
    def setMuted(self, on: bool) -> None:
        self.muted = bool(on)
        self._send("set", muted=self.muted)
        self._refresh()

    @Slot(bool)
    def record(self, on: bool) -> None:
        if self.states["session"] != "on" or on == (self.states["record"] in ("on", "opening")):
            return
        if on and self.states["camera"] != "on":              # another program holds the camera: there is nothing to record
            return self.c.toast.emit("warning", self._camera_text())
        if on:
            name = self.folder() / time.strftime("Live_%Y-%m-%d_%H-%M-%S")
            self.record_path = f"{name}.mp4"
            self.states["record"] = "opening"
            self._send("record", path=self.record_path, **({"camera_path": f"{name}_camera.mp4"} if self._get("raw") else {}))
        else:
            self.states["record"] = "ending"
            self._send("record_stop")
        self._refresh()

    @Slot(str)
    def saveKey(self, key: str) -> None:
        try:
            Credentials().save("live_" + self._get("platform"), key)
            self.c._say("success", "ok_key_saved")
        except CredentialError as exc:
            self.c._error(exc)
        self._refresh_options()

    @Slot()
    def removeKey(self) -> None:
        try:
            Credentials().remove("live_" + self._get("platform"))
            self.c._say("success", "ok_key_removed")
        except CredentialError as exc:
            self.c._error(exc)
        self._refresh_options()

    @Slot(bool)
    def broadcast(self, on: bool) -> None:
        """The window has asked the user before it calls this with True."""
        if self.states["session"] != "on" or on == (self.states["broadcast"] not in ("off", "failed")):
            return
        if on and self.states["camera"] != "on":
            return self.c.toast.emit("warning", self._camera_text())
        if on:
            address = YOUTUBE if self._get("platform") == "youtube" else self._get("address")
            try:
                key = Credentials().get("live_" + self._get("platform"))
            except CredentialError as exc:
                return self.c._error(exc)
            if not key or not address:
                return self.c._say("warning", "live_no_key")
            self.states["broadcast"] = "connecting"
            self._send("broadcast", address=address, key=key, bitrate=self._get("bitrate"))
        else:
            self.states["broadcast"] = "ending"
            self._send("broadcast_stop")
        self._refresh()

    @Slot(bool)
    def virtual(self, on: bool) -> None:
        if self.states["session"] == "on" and self.virtual_state == "ready":
            self._send("virtual", on=bool(on), helper=str(native_dir() / "ZamineoCamera.exe"))

    @Slot(bool)
    def installCamera(self, on: bool) -> None:
        """Makes the virtual camera known to Windows, or removes it. Windows asks for the administrator."""
        if self.virtual_busy:
            return
        self.virtual_busy = True
        self.virtual(False)
        self._refresh()

        def done(code, error):
            self.virtual_busy, self.virtual_state = False, camera_state()
            ok = error is None and code == 0
            if code == -1:
                self.c._say("info", "live_admin_no")
            elif ok:
                self.c._say("success", "live_ok_virtual" if on else "live_ok_virtual_off")
            else:
                self.c._say("error", "live_err_install")
            self._refresh()
        self.c._run(lambda: run_as_admin(native_dir() / "ZamineoCamera.exe", "install" if on else "uninstall"), done)

    @Slot(str)
    def edit(self, path: str) -> None:
        """A recording of the camera goes into the exact processing for files."""
        from .controller import file_url
        self.c.importVideo(file_url(path))
        self.c.go("processing")

    def shutdown(self) -> None:
        self._save_look()
        if self.proc:
            self.closing = True
            end = time.monotonic() + (30 if self.sending else 8)
            self.proc.closeWriteChannel()                    # the helper finishes recordings and says goodbye
            while self.proc and not self.goodbye and time.monotonic() < end and self.proc.state() != QProcess.ProcessState.NotRunning:
                self.proc.waitForReadyRead(100)
            if self.proc and not self.goodbye:
                self.proc.kill()
                self.proc.waitForFinished(2000)
            if self.proc:
                self._let_go()
        if self.memory is not None:
            try:
                self.memory.close()
            except BufferError:
                pass
            self.memory = None
