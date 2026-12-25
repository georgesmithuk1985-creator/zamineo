"""Cameras through Media Foundation, the way Windows itself uses them: a camera that another program is using can be used too.

DirectShow (FFmpeg) needs a camera for itself alone. The Windows camera service hands one camera to several programs when a
program asks for it in shared mode; the picture size then belongs to the program that came first. Plain ctypes: nothing to install."""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
import uuid
from ctypes import POINTER, byref, c_int32, c_int64, c_uint32, c_uint64, c_void_p, c_wchar_p
from dataclasses import dataclass

log = logging.getLogger("printivo.live")


def _guid(text: str):
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


SOURCE_TYPE = _guid("c60ac5fe-252a-478f-a0ef-bc8fa5f7cad3")
VIDEO_CAPTURE = _guid("8ac3587a-4ae7-42d8-99e0-0a6013eef90f")
FRIENDLY_NAME = _guid("60d0e559-52f8-4fa2-bbce-acdb34a8ec01")
SYMBOLIC_LINK = _guid("58f0aad8-22bf-4f8a-bb3d-d2c4978c6e2f")
SHARE_MODE = _guid("44d1a9bc-2999-4238-ae43-0730ceb2ab1b")
SUBTYPE = _guid("f7e34c9a-42e8-4714-b74b-cb29d72c35e5")
FRAME_SIZE = _guid("1652c33d-d6b2-4012-b834-72030849a37d")
FRAME_RATE = _guid("c459a2e8-3d2c-4e44-b132-fee5156c7bb0")
STRIDE = _guid("644b4e48-1e02-4516-b0eb-c01ca9d49ac6")
RANGE = _guid("c21b8ee5-b956-4071-8daf-325edf5cab11")
MATRIX = _guid("3e23d450-2c75-4d25-a00e-b91670d12327")
DISCONNECT = _guid("56b67165-219e-456d-a22e-2d3004c7fe56")
MEDIA_SOURCE = _guid("279a808d-aec7-40c8-9c6b-a6b492c78a66")
FIRST_VIDEO, ANY = 0xFFFFFFFC, 0xFFFFFFFE
ERROR, END, NATIVE_CHANGED, CURRENT_CHANGED = 1, 2, 0x10, 0x20
FORMATS = ("MJPG", "NV12", "YUY2")                           # what the program can read, best first
DENIED = 0x80070005                                          # the privacy settings of Windows


class MFError(OSError):
    def __init__(self, what: str, code: int):
        super().__init__(f"{what}: 0x{code & 0xFFFFFFFF:08X}")
        self.code = code & 0xFFFFFFFF


def _check(what: str, code: int) -> None:
    if code < 0:
        raise MFError(what, code)


class Com:
    """A COM pointer: call(number in the table, types, values)."""

    def __init__(self, pointer: c_void_p | None = None):
        self.p = pointer or c_void_p()

    def call(self, index: int, types: tuple, *values) -> int:
        table = ctypes.cast(self.p, POINTER(POINTER(c_void_p))).contents
        return ctypes.WINFUNCTYPE(c_int32, c_void_p, *types)(table[index])(self.p, *values)

    def __bool__(self) -> bool:
        return bool(self.p.value)

    def release(self) -> None:
        if self.p.value:
            self.call(2, ())
            self.p = c_void_p()


