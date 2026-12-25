"""Streaming decode/encode through FFmpeg pipes. Frames are never all held in RAM."""
from __future__ import annotations

import io
import logging
import os
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path
from typing import Iterator

import numpy as np

from .probe import NO_WINDOW, VideoInfo, start_flags

log = logging.getLogger("printivo.media")
_one_start = True            # False once FFmpeg could not open the graphics chip itself (driver older than Vulkan 1.3)


def color_filter(info: VideoInfo, width: int, height: int) -> str:
    """Scale to the working size; HLG/PQ sources are tone-mapped to BT.709 SDR."""
    if info.is_hdr:
        return (f"libplacebo=w={width}:h={height}:colorspace=bt709:color_primaries=bt709:color_trc=bt709:"
                "range=tv:tonemapping=bt.2390:gamut_mode=perceptual:format=yuv444p10" + shader_cache())
    return f"scale={width}:{height}:flags=lanczos+accurate_rnd+full_chroma_int"


def color_device(info: VideoInfo) -> list[str]:
    """Without this the colour step of HDR films opens the graphics chip twice at every start. Same picture, half the waiting time."""
    return ["-init_hw_device", "vulkan=vk", "-filter_hw_device", "vk"] if info.is_hdr and _one_start else []


def shader_cache() -> str:
    """The colour step of HDR films prepares tables and programs for the graphics chip at every start. They are kept in the settings
    folder: same picture, less work for the processor (docs/en/HARDWARE.md)."""
    from ..core.paths import config_dir
    folder = config_dir() / "shaders"
    name = folder.as_posix()
    if set(name) & set("'[],;\\%"):                                         # signs with a meaning for FFmpeg
        return ""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        old = list(folder.iterdir())
        for f in old if len(old) > 400 else ():                              # some megabytes; it fills itself again
            f.unlink(missing_ok=True)
    except OSError:
        return ""
    return ":shader_cache='" + name.replace(":", "\\:") + "/z_'"


def fit_size(info: VideoInfo, width: int, height: int) -> tuple[int, int]:
    """Largest even size of the source picture inside a width x height canvas."""
    k = min(width / info.width, height / info.height)
    return min(width, round(info.width * k / 2) * 2), min(height, round(info.height * k / 2) * 2)


def bars_above(info: VideoInfo) -> bool:
    return fit_size(info, 1920, 1080)[1] < 1080


def useful_height(width: int, height: int, wanted: int) -> int:
    """Processing size that is really used. A video with fewer than 1080 lines is cut at 1080 at most: measured on three clips
    with a known right matte, 4K was only about 2 % more exact there but takes several times longer with the edge engine
    (docs/en/HARDWARE.md). From 1080 lines on the choice of the user counts. The window says when the limit applies."""
    return min(wanted, 1080) if max(height, width * 9 / 16) < 1060 else wanted


def conformed_count(info: VideoInfo) -> int:
    """Number of frames on the constant-rate grid from the beginning of the file to the end of the picture track."""
    return max(1, round(info.duration * info.nominal_fps))


def read_frames(info: VideoInfo, width: int, height: int, first: int = 0,
                max_frames: int | None = None, threads: int = 4, hwaccel: bool = False,
                fps: Fraction | None = None) -> Iterator[np.ndarray]:
    """Yield RGB uint8 frames first, first+1, ... of the constant-rate grid (frame n shows time n / nominal_fps).

    Timestamps stay absolute, so frame n is the same picture no matter where decoding starts: that is what makes
    chunked and resumed jobs seamless, also for iPhone files with a variable frame rate. For the same reason a decoder that
    ends in the middle (seen once on a completely busy computer) can go on once with the next frame. Rotation is applied by
    FFmpeg. A picture with another shape than the canvas is put on black, never stretched: in the middle, and
    on the lower edge, so that a presenter who is cut off by the picture never floats above the studio floor."""
    global _one_start
    done, device = 0, color_device(info)
    try:
        for frame in _decode(info, width, height, first, max_frames, threads, hwaccel, fps or info.nominal_fps):
            yield frame
            done += 1
        return
    except DecoderError as exc:
        log.warning("reading %s again from frame %d: %s", Path(info.path).name, first + done, exc)
        if device and not done:
            _one_start = False
    if max_frames is None or done < max_frames:
        yield from _decode(info, width, height, first + done, max_frames and max_frames - done, threads, hwaccel, fps or info.nominal_fps)


