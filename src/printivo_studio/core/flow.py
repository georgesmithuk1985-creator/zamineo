"""Small helpers for jobs: threaded stages, progress with measured speed, pause and cancel."""
from __future__ import annotations

import json
import logging
import queue
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Iterable, Iterator


log = logging.getLogger("printivo.worker")


class Cancelled(Exception):
    pass


class JobError(Exception):
    """key = text key for the user, detail = technical detail for the log."""

    def __init__(self, key: str, detail: str = ""):
        super().__init__(f"{key}: {detail}")
        self.key, self.detail = key, detail


window_gone = threading.Event()           # nobody listens any more: the window was ended from outside


def emit(**message) -> None:
    if window_gone.is_set():
        return
    try:
        sys.stdout.write(json.dumps(message, ensure_ascii=True) + "\n")
        sys.stdout.flush()
    except (OSError, ValueError):
        window_gone.set()                  # the job saves what it has and ends (Control.stopping)


_job_handle = None


def die_together() -> None:
    """Put this process and all its FFmpeg children in one Windows job: when it ends for any reason, they end too."""
    global _job_handle
    if sys.platform != "win32" or _job_handle:
        return
    import ctypes
    from ctypes import wintypes as w

    class Basic(ctypes.Structure):
        _fields_ = [("t1", ctypes.c_int64), ("t2", ctypes.c_int64), ("LimitFlags", w.DWORD), ("a", ctypes.c_size_t), ("b", ctypes.c_size_t),
                    ("c", w.DWORD), ("d", ctypes.c_size_t), ("e", w.DWORD), ("f", w.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("p", ctypes.c_size_t * 4)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.GetCurrentProcess.restype = w.HANDLE
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    job, info = k.CreateJobObjectW(None, None), Extended()
    info.basic.LimitFlags = 0x2000                       # kill on job close
    if job and k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)) and k.AssignProcessToJobObject(job, k.GetCurrentProcess()):
        _job_handle = job


def keep_awake(on: bool) -> bool:
    """While a job runs Windows does not go to sleep by itself (the screen may switch off). Ends with the process."""
    if sys.platform != "win32":
        return False
    import ctypes
    continuous, system_required = 0x80000000, 0x00000001
    ctypes.windll.kernel32.SetThreadExecutionState.restype = ctypes.c_uint32
    return bool(ctypes.windll.kernel32.SetThreadExecutionState(continuous | (system_required if on else 0)))


class Control:
    """Reads <job>.control: run, pause or cancel. While `soft` is set a cancelled job is not thrown out of its work: the part that
    makes the pictures asks `stopping` and ends, what is under way is finished and saved, and the job goes on there the next time."""

    def __init__(self, path: str | Path | None):
        self.path, self.checked, self.paused_s = Path(path) if path else None, 0.0, 0.0
        self.soft, self.asked, self.stop = False, 0.0, threading.Event()

    def stopping(self) -> bool:
        now = time.monotonic()
        if now - self.asked > 0.3 and not self.stop.is_set():
            self.asked = now
            if window_gone.is_set() or self._read() == "cancel":
                self.stop.set()
        return self.stop.is_set()

    def _read(self) -> str:
        try:
            return self.path.read_text("utf-8").strip() if self.path else "run"
        except OSError:
            return "run"

    def check(self) -> None:
        now = time.monotonic()
        if now - self.checked < 0.4:
            return
        self.checked = now
        word = self._read()
        if word == "pause":
            emit(type="paused", paused=True)
            told = now
            keep_awake(False)
            while (word := self._read()) == "pause" and not window_gone.is_set():
                time.sleep(0.3)
                if time.monotonic() - told > 2.0:                          # fails when the window is gone: a paused job must not stay behind alone
                    told = time.monotonic()
                    emit(type="alive")
            self.paused_s += time.monotonic() - now
            keep_awake(True)
            emit(type="paused", paused=False)
        if word == "cancel" or window_gone.is_set():
            self.stop.set()
        if self.stop.is_set() and not self.soft:
            raise Cancelled()


