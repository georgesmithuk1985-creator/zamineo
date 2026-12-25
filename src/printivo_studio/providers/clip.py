"""Local video work around a cloud job: the clip that is sent, and the matte that comes back."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

import numpy as np

from ..core.chunks import GrayWriter
from ..media.probe import NO_WINDOW, probe
from ..media.video_io import VideoWriter, read_frames
from .base import Cancelled, CloudCancelled, Progress, ProviderError, VideoRequest

# The service may round the length to its own container timing. More than this is treated as a wrong result.
MAX_MISSING_FRAMES = 2


def make_upload_clip(video: VideoRequest, target: Path, progress: Progress, cancelled: Cancelled,
                     threads: int = 4) -> Path:
    """Exactly the wanted frames as SDR H.264: no sound, no file name, no GPS or other metadata of the original.

    The frames come from the same reader as the local engines, so frame n of the returned matte is frame n here."""
    info, part = probe(video.source), target.with_name(target.stem + ".part.mp4")
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with VideoWriter(part, video.width, video.height, Fraction(video.fps), crf=14, preset="fast",
                         threads=threads) as writer:
            for frame in read_frames(info, video.width, video.height, first=video.first_frame,
                                     max_frames=video.frames, threads=threads):
                if cancelled():
                    raise CloudCancelled
                writer.write(frame)
                progress(writer.frames, video.frames)
        if writer.frames != video.frames:
            raise ProviderError("err_source_short", expected=video.frames, got=writer.frames)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    return target


def stream_facts(path: Path) -> dict:
    run = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams", "-of", "json", str(path)],
                         capture_output=True, text=True, encoding="utf-8", creationflags=NO_WINDOW)
    streams = json.loads(run.stdout or "{}").get("streams") if run.returncode == 0 else None
    if not streams:
        raise ProviderError("err_cloud_result_unreadable", run.stderr.strip()[-200:])
    s = streams[0]
    tags = {k.lower(): str(v) for k, v in s.get("tags", {}).items()}
    pix_fmt = s.get("pix_fmt", "")
    return {"codec": s["codec_name"], "width": int(s["width"]), "height": int(s["height"]), "pix_fmt": pix_fmt,
            "has_alpha": tags.get("alpha_mode") == "1" or pix_fmt.startswith(("yuva", "rgba", "gbrap", "ya", "argb"))}


def publish_segments(stage: Path, out_dir: Path, segments: list[dict]) -> None:
    """Move finished segments to the project. Only called when all of them are complete and counted."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for segment in segments:
        shutil.move(stage / segment["file"], out_dir / segment["file"])


def count_frames(path: Path) -> int:
    run = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, creationflags=NO_WINDOW)
    text = run.stdout.strip().strip(",")
    if run.returncode != 0 or not text.isdigit():
        raise ProviderError("err_cloud_result_unreadable", run.stderr.strip()[-200:])
    return int(text)


def matte_to_segments(source: Path, video: VideoRequest, out_dir: Path, segment_frames: int, progress: Progress,
                      cancelled: Cancelled, threads: int = 4) -> tuple[list[dict], dict]:
    """Take the alpha plane of the returned video and store it as seg_00000.mkv, seg_00001.mkv, ... (FFV1 gray).

    The number of frames is counted, not assumed. A result with another length is refused, because it could not be laid
    over the original without drifting apart."""
    facts = stream_facts(source)
    if not facts["has_alpha"]:
        raise ProviderError("err_cloud_no_alpha", f"{facts['codec']} {facts['pix_fmt']}")
    # FFmpeg's own VP9 decoder drops the alpha layer; libvpx keeps it.
    decoder = ["-c:v", "libvpx-vp9"] if facts["codec"] == "vp9" else ["-c:v", "libvpx"] if facts["codec"] == "vp8" else []
    chain = [f"fps={video.fps}", "alphaextract"]
    if (facts["width"], facts["height"]) != (video.width, video.height):
        chain.append(f"scale={video.width}:{video.height}:flags=lanczos")
    size, count, pad = video.width * video.height, 0, 0
    out_dir.mkdir(parents=True, exist_ok=True)
    segments: list[dict] = []
    writer = _SegmentWriter(out_dir, video, segment_frames, segments)
    with tempfile.TemporaryFile() as err:
        decode = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-nostdin", "-threads", str(threads), *decoder, "-i", str(source), "-map", "0:v:0",
             "-vf", ",".join(chain + ["format=gray"]), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
            stdout=subprocess.PIPE, stderr=err, creationflags=NO_WINDOW)
        try:
            last = None
            while frame := decode.stdout.read(size):
                if cancelled():
                    raise CloudCancelled
                if len(frame) != size:
                    raise ProviderError("err_cloud_result_unreadable", "half a frame")
                count, last = count + 1, frame
                if count <= video.frames:
                    writer.write(frame)
                progress(min(count, video.frames), video.frames)
            decode.stdout.close()
            if decode.wait() != 0:
                err.seek(0)
                raise ProviderError("err_cloud_result_unreadable", err.read().decode("utf-8", "replace")[-300:])
            if last is None or abs(count - video.frames) > MAX_MISSING_FRAMES:
                raise ProviderError("err_cloud_frame_count", expected=video.frames, got=count)
            for _ in range(video.frames - count):
                writer.write(last)
                pad += 1
            writer.finish()
        except BaseException:
            writer.abort()
            raise
        finally:
            if decode.poll() is None:
                decode.kill()
                decode.wait()
            decode.stdout.close()
    return segments, {**facts, "delivered_frames": count, "repeated_frames": pad}


class _SegmentWriter:
    """Numbered pieces of `segment_frames` frames, written like the app's own mattes."""

    def __init__(self, folder: Path, video: VideoRequest, segment_frames: int, segments: list[dict]):
        self.folder, self.video, self.step, self.segments = folder, video, segment_frames, segments
        self.total, self._count, self._open = 0, 0, None

    def write(self, frame: bytes) -> None:
        if self._open is None:
            path = self.folder / f"seg_{len(self.segments):05d}.mkv"
            self._open, self._count = GrayWriter(path, self.video.width, self.video.height, Fraction(self.video.fps)), 0
        try:
            self._open.write(np.frombuffer(frame, np.uint8))
            self._count += 1
            self.total += 1
            if self._count == self.step:
                self.finish()
        except OSError as exc:
            raise ProviderError("err_disk_write", str(exc)[:300]) from exc

    def finish(self) -> None:
        if self._open is None:
            return
        try:
            self._open.close()
        except OSError as exc:
            raise ProviderError("err_disk_write", str(exc)[:300]) from exc
        self.segments.append({"file": self._open.path.name, "first_frame": self.total - self._count,
                              "frames": self._count})
        self._open = None

    def abort(self) -> None:
        if self._open is not None:
            self._open.abort()
            self._open = None