class Attributes(Com):
    """IMFAttributes, also the start of IMFActivate, IMFMediaType and IMFSample."""

    @classmethod
    def new(cls, room: int = 4) -> "Attributes":
        a = cls()
        _check("MFCreateAttributes", ctypes.windll.mfplat.MFCreateAttributes(byref(a.p), c_uint32(room)))
        return a

    def number(self, key, default: int = 0) -> int:
        v = c_uint32()
        return v.value if self.call(7, (c_void_p, c_void_p), key, byref(v)) >= 0 else default

    def pair(self, key) -> tuple[int, int]:
        v = c_uint64()
        self.call(8, (c_void_p, c_void_p), key, byref(v))
        return v.value >> 32, v.value & 0xFFFFFFFF

    def guid(self, key) -> bytes:
        v = (ctypes.c_ubyte * 16)()
        self.call(10, (c_void_p, c_void_p), key, v)
        return bytes(v)

    def text(self, key) -> str:
        p, n = c_void_p(), c_uint32()
        if self.call(13, (c_void_p, c_void_p, c_void_p), key, byref(p), byref(n)) < 0:
            return ""
        try:
            return ctypes.wstring_at(p.value, n.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(p)

    def set_number(self, key, value: int) -> None:
        _check("SetUINT32", self.call(21, (c_void_p, c_uint32), key, value))

    def set_guid(self, key, value) -> None:
        _check("SetGUID", self.call(24, (c_void_p, c_void_p), key, value))

    def set_text(self, key, value: str) -> None:
        _check("SetString", self.call(25, (c_void_p, c_wchar_p), key, value))


class running:
    """Every thread that uses cameras needs COM and Media Foundation for itself."""

    def __enter__(self):
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        _check("MFStartup", ctypes.windll.mfplat.MFStartup(c_uint32(0x00020070), c_uint32(0)))
        return self

    def __exit__(self, *_):
        ctypes.windll.mfplat.MFShutdown()
        ctypes.windll.ole32.CoUninitialize()


def _request(link: str = "") -> Attributes:
    a = Attributes.new()
    a.set_guid(SOURCE_TYPE, VIDEO_CAPTURE)
    if link:
        a.set_text(SYMBOLIC_LINK, link)
    return a


def list_cameras() -> list[dict]:
    """[{"link", "name"}]. Reading the list does not switch a camera on."""
    if sys.platform != "win32":
        return []
    out = []
    with running():
        wish, found, count = _request(), c_void_p(), c_uint32()
        try:
            _check("MFEnumDeviceSources", ctypes.windll.mf.MFEnumDeviceSources(wish.p, byref(found), byref(count)))
            for k in range(count.value):
                one = Attributes(c_void_p(ctypes.cast(found, POINTER(c_void_p))[k]))
                out.append(dict(link=one.text(SYMBOLIC_LINK), name=one.text(FRIENDLY_NAME)))
                one.release()
            ctypes.windll.ole32.CoTaskMemFree(found)
        finally:
            wish.release()
    return out


def same_device(link: str) -> str:
    """The part of a device path that DirectShow and Media Foundation share."""
    return link.lower().replace("@device_pnp_", "").split("#{")[0]


@dataclass(frozen=True)
class Format:
    kind: str                        # NV12, MJPG, YUY2
    w: int
    h: int
    fps: float
    stride: int
    full: bool
    matrix: int                      # 1 = BT.709, 2 = BT.601, 0 = not said

    @staticmethod
    def of(t: Attributes) -> "Format":
        w, h = t.pair(FRAME_SIZE)
        a, b = t.pair(FRAME_RATE)
        stride = ctypes.c_int32(t.number(STRIDE)).value
        return Format(t.guid(SUBTYPE)[:4].decode("latin1"), w, h, a / max(1, b), stride, t.number(RANGE) == 1, t.number(MATRIX))


def best(formats: list[Format], height: int) -> int | None:
    """Number of the format that fits best: at least 24 pictures a second, the wished height or the nearest one."""
    usable = [(n, f) for n, f in enumerate(formats) if f.kind in FORMATS and f.w and f.h]
    if not usable:
        return None

    def cost(item):
        n, f = item
        return (f.fps < 23.9, abs(f.w / f.h - 16 / 9) > 0.02, f.h > height and f.h - height > 0, abs(f.h - height), f.fps > 31, abs(f.fps - 30), FORMATS.index(f.kind))
    return min(usable, key=cost)[0]


class Reader:
    """An open camera. read() gives (format, time in seconds, bytes) or None when there was no picture this time."""

    def __init__(self, link: str, height: int, shared: bool):
        self.source, self.reader, self.format, self.shared = Com(), Com(), None, shared
        self.lock = threading.Lock()
        a = _request(link)
        if shared:
            a.set_number(SHARE_MODE, 1)
        options = Attributes.new()
        options.set_number(DISCONNECT, 1)
        try:
            _check("camera", ctypes.windll.mf.MFCreateDeviceSource(a.p, byref(self.source.p)))
            _check("reader", ctypes.windll.mfreadwrite.MFCreateSourceReaderFromMediaSource(self.source.p, options.p, byref(self.reader.p)))
            self.reader.call(4, (c_uint32, c_int32), ANY, 0)                                   # a camera may have more streams: only the picture
            _check("stream", self.reader.call(4, (c_uint32, c_int32), FIRST_VIDEO, 1))
            self.formats = self._list()
            wish = best(self.formats, height)
            if not shared and wish is not None:
                t = Attributes()
                _check("format", self.reader.call(5, (c_uint32, c_uint32, c_void_p), FIRST_VIDEO, wish, byref(t.p)))
                try:
                    _check("set format", self.reader.call(7, (c_uint32, c_void_p, c_void_p), FIRST_VIDEO, None, t.p))
                finally:
                    t.release()
            self._look()
        except Exception:
            self.close()
            raise
        finally:
            a.release()
            options.release()

    def _list(self) -> list[Format]:
        out = []
        while len(out) < 400:
            t = Attributes()
            if self.reader.call(5, (c_uint32, c_uint32, c_void_p), FIRST_VIDEO, len(out), byref(t.p)) < 0:
                return out
            out.append(Format.of(t))
            t.release()
        return out

    def _look(self) -> None:
        t = Attributes()
        _check("current format", self.reader.call(6, (c_uint32, c_void_p), FIRST_VIDEO, byref(t.p)))
        self.format = Format.of(t)
        t.release()

    def read(self):
        flags, at, sample = c_uint32(), c_int64(), Attributes()
        code = self.reader.call(9, (c_uint32, c_uint32, c_void_p, c_void_p, c_void_p, c_void_p), FIRST_VIDEO, 0, None, byref(flags), byref(at), byref(sample.p))
        try:
            _check("picture", code)
            if flags.value & (ERROR | END):
                raise MFError("camera ended", code)
            if flags.value & (NATIVE_CHANGED | CURRENT_CHANGED):                               # the first program chose another size
                self._look()
            if not sample:
                return None
            buffer = Com()
            _check("buffer", sample.call(41, (c_void_p,), byref(buffer.p)))
            data, size = c_void_p(), c_uint32()
            try:
                _check("lock", buffer.call(3, (c_void_p, c_void_p, c_void_p), byref(data), None, byref(size)))
                try:
                    return self.format, at.value / 1e7, ctypes.string_at(data.value, size.value)
                finally:
                    buffer.call(4, ())
            finally:
                buffer.release()
        finally:
            sample.release()

    def interrupt(self) -> None:
        """From another thread: a read() that waits for a picture ends with an error."""
        with self.lock:
            if self.source:
                self.source.call(12, ())

    def close(self) -> None:
        self.interrupt()
        with self.lock:
            self.reader.release()
            self.source.release()
