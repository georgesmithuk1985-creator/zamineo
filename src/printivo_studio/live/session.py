"""The live helper process. One JSON command per stdin line, one JSON message per stdout line, pictures through shared memory.

Commands: devices | warm {height, quality} | start {camera, microphone, height, quality, studio, look, memory} | set {look?, studio?, gain?, muted?, delay?, flip?} |
          room {on, wait} | record {path, camera_path?, bitrate} | record_stop | broadcast {address, key, bitrate} | broadcast_stop | virtual {on, helper} | stop | quit
When the window ends for any reason, stdin ends, and recordings are finished properly."""
from __future__ import annotations

import json
import logging
import queue
import shutil
import sys
import threading
import time
from collections import deque
from multiprocessing import shared_memory
from pathlib import Path

import cv2
import numpy as np

from ..core.flow import die_together, emit, keep_awake
from ..core.worker import setup_logging
from ..pipeline.renderer import Look, Studio
from ..providers.credentials import install_redaction, remember_secret
from .devices import Camera, Microphone, list_devices
from .sinks import FPS, Sink, VirtualCamera, pick_encoder

log = logging.getLogger("printivo.live")
SLOTS = 4                                                   # pictures in the shared memory
STUDIO_KEYS = ("bg_blur", "bg_scale", "bg_x", "bg_y", "bg_persp_x", "bg_persp_y")
MIN_FREE = 1.5e9
_say = threading.Lock()


def tell(**message) -> None:
    with _say:
        emit(**message)


def memory_size(width: int, height: int) -> int:
    return SLOTS * width * height * 3 // 2


class StudioFeed:
    """Prepares studios beside the picture work. The newest wish wins; a studio video is played in a loop."""

    def __init__(self, width: int, height: int, on_error):
        self.w, self.h, self.on_error = width, height, on_error
        self.cond, self.wish, self.ending = threading.Condition(), None, False
        self.studio: Studio | None = None
        self.picture: np.ndarray | None = None
        self.version = 0
        threading.Thread(target=self._run, name="studio", daemon=True).start()

    def ask(self, path: str, look: Look) -> None:
        with self.cond:
            self.wish = (path, look)
            self.cond.notify()

    def _run(self) -> None:
        due = 0.0
        while True:
            moving = self.studio is not None and self.studio.is_video
            with self.cond:
                self.cond.wait_for(lambda: self.wish or self.ending, max(0.0, due - time.perf_counter()) if moving else None)
                if self.ending:
                    break
                wish, self.wish = self.wish, None
            try:
                if wish:
                    new = Studio(wish[0], self.w, self.h, wish[1])
                    old, self.studio = self.studio, new
                    self.picture, self.version, due = new.still, self.version + 1, time.perf_counter()
                    if old:
                        old.close()
                elif moving:
                    self.picture = self.studio.frame()
                    self.version += 1
                    due = max(due + 1 / FPS, time.perf_counter() - 0.2)
            except Exception as exc:
                log.exception("studio")
                self.on_error(str(exc))
                due = time.perf_counter() + 2
        if self.studio:
            self.studio.close()

    def close(self) -> None:
        with self.cond:
            self.ending = True
            self.cond.notify()


