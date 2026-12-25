"""Camera and microphone. Every picture and every block of sound gets a time from the same clock when it arrives, so the
delay of the picture work never moves the sound against the picture."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import numpy as np

from . import mf

log = logging.getLogger("printivo.live")
RATE = 48000
LATE = 0.15                          # seconds
SILENT = 4.0                         # seconds without a picture until a camera is opened again
FASTEST = 0.008                      # seconds; a virtual camera was seen that sends 400 pictures a second
AGAIN = 0.7                          # seconds until a camera that did not open is tried again
SIZES = ((1920, 1080), (1280, 720), (640, 480))


def list_devices() -> dict:
    """{"cameras": [{id, name}], "microphones": [...]}. Reading the list does not switch a camera on."""
    import av
    out = {"cameras": [], "microphones": []}
    for d in av.device.enumerate_input_devices("dshow"):
        item = {"id": d.name, "name": d.description or d.name}
        if "video" in d.media_types:
            out["cameras"].append(item)
        if "audio" in d.media_types:
            out["microphones"].append(item)
    return out


@dataclass
class Picture:
    n: int
    t: float                         # when it was taken, on the clock of perf_counter()
    nv12: np.ndarray
    full_range: bool
    bt709: bool


class Camera(threading.Thread):
    """Keeps only the newest picture. A camera that is unplugged is opened again as soon as it is back.
    A name "file:C:/clip.mp4" plays a clip in real time and is used by the tests."""

    def __init__(self, name: str, height: int = 1080, on_state=lambda state, detail="": None):
        super().__init__(name="camera", daemon=True)
        self.device, self.height, self.on_state = name, height, on_state
        self.cond, self.ending = threading.Condition(), threading.Event()
        self.latest: Picture | None = None
        self.count, self.late, self.size, self.state = 0, 0, (0, 0), ""
        self.reader: mf.Reader | None = None
        self.shared, self.last = False, time.perf_counter()                                   # shared: another program chose the size

    def _state(self, state: str, detail: str = "") -> None:
        if state != self.state:
            self.state = state
            self.on_state(state, detail)

    def _open(self):
        import av
        if self.device.startswith("file:"):
            return av.open(self.device[5:])
        last = None
        for size in [s for s in SIZES if s[1] <= self.height] + [None]:                       # the last try takes what the camera gives
            options = {"rtbufsize": "64M", **({"video_size": "%dx%d" % size, "framerate": "30"} if size else {})}
            try:
                return av.open("video=" + self.device, format="dshow", container_options=options, timeout=(10, 5))
            except Exception as exc:
                last = exc
            if self.ending.is_set():
                break
        raise last or OSError("stopped")

    @staticmethod
    def _frames(box, stream, single: bool, late):
        for packet in box.demux(stream):
            now = time.perf_counter()
            if single and packet.pts is not None and late(float(packet.pts * packet.time_base)):
                continue
            for frame in packet.decode():
                yield frame, now

    def _link(self) -> str:
        """The same camera in Media Foundation, or "": a few virtual cameras exist only in DirectShow."""
        if self.device.startswith("file:"):
            return ""
        try:
            here = mf.same_device(self.device)
            return next((c["link"] for c in mf.list_cameras() if mf.same_device(c["link"]) == here), "")
        except Exception as exc:
            log.info("media foundation: %s", exc)
            return ""

    def _open_windows(self, link: str):
        """Alone first, because then the size can be chosen. When another program already uses the camera: together with it."""
        last: Exception = OSError("stopped")
        for shared in (False, True):
            reader = None
            try:
                self.last = time.perf_counter()
                reader = self.reader = mf.Reader(link, self.height, shared)
                end = time.perf_counter() + 6
                while time.perf_counter() < end and not self.ending.is_set():
                    first = reader.read()
                    if first:
                        self.shared = shared
                        log.info("camera open, %s: %s", "together with another program" if shared else "alone", first[0])
                        return reader
                last = OSError("the camera sends no picture")
            except OSError as exc:
                last = exc
            if reader is not None:
                self.reader = None
                reader.close()
            if self.ending.is_set():
                break
        raise last

    def _read_windows(self, link: str) -> None:
        import av
        with mf.running():
            reader = self._open_windows(link)
            shape, codec, clock = reader.format, None, None
            try:
                while not self.ending.is_set():
                    got = reader.read()
                    now = time.perf_counter()
                    if got is None:
                        continue
                    form, at, data = got
                    if (form.kind, form.w, form.h) != (shape.kind, shape.w, shape.h):          # the other program changed the size or left: choose again
                        return
                    clock = now - at if clock is None or abs(now - at - clock) > 5 else min(clock + 0.0002, now - at)
                    if now - at - clock > LATE:
                        self.late += 1
                        continue
                    if form.kind == "MJPG":
                        codec = codec or av.CodecContext.create("mjpeg", "r")
                        try:
                            frames = codec.decode(av.Packet(data))
                        except av.FFmpegError:                                                # a damaged picture: the next one is 33 ms away
                            continue
                    else:
                        frames = [self._raw(form, data)]
                    for frame in frames:
                        if frame is not None:
                            full = form.kind == "MJPG" or form.full
                            self._take(frame, at + clock, full, form.matrix == 1 if form.matrix else None)
            finally:
                self.reader = None
                reader.close()

    @staticmethod
    def _raw(form, data: bytes):
        """An uncompressed picture as a frame of FFmpeg; lines may be longer than the picture."""
        import av
        rows, wide = (form.h * 3 // 2, form.w) if form.kind == "NV12" else (form.h, form.w * 2)
        line = abs(form.stride) or len(data) // rows
        if line < wide or len(data) < line * rows:
            return None
        picture = np.frombuffer(data, np.uint8, line * rows).reshape(rows, line)[:, :wide]
        if form.kind == "NV12":
            return av.VideoFrame.from_ndarray(np.ascontiguousarray(picture), format="nv12")
        return av.VideoFrame.from_ndarray(np.ascontiguousarray(picture).reshape(form.h, form.w, 2), format="yuyv422")

    def _take(self, frame, when: float, full: bool, bt709: bool | None) -> None:
        w, h = frame.width // 2 * 2, frame.height // 2 * 2
        rng = "JPEG" if full else "MPEG"                                                       # same range in and out: only the layout changes here, the graphics card does the colours
        data = frame.to_ndarray(format="nv12", width=w, height=h, src_color_range=rng, dst_color_range=rng)
        with self.cond:
            self.count += 1
            self.size, self.last = (w, h), time.perf_counter()
            self.latest = Picture(self.count, when, data, full, (not full and h >= 720) if bt709 is None else bt709)
            self.cond.notify_all()
        self._state("on")

    def watch(self) -> None:
        """Called now and then: a camera that says nothing and reports no error is opened again."""
        if self.reader is not None and time.perf_counter() - self.last > SILENT:
            self.last = time.perf_counter()
            log.info("the camera is silent")
            self.wake()

    def wake(self) -> None:
        """Ends a wait for a picture."""
        reader = self.reader
        if reader is not None:
            reader.interrupt()

    def _read(self) -> None:
        link = self._link()
        if link:
            return self._read_windows(link)
        with self._open() as box:
            stream = box.streams.video[0]
            stream.codec_context.thread_count = 1                                             # more threads would add delay
            clip, start, clock = self.device.startswith("file:"), time.perf_counter(), None      # clock: from the time of the camera to our time
            single = stream.codec_context.name in ("mjpeg", "rawvideo")                       # every packet is a whole picture
            for frame, now in self._frames(box, stream, single, lambda at: clock is not None and time.perf_counter() - at - clock > LATE):
                if self.ending.is_set():
                    return
                at = float(frame.time or 0)
                if clip:
                    clock = start - at if clock is None else clock
                    if self.ending.wait(max(0.0, at + clock - time.perf_counter())):
                        return
                    now = time.perf_counter()
                else:                                                                         # the quickest picture shows the real difference; +0.2 ms lets it follow slow drift
                    clock = now - at if clock is None or abs(now - at - clock) > 5 else min(clock + 0.0002, now - at)
                when = at + clock
                if now - when > LATE:                                                         # it waited too long in the queue: show the present, not the past
                    self.late += 1
                    continue
                if not clip and now - self.last < FASTEST:
                    continue
                full = frame.format.name.startswith("yuvj") or int(frame.color_range) == 2
                space = int(frame.colorspace)
                self._take(frame, when, full, None if space == 2 else space == 1)

    def run(self) -> None:
        while not self.ending.is_set():
            detail = "ended"
            try:
                self._read()
            except Exception as exc:
                detail = str(exc)
                log.info("camera: %s", detail[:300])
            if self.ending.is_set():
                break
            if detail == "ended" and (self.device.startswith("file:") or self.count):         # clip from the beginning; camera with a new size
                continue
            self._state("lost" if self.count else "failed", detail)
            self.ending.wait(AGAIN)

    def next(self, after: int, timeout: float) -> Picture | None:
        """The newest picture if it is newer than number `after`."""
        with self.cond:
            self.cond.wait_for(lambda: self.latest is not None and self.latest.n != after, timeout)
            return self.latest if self.latest is not None and self.latest.n != after else None

    def stop(self) -> None:
        self.ending.set()
        with self.cond:
            self.cond.notify_all()
        late = threading.Timer(0.5, self.wake)                                                 # only when it still waits for a picture
        late.daemon = True
        late.start()


def soft_limit(x: np.ndarray) -> np.ndarray:
    """Loud peaks are rounded off instead of cut."""
    over = np.abs(x) > 0.8
    if over.any():
        x = x.copy()
        x[over] = np.sign(x[over]) * (0.8 + 0.2 * np.tanh((np.abs(x[over]) - 0.8) / 0.2))
    return x


def stretch(block: np.ndarray, samples: int) -> np.ndarray:
    n = block.shape[1]
    if samples == n:
        return block
    at = np.linspace(0, n - 1, samples)
    return np.stack([np.interp(at, np.arange(n), c) for c in block]).astype(np.float32)


class Microphone(threading.Thread):
    """Calls sink(position, block) with blocks of stereo float32 that follow each other without a gap. Position counts samples from
    `epoch`. Without a microphone, or when it is unplugged, silence follows: a broadcast needs sound without a hole."""

    def __init__(self, name: str, epoch: float, sink, on_state=lambda state, detail="": None):
        super().__init__(name="microphone", daemon=True)
        self.device, self.epoch, self.sink, self.on_state = name, epoch, sink, on_state
        self.gain, self.muted, self.delay = 1.0, False, 0.0                                   # delay in seconds, + = sound later
        self.level, self.state, self.pos, self._delay = 0.0, "", 0, 0.0
        self.ending = threading.Event()

    def _state(self, state: str, detail: str = "") -> None:
        if state != self.state:
            self.state = state
            self.on_state(state, detail)

    def _now(self) -> int:
        return int((time.perf_counter() - self.epoch) * RATE)

    def _send(self, block: np.ndarray) -> None:
        if block.shape[1]:
            self.sink(self.pos, block)
            self.pos += block.shape[1]

    def _fill(self, until: int) -> None:
        while self.pos < until:
            self._send(np.zeros((2, min(RATE // 10, until - self.pos)), np.float32))

    def _silence(self, seconds: float) -> None:
        end = time.perf_counter() + seconds
        self.level = 0.0
        while time.perf_counter() < end and not self.ending.is_set():
            self._fill(self._now())
            self.ending.wait(0.03)

    def _blocks(self):
        import av
        clip = self.device.startswith("file:")
        box = av.open(self.device[5:]) if clip else av.open("audio=" + self.device, format="dshow", container_options={"audio_buffer_size": "30"}, timeout=(10, 5))
        with box:
            tune = av.AudioResampler(format="fltp", layout="stereo", rate=RATE)
            start, done = time.perf_counter(), 0
            for frame in box.decode(audio=0):
                for part in tune.resample(frame):
                    data = part.to_ndarray()
                    done += data.shape[1]
                    if clip:
                        self.ending.wait(max(0.0, start + done / RATE - time.perf_counter()))
                    if self.ending.is_set():
                        return
                    yield data

    def _capture(self) -> None:
        settle, drift = time.perf_counter() + 0.4, None                                       # what was waiting in the driver is thrown away
        for data in self._blocks():
            n = data.shape[1]
            begin = self._now() - n + int(self.delay * RATE)
            if time.perf_counter() < settle:
                self._fill(begin)
                continue
            self._state("on")
            if drift is None or self._delay != self.delay or abs(begin - self.pos) > RATE // 4:
                self._delay, drift = self.delay, 0.0
                if begin > self.pos:
                    self._fill(begin)
                else:
                    data = data[:, min(n, self.pos - begin):]
            else:                                                                             # the clock of a microphone is never exact
                drift += 0.03 * ((begin - self.pos) - drift)
                if abs(drift) > RATE // 100:
                    data = stretch(data, n + (1 if drift > 0 else -1) * max(1, n // 500))
            data = soft_limit(data * (0.0 if self.muted else self.gain))
            peak = float(np.abs(data).max()) if data.size else 0.0
            self.level = max(peak, self.level * 0.85)
            self._send(data)

    def run(self) -> None:
        while not self.ending.is_set():
            if self.device:
                detail = "ended"
                try:
                    self._capture()
                except Exception as exc:
                    detail = str(exc)
                    log.info("microphone: %s", detail[:300])
                if self.ending.is_set():
                    break
                if not (self.device.startswith("file:") and detail == "ended"):
                    self._state("lost", detail)
                    self._silence(2)
            else:
                self._state("none")
                self._silence(1)

    def stop(self) -> None:
        self.ending.set()