def _decode(info: VideoInfo, width: int, height: int, first: int, max_frames: int | None, threads: int, hwaccel: bool,
            fps: Fraction) -> Iterator[np.ndarray]:
    w, h = fit_size(info, width, height)
    chain = [f"fps={fps}:start_time={float(Fraction(first) / fps):.9f}:round=near", color_filter(info, w, h)]
    if (w, h) != (width, height):
        chain.append(f"pad={width}:{height}:-1:{'oh-ih' if info.bottom else -1}")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", *color_device(info), "-threads", str(threads)]
    if hwaccel:
        cmd += ["-hwaccel", "d3d11va"]
    if first > 2:
        cmd += ["-ss", f"{float(Fraction(first - 2) / fps):.6f}"]
    cmd += ["-copyts", "-start_at_zero", "-i", info.path, "-map", "0:v:0", "-vf", ",".join(chain), "-fps_mode", "passthrough"]
    if max_frames:
        cmd += ["-frames:v", str(max_frames)]
    cmd += ["-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    yield from _raw_frames(cmd, (height, width, 3))


def read_gray(path: str | Path, width: int, height: int, first: int = 0, threads: int = 2) -> Iterator[np.ndarray]:
    """Read one stored matte segment (FFV1 gray) from local frame `first`."""
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-threads", str(threads), "-i", str(path)]
    if first:
        cmd += ["-vf", f"trim=start_frame={first}"]
    cmd += ["-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
    yield from _raw_frames(cmd, (height, width))


class DecoderError(IOError):
    """FFmpeg ended before the end of the picture track."""


def _start_reading(cmd: list[str], err) -> tuple[subprocess.Popen, io.RawIOBase]:
    """Start a program whose output we read. The pipe of the operating system is only a few KB small; with 1 MB a 4K picture
    arrives in 11 ms instead of 51 ms (measured, docs/en/HARDWARE.md)."""
    if sys.platform != "win32":
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, bufsize=0)
        return proc, proc.stdout
    import _winapi
    import msvcrt
    ours, theirs = _winapi.CreatePipe(None, 1 << 20)
    reader = open(msvcrt.open_osfhandle(ours, os.O_RDONLY | os.O_BINARY), "rb", buffering=0)
    end = msvcrt.open_osfhandle(theirs, os.O_BINARY)
    try:
        return subprocess.Popen(cmd, stdout=end, stderr=err, creationflags=start_flags()), reader
    except BaseException:
        reader.close()
        raise
    finally:
        os.close(end)


def _raw_frames(cmd: list[str], shape: tuple[int, ...]) -> Iterator[np.ndarray]:
    size = int(np.prod(shape))
    with tempfile.TemporaryFile() as err:
        proc, out = _start_reading(cmd, err)
        finished = False
        try:
            while True:
                buf = bytearray(size)
                view, got = memoryview(buf), 0
                while got < size:
                    n = out.readinto(view[got:])
                    if not n:
                        break
                    got += n
                if got == 0:
                    finished = True
                    break
                if got < size:
                    raise DecoderError("Decoder stopped in the middle of a frame.")
                yield np.frombuffer(buf, np.uint8).reshape(shape)
        finally:
            out.close()
            if not finished:
                proc.kill()
            code = proc.wait()
            if finished and code != 0:
                err.seek(0)
                raise DecoderError(f"Decoder failed (code {code & 0xFFFFFFFF:#x}): " + err.read().decode("utf-8", "replace")[-500:])


class VideoWriter:
    """Encode RGB frames (or RGBA to ProRes 4444); optionally copy the original audio untouched from the source."""

    def __init__(self, path: str | Path, width: int, height: int, fps: Fraction, crf: int = 16,
                 preset: str = "medium", codec: str = "libx264", audio_from: VideoInfo | None = None,
                 audio_start: float = 0.0, audio_duration: float | None = None, threads: int = 4,
                 gray: bool = False, alpha: bool = False, bitrate_mbps: float = 0, keyint: int = 0):
        pix = "gray" if gray else "rgba" if alpha else "rgb24"
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo",
               "-pix_fmt", pix, "-s", f"{width}x{height}", "-r", str(fps), "-i", "-"]
        if audio_from is not None and audio_from.audio_index is not None:
            if audio_start:
                cmd += ["-ss", f"{audio_start:.6f}"]
            if audio_duration:
                cmd += ["-t", f"{audio_duration:.6f}"]
            cmd += ["-i", audio_from.path, "-map", "0:v:0", "-map", f"1:{audio_from.audio_index}", "-c:a", "copy"]
        to = "yuva444p10le" if alpha else "yuv420p"
        cmd += ["-vf", f"scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format={to},"
                "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709", "-c:v", codec]
        if codec == "prores_ks":
            cmd += ["-profile:v", "4444", "-vendor", "apl0", "-alpha_bits", "16"]
        else:
            cmd += ["-preset", preset]
            cmd += (["-b:v", f"{bitrate_mbps}M", "-maxrate", f"{bitrate_mbps * 1.5}M", "-bufsize", f"{bitrate_mbps * 2}M"]
                    if bitrate_mbps else ["-crf", str(crf)])
            if keyint:
                cmd += ["-g", str(keyint)]
            if codec == "libx265":
                cmd += ["-x265-params", "log-level=error:open-gop=0", "-tag:v", "hvc1"]
        cmd += ["-threads", str(threads), "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-color_range", "tv", "-video_track_timescale", str(Fraction(fps).numerator * 512), "-movflags", "+faststart", str(path)]
        self.path = Path(path)
        self._err = tempfile.TemporaryFile()
        self._proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=self._err, creationflags=NO_WINDOW)
        self.frames = 0

    def write(self, frame: np.ndarray) -> None:
        try:
            self._proc.stdin.write(np.ascontiguousarray(frame).data)
        except (BrokenPipeError, OSError) as exc:
            raise IOError("Encoder failed: " + self._error_text()) from exc
        self.frames += 1

    def _error_text(self) -> str:
        self._err.seek(0)
        return self._err.read().decode("utf-8", "replace")[-500:]

    def close(self) -> None:
        if not self._proc.stdin.closed:
            self._proc.stdin.close()
        if self._proc.wait() != 0:
            raise IOError("Encoder failed: " + self._error_text())

    def abort(self) -> None:
        self._proc.kill()
        self._proc.wait()

    def __enter__(self) -> "VideoWriter":
        return self

    def __exit__(self, exc_type, *_):
        if exc_type:
            self.abort()
        else:
            self.close()