class Engines:
    """The network and the programs of the graphics card. They are loaded while the user still looks at the page and stay for
    the next start: loading takes seconds, switching the camera on must not."""

    def __init__(self, models: str):
        self.models, self.net, self.lock = models, None, threading.Lock()
        self.rooms: tuple | None = None                                                        # (camera, size, LiveRoom): stays when the camera is switched off and on

    def get(self, height: int, quality: str):
        from .blend import LiveBlend
        from .matte import LiveMatte
        with self.lock:
            if self.net is None or self.net.quality != quality:
                self.net = None                                                                # first give the memory back
                net = LiveMatte(self.models, quality)
                for _ in range(3):                                                             # the first runs are slow
                    net.step(np.zeros((net.h, net.w, 3), np.uint8))
                self.net = net
            self.net.reset()
            return self.net, LiveBlend(height * 16 // 9, height, (self.net.w, self.net.h))

    def room(self, camera: str, flip: bool):
        from .room import LiveRoom
        what = (camera, flip, self.net.w)
        if self.rooms is None or self.rooms[0] != what:
            self.rooms = (what, LiveRoom(self.net.w, self.net.h))
        return self.rooms[1]

    def warm(self, height: int, quality: str) -> None:
        def work():
            try:
                self.get(height, quality)
                tell(type="warm")
            except Exception as exc:                                                           # the start itself reports it to the user
                log.info("warm: %s", exc)
        threading.Thread(target=work, name="warm", daemon=True).start()


class Session:
    def __init__(self, d: dict, engines: Engines):
        self.h = int(d.get("height", 1080))
        self.w = self.h * 16 // 9
        self.epoch = time.perf_counter()
        self.look = Look.from_dict(d.get("look"))
        self.studio_path = d["studio"]
        self.quality = d.get("quality", "exact")
        tell(type="state", what="session", state="loading")
        self.camera = Camera(d["camera"], self.h, lambda s, detail="": tell(type="state", what="camera", state=s, detail=detail[:300], size=self.camera.size, shared=self.camera.shared))
        self.camera.start()                                                                    # a camera needs a moment too: both at the same time
        try:
            self.net, self.blend = engines.get(self.h, self.quality)
        except Exception:
            self.camera.stop()
            raise
        self.blend.flip = bool(d.get("flip"))
        self.room = engines.room(d["camera"], self.blend.flip)                                 # photograph of the empty room, if there is one
        self.photo_at = 0.0
        tell(type="state", what="room", state="ready" if self.room.ready else "off")
        self.feed = StudioFeed(self.w, self.h, lambda text: tell(type="problem", key="live_err_studio", detail=text))
        self.feed.ask(self.studio_path, self.look)
        self.memory = shared_memory.SharedMemory(name=d["memory"]) if d.get("memory") else None
        self.sinks: dict[str, object] = {}                                                     # record, camera, broadcast, virtual
        self.lock = threading.Lock()
        self.ending = threading.Event()
        self.times: deque = deque(maxlen=60)
        self.stamps: deque = deque(maxlen=60)
        self.skipped = 0
        self.half: queue.Queue = queue.Queue(1)
        self.mic = Microphone(d.get("microphone", ""), self.epoch, self._sound, lambda s, detail="": tell(type="state", what="microphone", state=s, detail=detail[:300]))
        self.set(d)
        self.workers = [threading.Thread(target=self._guard, args=(f,), name=f.__name__) for f in (self._mattes, self._pictures)]
        self.reporter = threading.Thread(target=self._guard, args=(self._report,), name="report", daemon=True)
        for t in (self.mic, *self.workers, self.reporter):
            t.start()

    # --- settings that may change while it runs
    def set(self, d: dict) -> None:
        if "look" in d or "studio" in d:
            look, path = Look.from_dict(d.get("look", self.look.to_dict())), d.get("studio", self.studio_path)
            fresh = path != self.studio_path or any(getattr(look, k) != getattr(self.look, k) for k in STUDIO_KEYS)
            self.look, self.studio_path = look, path
            if fresh:
                self.feed.ask(path, look)
        if "gain" in d:
            self.mic.gain = 10 ** (float(d["gain"]) / 20)
        if "muted" in d:
            self.mic.muted = bool(d["muted"])
        if "delay" in d:
            self.mic.delay = float(d["delay"]) / 1000
        if "flip" in d:
            self.blend.flip = bool(d["flip"])
            self.room.forget()

    def photo(self, d: dict) -> None:
        """Photograph of the empty room after some seconds, or away with it."""
        self.room.forget()
        self.photo_at = time.perf_counter() + float(d.get("wait", 5)) if d.get("on") else 0.0
        tell(type="state", what="room", state="wait" if d.get("on") else "off", left=round(float(d.get("wait", 5))) if d.get("on") else 0)
        if d.get("on"):
            threading.Thread(target=self._guard, args=(self._photo,), name="photo", daemon=True).start()

    def _photo(self) -> None:
        at = self.photo_at
        while (left := at - time.perf_counter()) > 0:
            if self.ending.wait(min(left, 0.2)) or self.photo_at != at:
                return
            tell(type="state", what="room", state="wait", left=int(left) + 1)
        self.room.photograph()
        for _ in range(100):                                                                   # twenty pictures need less than a second
            if self.ending.wait(0.05):
                if not self.room.ready:                                                        # half a photograph must not be completed when the camera is on again and somebody sits there
                    self.room.forget()
                return
            if self.photo_at != at:
                return
            if self.room.ready:
                break
        somebody = self.room.ready and self.room.presenter > 0.08
        if somebody or not self.room.ready:
            self.room.forget()
        tell(type="state", what="room", state="person" if somebody else "ready" if self.room.ready else "failed")

    # --- threads
    def _guard(self, work) -> None:
        try:
            work()
        except Exception as exc:
            log.exception("live work stopped")
            tell(type="state", what="session", state="failed", detail=str(exc)[:300])

    def _sound(self, position: int, block: np.ndarray) -> None:
        for name in ("record", "camera", "broadcast"):
            s = self.sinks.get(name)
            if s is not None:
                s.audio(position, block)

    def _mattes(self) -> None:
        """First half: camera picture and matte."""
        seen, held = 0, 0.0
        while not self.ending.is_set():
            pic = self.camera.next(seen, 0.25)
            if pic is None:
                now = time.perf_counter()
                if self.camera.state != "on" and now - held > 0.2:                             # camera unplugged: recording and broadcast go on with the last picture
                    held = now
                    self._pass((now, None))
                continue
            self.skipped += max(0, pic.n - seen - 1) if seen else 0
            seen, begin = pic.n, time.perf_counter()
            shot, rgb = self.blend.camera(pic.nv12, pic.full_range, pic.bt709)
            self._pass((pic.t, pic, shot, self.net.step(rgb), begin, rgb))

    def _pass(self, item) -> None:
        while not self.ending.is_set():
            try:
                return self.half.put(item, timeout=0.25)
            except queue.Full:
                continue

    def _pictures(self) -> None:
        """Second half: presenter and studio together, then to everybody who wants the picture."""
        version, slot, last, size = -1, 0, None, self.w * self.h * 3 // 2
        while not self.ending.is_set():
            try:
                t, pic, *rest = self.half.get(timeout=0.25)
            except queue.Empty:
                continue
            if self.feed.picture is None:
                continue
            if pic is None:
                if last is not None:
                    self._give(t, last, None)
                continue
            if self.feed.version != version:
                version = self.feed.version
                self.blend.set_studio(self.feed.picture)
            shot, matte, begin, rgb = rest
            out = last = self.blend.finish(shot, self.room(rgb, matte), self.look, self.feed.studio)
            end = time.perf_counter()
            self._give(t, out, pic.nv12)
            if self.memory is not None:
                np.frombuffer(self.memory.buf, np.uint8, size, slot * size)[:] = out.ravel()
                tell(type="picture", slot=slot)
                slot = (slot + 1) % SLOTS
            self.times.append((end - begin, end - t))
            self.stamps.append(end)

    def _give(self, t: float, out: np.ndarray, camera: np.ndarray | None) -> None:
        for name in ("record", "broadcast", "virtual"):
            s = self.sinks.get(name)
            if s is not None:
                s.video(t, out)
        raw = self.sinks.get("camera")
        if raw is not None and camera is not None and (camera.shape[1], camera.shape[0] * 2 // 3) == raw.size:
            raw.video(t, camera)

    def _report(self) -> None:
        n, sent, before = 0, 0, time.perf_counter()
        seen: deque = deque(maxlen=5)
        while not self.ending.wait(0.1):
            n += 1
            tell(type="level", value=round(self.mic.level, 4), muted=self.mic.muted)
            if n % 5:
                continue
            self.camera.watch()
            now = time.perf_counter()
            stamps = [s for s in list(self.stamps) if now - s < 2]
            fps = (len(stamps) - 1) / (stamps[-1] - stamps[0]) if len(stamps) > 2 else 0.0
            seen.append((now, self.camera.count + self.camera.late))
            times = list(self.times)
            rec, live = self.sinks.get("record"), self.sinks.get("broadcast")
            d = dict(type="numbers", fps=round(fps, 1), work_ms=round(float(np.median([t[0] for t in times])) * 1000, 1) if times else 0,
                     delay_ms=round(float(np.median([t[1] for t in times])) * 1000) if times else 0, skipped=self.skipped, camera=self.camera.size,
                     camera_fps=round((seen[-1][1] - seen[0][1]) / (now - seen[0][0]), 1) if len(seen) > 2 else 30.0)
            if rec is not None:
                d.update(record_s=rec.pictures / FPS, record_bytes=rec.bytes, record_dropped=rec.dropped)
                if n % 50 == 0 and shutil.disk_usage(Path(rec.target).parent).free < MIN_FREE:
                    tell(type="problem", key="live_err_disk")
                    threading.Thread(target=self.record_stop, daemon=True).start()
            if live is not None:
                d.update(live_s=live.pictures / FPS, live_dropped=live.dropped, live_breaks=live.breaks,
                         live_mbit=round(max(0, live.bytes - sent) * 8 / 1e6 / max(0.1, now - before), 2))
                sent = live.bytes
            before = now
            tell(**d)

    # --- recording, broadcast, virtual camera
    def _add(self, name: str, sink) -> None:
        sink.start()
        self.sinks[name] = sink

    def record(self, d: dict) -> None:
        if "record" in self.sinks:
            return
        folder = Path(d["path"]).parent
        folder.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(folder).free < MIN_FREE * 2:
            tell(type="problem", key="live_err_disk")
            return
        rate = int(d.get("bitrate", 20 if self.h >= 1080 else 10) * 1e6)
        say = lambda s, detail="": tell(type="state", what="record", state=s, detail=detail[:300], path=d["path"])
        if d.get("camera_path") and self.camera.size[0]:
            self._add("camera", Sink(d["camera_path"], self.camera.size, rate, self.epoch, on_state=lambda s, detail="": s == "failed" and tell(type="problem", key="live_err_raw", detail=detail[:300])))
        self._add("record", Sink(d["path"], (self.w, self.h), rate, self.epoch, on_state=say))

    def record_stop(self) -> None:
        both = [self.sinks.pop(n, None) for n in ("record", "camera")]
        for s in both:
            if s is not None and not s.finish():
                log.error("%s did not end in time", s.target)

    def broadcast(self, d: dict) -> None:
        if "broadcast" in self.sinks:
            return
        key = d["key"]
        remember_secret(key)
        address = d["address"].rstrip("/") + "/" + key
        say = lambda s, detail="": tell(type="state", what="broadcast", state=s, detail=detail[:300])
        self._add("broadcast", Sink(address, (self.w, self.h), int(float(d["bitrate"]) * 1e6), self.epoch, True, say, hide=key))

    def broadcast_stop(self) -> None:
        s = self.sinks.pop("broadcast", None)
        if s is not None:
            s.finish(12)

    def virtual(self, d: dict) -> None:
        old = self.sinks.pop("virtual", None)
        if old is not None:
            old.finish()
        if d.get("on"):
            self._add("virtual", VirtualCamera(d["helper"], lambda s, detail="": tell(type="state", what="virtual", state=s, detail=detail[:300]), tuple(d.get("extra", ()))))

    def stop(self) -> None:
        self.record_stop()
        self.broadcast_stop()
        self.virtual({})
        self.ending.set()
        self.camera.stop()
        self.mic.stop()
        begin, took = time.perf_counter(), []
        for t in (*self.workers, self.camera, self.mic):
            t.join(6)
            took.append(f"{t.name} {time.perf_counter() - begin:.2f}{' still running' if t.is_alive() else ''}")
        log.info("stopped, seconds: %s", ", ".join(took))
        self.feed.close()
        if self.memory is not None:
            try:
                self.memory.close()
            except BufferError:
                pass
        tell(type="state", what="session", state="off")


def report_devices() -> None:
    try:
        tell(type="devices", **list_devices())
    except Exception:
        log.exception("devices")
        tell(type="devices", cameras=[], microphones=[])


def main(log_dir: str, models: str) -> int:
    die_together()
    install_redaction()
    setup_logging(Path(log_dir), "live")
    import faulthandler
    faulthandler.enable(open(Path(log_dir) / "live_crash.log", "a", encoding="utf-8"))
    import av
    av.logging.set_level(None)                                                                 # FFmpeg messages could contain the address of the broadcast
    cv2.setNumThreads(4)
    sys.setswitchinterval(0.001)                                                               # many short waits: hand over between threads quickly
    try:
        import psutil
        psutil.Process().nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)                              # a broadcast must not stutter because another program is busy
    except Exception as exc:
        log.info("priority unchanged: %s", exc)
    session: Session | None = None
    engines = Engines(models)
    threading.Thread(target=pick_encoder, daemon=True).start()
    tell(type="hello")
    for line in sys.stdin:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        what = d.pop("cmd", "")
        try:
            if what == "devices":
                threading.Thread(target=report_devices, name="devices", daemon=True).start()   # a driver may take its time: no command waits for it
            elif what == "warm":
                if session is None:
                    engines.warm(int(d.get("height", 1080)), d.get("quality", "exact"))
            elif what == "start":
                if session:
                    session.stop()
                    session = None
                keep_awake(True)
                session = Session(d, engines)
                tell(type="state", what="session", state="on", quality=session.quality, width=session.w, height=session.h, device=session.net.device_name)
            elif what == "stop":
                if session:
                    session.stop()
                    session = None
                keep_awake(False)
            elif what == "quit":
                break
            elif session and what in ("set", "record", "broadcast", "virtual"):
                getattr(session, what)(d)
            elif session and what == "room":
                session.photo(d)
            elif session and what in ("record_stop", "broadcast_stop"):
                getattr(session, what)()
        except Exception as exc:
            log.exception("command %s", what)
            from .blend import NoGraphics
            if what == "start":
                tell(type="state", what="session", state="failed", detail=str(exc)[:300], key="live_err_gpu" if isinstance(exc, NoGraphics) else "live_err_start")
            else:
                tell(type="problem", key="err_unexpected", detail=str(exc)[:300])
    if session:
        session.stop()
    tell(type="bye")                                                                           # all files are finished; the rest is only memory
    return 0
