"""Read-only inspection of source videos (never modifies the source file)."""
from __future__ import annotations

import ctypes
import json
import subprocess
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def start_flags() -> int:
    """How a reading program is started. Windows gives the programs of an above-normal process only normal priority; the window
    and the live picture wait for theirs, so these keep it. On a completely busy computer a start takes many seconds otherwise."""
    if not NO_WINDOW:
        return 0
    k = ctypes.windll.kernel32
    k.GetCurrentProcess.restype = ctypes.c_void_p
    return NO_WINDOW | (0x8000 if k.GetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess())) == 0x8000 else 0)


# Audio codecs FFmpeg cannot decode. iPhone "spatial audio" (APAC) always ships next to a stereo AAC track.
UNDECODABLE_AUDIO = {"apple_apac", "unknown", "none"}


@dataclass
class VideoInfo:
    path: str
    codec: str
    width: int            # display size, after rotation
    height: int
    coded_width: int
    coded_height: int
    rotation: int
    pix_fmt: str
    transfer: str
    primaries: str
    dolby_vision: bool
    nominal_fps: Fraction
    average_fps: Fraction
    frame_count: int
    duration: float       # from the beginning of the file to the end of the picture track
    audio_index: int | None
    audio_codec: str | None
    skipped_audio: list[str] = field(default_factory=list)
    video_start: float = 0.0      # the picture track can begin a little after the sound
    bottom: bool = True           # a picture wider than 16:9 stands on the lower edge of the canvas (False: old mattes, centred)

    @property
    def is_hdr(self) -> bool:
        return self.transfer in ("arib-std-b67", "smpte2084")

    @property
    def is_vfr(self) -> bool:
        return self.nominal_fps > 0 and abs(self.average_fps / self.nominal_fps - 1) > Fraction(1, 100000)


def _fraction(text: str | None) -> Fraction:
    try:
        return Fraction(text or "0")
    except (ZeroDivisionError, ValueError):
        return Fraction(0)


def probe(path: str | Path) -> VideoInfo:
    run = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", creationflags=start_flags())
    if run.returncode != 0:
        raise ValueError(f"Cannot read video: {run.stderr.strip()[:300]}")
    data = json.loads(run.stdout)
    videos = [s for s in data["streams"]
              if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")]
    if not videos:
        raise ValueError("The file has no video stream.")
    v = videos[0]
    side = v.get("side_data_list", [])
    rotation = next((int(s["rotation"]) for s in side if "rotation" in s), 0) % 360
    w, h = int(v["width"]), int(v["height"])
    dw, dh = (h, w) if rotation in (90, 270) else (w, h)
    nominal, average = _fraction(v.get("r_frame_rate")), _fraction(v.get("avg_frame_rate"))
    start = max(0.0, float(v.get("start_time") or 0) - float(data["format"].get("start_time") or 0))
    duration = float(v.get("duration") or 0)
    duration = duration + start if duration else float(data["format"].get("duration") or 0)
    # iPhone clips can report 120/1 as r_frame_rate while really being ~30 fps.
    if average and nominal > average * Fraction(3, 2):
        nominal = min((Fraction(f) for f in (24, 25, 30, 50, 60, 120, 240)), key=lambda f: abs(f - average))
    audio_index = audio_codec = None
    skipped = []
    for s in data["streams"]:
        if s["codec_type"] != "audio":
            continue
        name = s.get("codec_name", "unknown")
        if name in UNDECODABLE_AUDIO:
            skipped.append(name)
        elif audio_index is None:
            audio_index, audio_codec = s["index"], name
    return VideoInfo(
        path=str(path), codec=v["codec_name"], width=dw, height=dh, coded_width=w, coded_height=h,
        rotation=rotation, pix_fmt=v.get("pix_fmt", ""), transfer=v.get("color_transfer", ""),
        primaries=v.get("color_primaries", ""),
        dolby_vision=any("DOVI" in s.get("side_data_type", "") for s in side),
        nominal_fps=nominal, average_fps=average,
        frame_count=int(v.get("nb_frames") or round(duration * float(average or 0))),
        duration=duration, audio_index=audio_index, audio_codec=audio_codec, skipped_audio=skipped, video_start=start)
