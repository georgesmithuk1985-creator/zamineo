"""What keeps the window quick when the computer is busy or the data drive is slow."""
from __future__ import annotations

import ctypes
import json
import logging
import sys
import threading

from ..core.store import Store

log = logging.getLogger("printivo.app")


def quick_process() -> None:
    """The window goes before other work and is never slowed down to save energy. It needs little time itself; the heavy
    work runs in helper programs with their own priority."""
    if sys.platform != "win32":
        return
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    me = ctypes.c_void_p(k.GetCurrentProcess())
    k.SetPriorityClass(me, 0x8000)                           # above normal
    state = (ctypes.c_ulong * 3)(1, 1, 0)                    # version, "execution speed" is decided here, no throttling
    k.SetProcessInformation(me, 4, ctypes.byref(state), ctypes.sizeof(state))


class QuickStore(Store):
    """The library as the window uses it: settings are read from memory and written by a thread of their own, so that no
    click waits for the drive. Only the window writes settings; the helper programs get what they need with their job."""

    def __init__(self, path=None):
        super().__init__(path)
        self._values = super().all_settings()
        self._new: dict[str, str] = {}
        self._cond, self._ending, self._busy = threading.Condition(), False, False
        self._writer = threading.Thread(target=self._write_later, name="settings", daemon=True)
        self._writer.start()

    def get_setting(self, key: str, default=None):
        with self._cond:
            text = self._values.get(key, _NOTHING)
        return default if text is _NOTHING else json.loads(json.dumps(text))       # a copy: a caller may change it

    def set_setting(self, key: str, value) -> None:
        value = json.loads(json.dumps(value, ensure_ascii=False))
        with self._cond:
            if key in self._values and self._values[key] == value and key not in self._new:
                return
            self._values[key] = self._new[key] = value
            self._cond.notify_all()

    def all_settings(self) -> dict:
        with self._cond:
            return json.loads(json.dumps(self._values))

    def _write_later(self) -> None:
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._new or self._ending)
                if not self._new:
                    return
                now, self._new, self._busy = self._new, {}, True
            try:
                with self.transaction():
                    for key, value in now.items():
                        super().set_setting(key, value)
            except Exception:
                log.exception("settings could not be saved")
                with self._cond:
                    self._new = {**now, **self._new}         # nothing is lost: again in a moment
                    self._busy = False
                    if self._ending:
                        return
                    self._cond.wait(3)
                continue
            with self._cond:
                self._busy = False
                self._cond.notify_all()

    def flush(self, seconds: float = 10) -> bool:
        with self._cond:
            return self._cond.wait_for(lambda: not self._new and not self._busy, seconds)

    def close(self) -> None:
        self.flush()
        with self._cond:
            self._ending = True
            self._cond.notify_all()
        self._writer.join(5)
        super().close()


_NOTHING = object()