class Progress:
    """Speed and remaining time come only from frames that were really finished in the last minutes."""

    def __init__(self, control: Control, total: int, done: int = 0, base: float = 0.0, span: float = 1.0):
        self.c, self.total, self.done, self.base, self.span = control, max(1, total), done, base, span
        self.marks = deque(maxlen=400)
        self.last = 0.0
        self.started, self.first, self.running, self.latest = self._now(), done, None, None
        emit(type="progress", done=done, total=self.total, fps=None, eta=None, overall=min(1.0, base + span * done / self.total))      # a continued job shows its place at once

    def _now(self) -> float:
        return time.monotonic() - self.c.paused_s

    def step(self, n: int = 1) -> None:
        self.c.check()
        self.done += n
        now = self._now()
        if self.running is None:
            self.running = (now, self.done)
        self.latest = now
        self.marks.append((now, self.done))
        if now - self.last < 0.35 and self.done < self.total:
            return
        self.last = now
        fps = eta = None
        t0, d0 = self.marks[0]
        if now - t0 > 1.5 and self.done > d0:
            fps = (self.done - d0) / (now - t0)
            eta = (self.total - self.done) / fps
        emit(type="progress", done=self.done, total=self.total, fps=fps, eta=eta,
             overall=min(1.0, self.base + self.span * self.done / self.total))

    @property
    def seconds_per_frame(self) -> float | None:
        """Speed of the work itself, from the first to the last picture: loading the models, repairs and joining happen once,
        so they must not be multiplied by a long video."""
        n = self.done - self.first
        if n >= 30 and self.running:
            return (self.latest - self.running[0]) / (self.done - self.running[1])
        return (self.latest - self.started) / n if n > 0 and self.latest is not None else None


class Memory:
    """Looks after the memory of the computer. Other programs may need so much of it that Windows begins to move memory to the
    drive and everything stands still. Then the job saves its place, gives its memory back and goes on in a smaller way."""

    LOW, ENOUGH = 1.3e9, 2.6e9              # bytes that are free
    AGAIN = 90.0                            # seconds until the next look after a break

    def __init__(self, free: Callable[[], int] | None = None):
        self._free, self.looked, self.quiet_until = free or self._windows, 0.0, 0.0
        self.is_low, self.breaks = False, 0
        self.lean = self._free() < 2 * self.ENOUGH      # shorter queues and fewer decoder threads from the beginning

    @staticmethod
    def _windows() -> int:
        import psutil
        return psutil.virtual_memory().available

    def low(self) -> bool:
        now = time.monotonic()
        if now - self.looked > 1.0 and now > self.quiet_until:
            self.looked = now
            self.is_low = self._free() < self.LOW
        return self.is_low

    def wait(self, control: Control, seconds: float = 60.0) -> None:
        """After the job gave its memory back: until there is room again, but not for ever."""
        self.breaks += 1
        self.lean, end = True, time.monotonic() + seconds
        log.warning("memory is nearly full (%.1f GB free), going on in a smaller way", self._free() / 1e9)
        emit(type="note", key="note_memory", detail="")
        while self._free() < self.ENOUGH and time.monotonic() < end:
            control.check()
            time.sleep(0.5)
        self.is_low, self.quiet_until = False, time.monotonic() + self.AGAIN

    def depth(self, n: int) -> int:
        return 1 if self.lean else n


_END = object()


def stage(source: Iterable, fn: Callable | None = None, depth: int = 3) -> Iterator:
    """Run source (and fn) in its own thread; results stay in order; errors reach the caller; a stopped consumer
    also stops the thread and closes the source, so no decoder keeps running."""
    q: queue.Queue = queue.Queue(depth)
    stop = threading.Event()

    def put(item) -> bool:
        while not stop.is_set():
            try:
                q.put(item, timeout=0.2)
                return True
            except queue.Full:
                continue
        return False

    def work() -> None:
        try:
            for item in source:
                if not put(fn(item) if fn else item):
                    break
            else:
                put(_END)
        except BaseException as exc:              # handed over to the consumer
            put(exc)
        finally:
            close = getattr(source, "close", None)
            if close:
                close()

    t = threading.Thread(target=work, daemon=True)
    t.start()
    try:
        while True:
            item = q.get()
            if item is _END:
                return
            if isinstance(item, BaseException):
                raise item
            yield item
    finally:
        stop.set()
        t.join(timeout=20)
