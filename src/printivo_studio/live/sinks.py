"""Where finished pictures and sound go: a file, a broadcast address or the virtual camera. Each one has its own thread, so a slow
disk or a slow connection never stops the picture."""
from __future__ import annotations

import json
import logging
import queue
import struct
import subprocess
import threading
import time
from fractions import Fraction

import numpy as np

from .devices import RATE

log = logging.getLogger("printivo.live")
FPS = 30
# encoder -> options for a file, options for a broadcast (constant data rate)
ENCODERS = {
    "h264_nvenc": ({"preset": "p5", "rc": "vbr"}, {"preset": "p4", "rc": "cbr"}),
    "h264_amf": ({"usage": "transcoding", "quality": "balanced", "rc": "vbr_peak"}, {"usage": "transcoding", "quality": "balanced", "rc": "cbr"}),
    "h264_qsv": ({"preset": "medium"}, {"preset": "fast"}),
    "h264_mf": ({"hw_encoding": "1", "rate_control": "pc_vbr"}, {"hw_encoding": "1", "rate_control": "cbr"}),
    "libx264": ({"preset": "veryfast"}, {"preset": "veryfast", "nal-hrd": "cbr"}),
}


def _video_stream(box, encoder: str, size: tuple[int, int], bitrate: int, live: bool):
    options = {**ENCODERS[encoder][live], "maxrate": str(bitrate if live else bitrate * 3 // 2), "bufsize": str(bitrate * (1 if live else 2)), "bf": "0"}
    s = box.add_stream(encoder, rate=FPS, options=options)
    c = s.codec_context
    c.width, c.height = size
    c.pix_fmt = "yuv420p" if encoder == "libx264" else "nv12"
    c.bit_rate, c.gop_size, c.time_base = bitrate, FPS * 2, Fraction(1, FPS)
    c.colorspace, c.color_primaries, c.color_trc, c.color_range = 1, 1, 1, 1                   # BT.709, limited range
    return s


def _picture(nv12: np.ndarray, n: int, encoder: str):
    import av
    f = av.VideoFrame.from_numpy_buffer(nv12, format="nv12")                                   # no copy: a copy would hold up all other threads
    f.colorspace, f.color_range = 1, 1
    if encoder == "libx264":
        f = f.reformat(format="yuv420p")
    f.pts, f.time_base = n, Fraction(1, FPS)
    return f


_picked: str | None = None


def pick_encoder() -> str:
    """The first encoder that really makes pictures on this computer; the graphics card is preferred."""
    global _picked
    if _picked is None:
        import av
        for name in ENCODERS:
            try:
                with av.open("nothing", "w", format="null") as box:
                    s = _video_stream(box, name, (1280, 720), 4_000_000, True)
                    got = 0
                    for n in range(4):
                        got += len(s.encode(_picture(np.full((1080, 1280), 90 + n, np.uint8), n, name)))
                    got += len(s.encode(None))
                if got:
                    _picked = name
                    break
            except Exception as exc:
                log.info("encoder %s: %s", name, str(exc)[:120])
        _picked = _picked or "libx264"
        log.info("encoder: %s", _picked)
    return _picked


class Sink(threading.Thread):
    """One recording or one broadcast. `video` and `audio` only put things in a queue."""
    WAITING = 75                     # pictures

    def __init__(self, target: str, size: tuple[int, int], bitrate: int, epoch: float, live: bool = False, on_state=lambda state, detail="": None, hide: str = ""):
        super().__init__(name="broadcast" if live else "recording", daemon=True)
        self.target, self.size, self.bitrate, self.epoch, self.live, self.on_state, self.hide = target, size, bitrate, epoch, live, on_state, hide
        self.q: queue.Queue = queue.Queue()
        self.encoder = pick_encoder()
        self.box = None
        self.dropped = self.pictures = self.bytes = self.breaks = 0
        self.state, self.ending, self.begun = "", threading.Event(), 0.0

    # --- called by the camera and microphone threads
    def video(self, t: float, nv12: np.ndarray) -> None:
        if self.q.qsize() > self.WAITING + 60:                                                 # sound blocks count too, but they are small
            self.dropped += 1
        else:
            self.q.put(("v", t, nv12))

    def audio(self, position: int, block: np.ndarray) -> None:
        self.q.put(("a", position, block))

    def finish(self, wait: float = 20) -> bool:
        self.ending.set()
        self.q.put(None)
        self.join(wait)
        return not self.is_alive()

    # --- own thread
    def _clean(self, exc) -> str:
        text = str(exc)
        return text.replace(self.hide, "***") if self.hide else text                           # FFmpeg puts the whole address, key included, in its errors

    def _state(self, state: str, detail: str = "") -> None:
        if state != self.state:
            self.state = state
            self.on_state(state, detail)

    def _open(self) -> None:
        import av
        if self.live:
            self.box = av.open(self.target, "w", format="flv", container_options={"flvflags": "no_duration_filesize"}, timeout=(10, 10))
        else:
            # written in safe pieces, turned into an ordinary MP4 at the end: a power cut costs a few seconds, not the recording
            self.box = av.open(self.target, "w", format="mp4", container_options={"movflags": "hybrid_fragmented+frag_keyframe", "flush_packets": "1"})
        self.v = _video_stream(self.box, self.encoder, self.size, self.bitrate, self.live)
        self.a = self.box.add_stream("aac", rate=RATE, layout="stereo")
        self.a.codec_context.bit_rate = 160_000 if self.live else 256_000
        self.t0 = self.last = self.last_picture = None
        self.apos, self.early = 1024, []                                                       # the sound encoder puts 1024 samples in front; so both tracks begin at 0
        self.box.start_encoding()                                                              # connects

    def _mux(self, packets) -> None:
        for p in packets:
            self.bytes += p.size
            self.box.mux(p)

    def _video(self, t: float, nv12: np.ndarray) -> None:
        if self.t0 is None:
            self.t0, self.last = t, -1
            self.start_sample = int((t - self.epoch) * RATE)
            self.begun = self.begun or time.time()
            for position, block in self.early:
                self._audio(position, block)
            self.early = []
        due = (t - self.t0) * FPS
        n = self.last + 1 if abs(due - (self.last + 1)) < 0.75 else round(due)                 # steady 30 pictures a second, no flutter
        if n <= self.last:
            return
        for k in range(max(self.last + 1, 0), n if self.last_picture is not None else 0):      # a missing picture is replaced by the one before
            self._mux(self.v.encode(_picture(self.last_picture, k, self.encoder)))
        self._mux(self.v.encode(_picture(nv12, n, self.encoder)))
        self.last, self.last_picture = n, nv12
        self.pictures = n + 1

    def _audio(self, position: int, block: np.ndarray) -> None:
        import av
        if self.t0 is None:
            self.early = [*self.early, (position, block)][-100:]
            return
        at = position - self.start_sample
        if at < self.apos:
            block, at = block[:, self.apos - at:], self.apos
        elif at > self.apos:
            block, at = np.concatenate([np.zeros((2, at - self.apos), np.float32), block], 1), self.apos
        if not block.shape[1]:
            return
        f = av.AudioFrame.from_ndarray(np.ascontiguousarray(block), format="fltp", layout="stereo")
        f.sample_rate, f.pts, f.time_base = RATE, at, Fraction(1, RATE)
        self.apos = at + block.shape[1]
        self._mux(self.a.encode(f))

    def _close(self, flush: bool) -> None:
        box, self.box = self.box, None
        if box is None:
            return
        try:
            if flush:
                self.box = box
                for s in (self.v, self.a):
                    self._mux(s.encode(None))
        finally:
            self.box = None
            box.close()

    def _wait(self, seconds: float) -> bool:
        """Waits and throws away what comes in meanwhile. False: the user has stopped."""
        end = time.perf_counter() + seconds
        while time.perf_counter() < end and not self.ending.is_set():
            try:
                self.q.get(timeout=0.2)
            except queue.Empty:
                pass
        return not self.ending.is_set()

    def _connect(self) -> bool:
        pause = 1.0
        while not self.ending.is_set():
            try:
                self._open()
                while self.live and self.q.qsize() > 30:                                       # start with the present, not with the past
                    if self.q.get_nowait() is None:
                        return False
                self._state("on")
                return True
            except Exception as exc:
                log.warning("%s: %s", self.name, self._clean(exc)[:300])
                try:
                    self._close(False)
                except Exception:
                    pass
                self._state("failed" if not self.live else "retry" if self.pictures else "refused", self._clean(exc))
                if not self.live or not self._wait(pause):
                    return False
                pause = min(pause * 2, 15)
        return False

    def run(self) -> None:
        self._state("connecting" if self.live else "opening")
        if not self._connect():
            self._state("off")
            return
        while True:
            item = self.q.get()
            if item is None:
                break
            try:
                (self._video if item[0] == "v" else self._audio)(item[1], item[2])
            except Exception as exc:
                log.warning("%s interrupted: %s", self.name, self._clean(exc)[:300])
                self.breaks += 1
                try:
                    self._close(False)
                except Exception:
                    pass
                if not self.live:
                    self._state("failed", self._clean(exc))
                    return
                self._state("retry", self._clean(exc))
                if not self._connect():
                    self._state("off")
                    return
        try:
            self._close(True)
        except Exception as exc:
            log.warning("%s, end: %s", self.name, self._clean(exc)[:300])
            if not self.live:
                self._state("failed", self._clean(exc))
                return
        self._state("off")


class VirtualCamera(threading.Thread):
    """Feeds native/bin/ZamineoCamera.exe, which shows the pictures to other programs as the camera "Zamineo Camera"."""

    def __init__(self, helper: str, on_state=lambda state, detail="": None, extra: tuple = ()):
        super().__init__(name="virtual camera", daemon=True)
        self.helper, self.on_state, self.extra = helper, on_state, extra
        self.cond, self.picture, self.ending = threading.Condition(), None, False
        self.used = False

    def video(self, _t: float, nv12: np.ndarray) -> None:
        with self.cond:
            self.picture = nv12
            self.cond.notify()

    def _listen(self, out) -> None:
        for line in out:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            e = d.get("event")
            if e == "in-use":
                self.used = bool(d["value"])
                self.on_state("used" if self.used else "on")
            elif e == "ready":
                self.on_state("on")
            elif e == "not-registered":
                self.on_state("missing")
            elif e == "error":
                self.on_state("failed", f"{d.get('stage')} {d.get('hr')} {d.get('message')}")

    def run(self) -> None:
        from ..media.probe import NO_WINDOW
        try:
            p = subprocess.Popen([self.helper, "vcam", *self.extra], stdin=subprocess.PIPE, stdout=subprocess.PIPE, creationflags=NO_WINDOW)
        except OSError as exc:
            self.on_state("failed", str(exc))
            return
        reader = threading.Thread(target=self._listen, args=(p.stdout,), daemon=True)
        reader.start()
        try:
            while True:
                with self.cond:
                    self.cond.wait_for(lambda: self.picture is not None or self.ending)
                    if self.ending:
                        break
                    pic, self.picture = self.picture, None
                h, w = pic.shape[0] * 2 // 3, pic.shape[1]
                p.stdin.write(struct.pack("<4sIII", b"PVF1", w, h, pic.size))
                p.stdin.write(memoryview(np.ascontiguousarray(pic)).cast("B"))
                p.stdin.flush()
        except OSError:
            log.info("the virtual camera has ended")
        finally:
            try:
                p.stdin.close()
            except OSError:
                pass
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
            reader.join(2)
            self.on_state("off")

    def finish(self, wait: float = 8) -> None:
        with self.cond:
            self.ending = True
            self.cond.notify()
        self.join(wait)
