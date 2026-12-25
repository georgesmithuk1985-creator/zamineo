"""Checks of a finished file. Everything is read back from the file itself, never assumed.

verify_output() returns one row per check: {name_key, ok, value, expected, source: "measured"}.
A check that could not be measured fails; it is never reported as passed.
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from fractions import Fraction
from math import ceil
from pathlib import Path
from typing import Callable, Iterator, Mapping

import numpy as np

from .probe import NO_WINDOW, VideoInfo, probe

STILL_LEVEL = 2.5        # grey levels in a 160 px copy. Measured: repeats re-encoded at CRF 16-22 reach 2.2, live camera pictures start at 3.1
FLAT_LEVEL = 8           # a picture whose brightest and darkest spot differ by less holds nothing
AV_START_MS = 25.0       # one audio packet (21.3 ms) plus rounding
SMALL = 160
EXPECTED_KEYS = {"codec", "width", "height", "frames", "fps", "duration", "audio", "audio_codec", "audio_copied",
                 "source_path", "source_start", "source_still", "color", "alpha", "presenter"}
BT709 = {"matrix": "bt709", "primaries": "bt709", "transfer": "bt709", "range": "tv"}


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, creationflags=NO_WINDOW)


def _check(key: str, ok: bool, value, expected) -> dict:
    return {"name_key": key, "ok": bool(ok), "value": value, "expected": expected, "source": "measured"}


def _streams(path: str) -> list[dict]:
    run = _run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", path])
    data = json.loads(run.stdout or b"{}")
    if run.returncode != 0 or not data.get("streams"):
        raise ValueError(run.stderr.decode("utf-8", "replace").strip()[-300:] or "no streams")
    return data["streams"]


def read_timestamps(path: str | Path, streams: str | None = None) -> dict[int, tuple[np.ndarray, np.ndarray]]:
    """Presentation time and length of every packet, by stream index, in time-base units. Nothing is decoded.
    Pictures that the edit list cuts away (a clip trimmed on the phone) are left out: no player shows them."""
    cmd = ["ffprobe", "-v", "error"] + (["-select_streams", streams] if streams else [])
    cmd += ["-show_entries", "packet=codec_type,stream_index,pts,duration,flags", "-of", "compact=p=0:nk=1", str(path)]
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=NO_WINDOW, text=True) as proc:
        found: dict[int, tuple[list, list]] = {}
        for line in proc.stdout:
            part = line.strip().split("|")
            if len(part) < 5 or not part[1].isdigit() or (part[0] == "video" and "D" in part[4]):
                continue
            pts, dur = found.setdefault(int(part[1]), ([], []))
            pts.append(int(part[2]) if part[2].lstrip("-").isdigit() else np.iinfo(np.int64).min)
            dur.append(int(part[3]) if part[3].isdigit() else 0)
    return {k: (np.array(p, np.int64), np.array(d, np.int64)) for k, (p, d) in found.items()}


# ---- decoding -------------------------------------------------------------------------------------
def _small_size(width: int, height: int) -> tuple[int, int]:
    s = SMALL / max(width, height)
    return max(2, round(width * s / 2) * 2), max(2, round(height * s / 2) * 2)


def _decode_small(path: str, stream: str, size: tuple[int, int], errors: list[str], start: float | None = None,
                  seconds: float | None = None, fps: Fraction | None = None, audio: str | None = None) -> Iterator[np.ndarray]:
    """Decode every picture at full size, hand out a small grey copy. Decoder messages go to `errors`."""
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-threads", "4"]
    cmd += ["-ss", f"{start:.6f}"] if start else []
    cmd += ["-t", f"{seconds:.6f}"] if seconds else []
    chain = (f"fps={fps}:start_time=0," if fps else "") + f"scale={size[0]}:{size[1]}:flags=area,format=gray"
    cmd += ["-i", path, "-map", stream, "-vf", chain, "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    if audio:
        cmd += ["-map", audio, "-f", "null", "NUL" if NO_WINDOW else "/dev/null"]
    n = size[0] * size[1]
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, creationflags=NO_WINDOW)
        done = False
        try:
            while len(buf := proc.stdout.read(n)) == n:
                yield np.frombuffer(buf, np.uint8).reshape(size[1], size[0])
            done = True
        finally:
            proc.stdout.close()
            if not done:
                proc.kill()
            code = proc.wait()
            err.seek(0)
            errors += [x for x in err.read().decode("utf-8", "replace").splitlines() if x.strip()][:50]
            if done and code != 0:
                errors.append(f"decoder exit code {code}")


class _PictureStats:
    """Counts repeated, black and empty pictures, keeps one small picture in memory."""

    def __init__(self):
        self.frames = self.still = self.run = self.longest = self.black = self.flat = 0
        self.first_bad = None
        self.prev = None

    def add(self, g: np.ndarray) -> None:
        if self.prev is not None and picture_change(self.prev, g) < STILL_LEVEL:
            self.still, self.run = self.still + 1, self.run + 1
            self.longest = max(self.longest, self.run)
        else:
            self.run = 0
        if int(g.max()) - int(g.min()) < FLAT_LEVEL:
            self.flat += 1
            self.black += g.mean() < 24
            if self.first_bad is None:
                self.first_bad = self.frames
        self.prev = g
        self.frames += 1

    def cut(self) -> None:
        self.prev, self.run = None, 0


def picture_change(a: np.ndarray, b: np.ndarray) -> float:
    """Largest change of any small area between two grey pictures, in grey levels."""
    d = np.abs(a.astype(np.int16) - b.astype(np.int16)).astype(np.float32)
    h, w = d.shape[0] // 3 * 3, d.shape[1] // 3 * 3
    return float(d[:h, :w].reshape(h // 3, 3, w // 3, 3).mean((1, 3)).max())


class _FreezeCheck:
    """Finds pictures that stopped although the presenter moved. presenter(n) is the small grey picture of the presenter
    alone (rest black) that belongs to film picture n. A calm moment is no freeze: a studio photo behind a person who sits
    still changes less than camera noise, and the presenter moves less on the screen when shown smaller."""

    def __init__(self, presenter):
        self.presenter, self.rows, self.part = presenter, [], 0

    def cut(self) -> None:
        self.film = self.person = self.film0 = self.person0 = None
        self.part += 1

    def add(self, n: int, g: np.ndarray) -> None:
        p = self.presenter(n)
        if p is None:
            return
        if self.film is not None:
            change = picture_change(self.film, g)
            if self.film0 is None:
                self.film0, self.person0 = self.film, self.person
            if change >= STILL_LEVEL or picture_change(self.film0, g) >= STILL_LEVEL:                    # it moved: count the way from here
                self.film0, self.person0 = g, p
            self.rows.append((self.part, change, picture_change(self.person, p), picture_change(self.film0, g), picture_change(self.person0, p)))
        self.film, self.person = g, p

    def result(self) -> tuple[int, int]:
        """(frozen pictures, longest stop)"""
        if not self.rows:
            return 0, 0
        part, film, person, film_way, person_way = np.array(self.rows).T
        moving = person >= 2 * STILL_LEVEL
        size = float(np.clip(np.quantile(film[moving] / person[moving], .9), .25, 1)) if moving.any() else 1.0
        near = np.minimum(np.minimum(person, np.r_[person[1:], person[-1]]), np.r_[person[0], person[:-1]])      # seeking may be one picture off
        frozen = (film < STILL_LEVEL) & ((near * size >= 2 * STILL_LEVEL) | ((film_way < STILL_LEVEL) & (person_way * size >= 2 * STILL_LEVEL)))
        longest = run = 0
        for k, f in enumerate(frozen):
            run = (run + 1 if k and part[k] == part[k - 1] else 1) if f else 0
            longest = max(longest, run)
        return int(frozen.sum()), longest


def _windows(duration: float, quick: bool) -> list[tuple[float | None, float | None]]:
    if not quick or duration < 4:
        return [(None, None)]
    return [(None, 1.0), (duration / 2, 1.0), (max(0.0, duration - 1.0), None)]


# ---- audio ------------------------------------------------------------------------------------------
def _audio_packets(path: str, index: int) -> list[bytes]:
    run = _run(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-map", f"0:{index}", "-c", "copy", "-f", "framehash",
                "-hash", "md5", "-"])
    return [x.split(b",")[5].strip() for x in run.stdout.splitlines() if x and not x.startswith(b"#")]


def _audio_bytes(path: str, index: int) -> bytes:
    return _run(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-map", f"0:{index}", "-c", "copy", "-f", "hash",
                 "-hash", "sha256", "-"]).stdout.strip()


def _same_audio(out: str, out_index: int, src: str, src_index: int) -> tuple[bool, str]:
    """True when the packets of the output are one unbroken stretch of the source's packets."""
    a, b = _audio_packets(out, out_index), _audio_packets(src, src_index)
    if not a or not b:
        return False, "no audio packets"
    start = -1
    while True:
        try:
            start = b.index(a[0], start + 1)
        except ValueError:
            break
        if b[start:start + len(a)] == a:
            return True, f"{len(a)} of {len(b)} packets identical"
    if _audio_bytes(out, out_index) == _audio_bytes(src, src_index):     # PCM can be cut into other packet sizes
        return True, "all bytes identical"
    known = set(b)
    return False, f"{sum(x in known for x in a)} of {len(a)} packets found in the source"


def _seconds(stamps, base: Fraction) -> tuple[float, float]:
    """Start and end in seconds."""
    pts, dur = stamps
    good = pts != np.iinfo(np.int64).min
    pts, dur = pts[good], dur[good]
    last = int(pts.argmax())
    return float(int(pts.min()) * base), float(int(pts[last] + dur[last]) * base)


def _av_gap(stamps, video: dict, audio: dict) -> tuple[float, float, float]:
    """In ms: audio start - video start as a player shows it, the same for the first stored packet, audio end - video end."""
    vs, ve = _seconds(stamps[video["index"]], Fraction(video["time_base"]))
    first, ae = _seconds(stamps[audio["index"]], Fraction(audio["time_base"]))
    # start_time respects the edit list, so the silent AAC start-up samples are not counted as an offset.
    return (float(audio.get("start_time") or 0) - vs) * 1000, (first - vs) * 1000, (ae - ve) * 1000


# ---- the checks ---------------------------------------------------------------------------------------
def verify_output(path: str | Path, expected: Mapping, quick: bool = False,
                  progress: Callable[[float], None] | None = None) -> list[dict]:
    """Compare a finished file with what was ordered.

    expected (every key is optional, a check runs only for what is given):
      codec "h264"/"hevc"/"prores", width, height, frames, fps, duration (seconds),
      audio bool, audio_codec, audio_copied bool, source_path, source_start (seconds, for a cut-out part),
      source_still (share 0..1 of repeated pictures in the source, saves decoding the source again),
      color dict matrix/primaries/transfer/range, alpha bool.
    quick=True decodes one second at the start, middle and end instead of the whole file.
    """
    unknown = set(expected) - EXPECTED_KEYS
    if unknown:
        raise ValueError(f"Unknown expected keys: {sorted(unknown)}")
    path = str(path)
    try:
        streams = _streams(path)
        video = next(s for s in streams if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic"))
    except (ValueError, StopIteration, OSError) as exc:
        return [_check("check_open", False, str(exc) or "no video stream", "readable video")]
    out = [_check("check_open", True, Path(path).suffix.lstrip(".").lower(), "readable video")]
    if "codec" in expected:
        out.append(_check("check_codec", video["codec_name"] == expected["codec"], video["codec_name"], expected["codec"]))
    if "width" in expected:
        want = f"{expected['width']}x{expected['height']}"
        got = f"{video['width']}x{video['height']}"
        turned = any(int(s.get("rotation", 0)) % 360 for s in video.get("side_data_list", []))
        out.append(_check("check_size", got == want and not turned, got + (" rotated" if turned else ""), want))

    stamps = read_timestamps(path)
    if video["index"] not in stamps:
        return out + [_check("check_frames", False, 0, expected.get("frames", "at least 1"))]
    base = Fraction(video["time_base"])
    pts, dur = stamps[video["index"]]
    packets = len(pts)
    pts = np.sort(pts[pts != np.iinfo(np.int64).min])
    if "frames" in expected:
        out.append(_check("check_frames", packets == expected["frames"], packets, expected["frames"]))
    steps = np.diff(pts)
    fps = Fraction(len(steps), int(pts[-1] - pts[0])) / base if len(steps) and pts[-1] > pts[0] else Fraction(0)
    want_fps = Fraction(expected["fps"]).limit_denominator(1001) if "fps" in expected else None
    if want_fps:
        # One tick of rounding over the whole length is allowed, nothing more.
        slack = float(want_fps) * 1.5 / max(1, float(int(pts[-1] - pts[0])))
        out.append(_check("check_fps", abs(float(fps - want_fps)) <= slack + 1e-9, round(float(fps), 5), round(float(want_fps), 5)))
    v_start, v_end = _seconds(stamps[video["index"]], base)
    frame_s = float(1 / (want_fps or fps)) if (want_fps or fps) else 0.0
    if "duration" in expected:
        out.append(_check("check_duration", abs(v_end - v_start - expected["duration"]) <= frame_s * 1.01 + .001,
                          round(v_end - v_start, 3), round(float(expected["duration"]), 3)))
    step = float(1 / ((want_fps or fps) * base)) if (want_fps or fps) else 0
    double = int((steps <= 0).sum()) + packets - len(pts)
    missing = int(np.maximum(np.round(steps / step) - 1, 0).sum()) if step else 0
    uneven = int((np.abs(steps - step) > 1).sum()) - int((steps <= 0).sum()) if step else 0
    out.append(_check("check_timestamps", double == 0 and missing == 0 and uneven <= 0,
                      {"duplicate": double, "missing": missing, "uneven": max(uneven, 0)}, {"duplicate": 0, "missing": 0, "uneven": 0}))

    audio = next((s for s in streams if s["codec_type"] == "audio" and s["index"] in stamps), None)
    source = str(expected["source_path"]) if expected.get("source_path") else None
    src_info = probe(source) if source else None
    if "audio" in expected:
        out.append(_check("check_audio", (audio is not None) == bool(expected["audio"]),
                          "present" if audio else "none", "present" if expected["audio"] else "none"))
    if audio is not None:
        want_codec = expected.get("audio_codec") or (src_info.audio_codec if expected.get("audio_copied") and src_info else None)
        if want_codec:
            out.append(_check("check_audio_codec", audio["codec_name"] == want_codec, audio["codec_name"], want_codec))
        if expected.get("audio_copied") and src_info and src_info.audio_index is not None:
            same, text = _same_audio(path, audio["index"], source, src_info.audio_index)
            out.append(_check("check_audio_identical", same, text, "identical to the source"))
        start_ms, first_ms, end_ms = _av_gap(stamps, video, audio)
        want_start = want_end = 0.0
        if src_info and src_info.audio_index is not None and not expected.get("source_start"):
            s_streams = _streams(source)
            s_video = next(s for s in s_streams if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic"))
            s_audio = next(s for s in s_streams if s["index"] == src_info.audio_index)
            want_start, s_first, want_end = _av_gap(read_timestamps(source), s_video, s_audio)
            late = src_info.video_start * 1000                           # our picture track begins with the file, not later
            want_start, s_first = want_start + late, s_first + late
            if expected.get("audio_copied"):                             # same packets: their shift is exact
                start_ms = want_start + first_ms - s_first
        out.append(_check("check_av_start", abs(start_ms - want_start) <= AV_START_MS, round(start_ms, 1),
                          f"{want_start:.1f} ± {AV_START_MS:.0f} ms"))
        end_slack = frame_s * 1000 + 45.0                                # one picture plus two audio packets
        out.append(_check("check_av_end", abs(end_ms - want_end) <= end_slack, round(end_ms, 1),
                          f"{want_end:.1f} ± {end_slack:.0f} ms"))

    # Decode once: errors, count, repeated, black and empty pictures all come from the same pass.
    size = _small_size(int(video["width"]), int(video["height"]))
    stats, errors, length = _PictureStats(), [], v_end - v_start
    freeze = _FreezeCheck(expected["presenter"]) if expected.get("presenter") else None
    windows = _windows(length, quick)
    total = packets if windows == [(None, None)] else max(1, round(3 * float(fps)))
    for start, seconds in windows:
        stats.cut()
        n = ceil((start or 0) * float(want_fps or fps) - 1e-6)
        if freeze:
            freeze.cut()
        for g in _decode_small(path, f"0:{video['index']}", size, errors, start, seconds,
                               audio=f"0:{audio['index']}" if audio else None):
            stats.add(g)
            if freeze:
                freeze.add(n, g)
                n += 1
            if progress and stats.frames % 30 == 0:
                progress(min(1.0, stats.frames / total))
    whole = windows == [(None, None)]
    ok = not errors and stats.frames > 0 and (not whole or stats.frames == packets)
    out.append(_check("check_decode", ok,
                      {"decoded": stats.frames, "errors": len(errors), "first_error": errors[0][:200] if errors else ""},
                      {"decoded": packets if whole else "start, middle and end", "errors": 0}))
    out.append(_check("check_black", stats.flat == 0,
                      {"black": int(stats.black), "empty": int(stats.flat - stats.black), "first": stats.first_bad}, {"black": 0, "empty": 0}))
    if freeze:
        repeated, longest = freeze.result()
        most = max(.02, 2 / max(1, stats.frames - 1))
        out.append(_check("check_frozen", repeated <= most * stats.frames and longest <= 2,
                          {"repeated": repeated, "of": stats.frames, "longest_run": longest, "calm": stats.still - repeated},
                          {"share_up_to": round(most, 4), "longest_run_up_to": 2, "basis": "presenter"}))
    elif stats.frames > 1:
        out.append(_frozen(stats, expected, source, src_info, want_fps or fps, windows, size))

    if expected.get("color"):
        got = {"matrix": video.get("color_space", "missing"), "primaries": video.get("color_primaries", "missing"),
               "transfer": video.get("color_transfer", "missing"), "range": video.get("color_range", "missing")}
        want = dict(expected["color"])
        out.append(_check("check_color", all(got.get(k) == v for k, v in want.items()), got, want))
    if "alpha" in expected:
        out.append(_alpha(path, video, size, length, bool(expected["alpha"])))
    if progress:
        progress(1.0)
    return out


def _frozen(stats, expected, source, src_info, fps, windows, size) -> dict:
    share = stats.still / (stats.frames - 1)
    limit, longest, basis = expected.get("source_still"), None, "source"
    if limit is None and source:
        s, ignore = _PictureStats(), []
        for start, seconds in windows:
            s.cut()
            at = (start or 0) + (expected.get("source_start") or 0)
            length = seconds or (stats.frames / float(fps) if expected.get("source_start") else None)
            for g in _decode_small(source, "0:v:0", _small_size(src_info.width, src_info.height), ignore, at, length, fps):
                s.add(g)
        limit, longest = (s.still / (s.frames - 1), s.longest) if s.frames > 1 else (0.0, 0)
    if limit is None:
        limit, basis = 0.0, "no source given"
    allowed = limit + max(.02, 2 / (stats.frames - 1))
    ok = share <= allowed and (longest is None or stats.longest <= longest + 2)
    return _check("check_frozen", ok, {"repeated": stats.still, "of": stats.frames, "longest_run": stats.longest},
                  {"share_up_to": round(allowed, 4), "longest_run_up_to": None if longest is None else longest + 2, "basis": basis})


def _alpha(path, video, size, length, wanted: bool) -> dict:
    fmt = video.get("pix_fmt", "")
    has = bool(re.match(r"(yuva|rgba|bgra|argb|abgr|gbrap|ya\d)", fmt))
    if not wanted:
        return _check("check_alpha", not has, fmt, "no alpha channel")
    if not has:
        return _check("check_alpha", False, fmt, "alpha channel")
    run = _run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{length / 2:.3f}", "-i", path, "-map", f"0:{video['index']}",
                "-vf", f"alphaextract,scale={size[0]}:{size[1]}:flags=area,format=gray", "-frames:v", "1", "-f", "rawvideo", "-"])
    a = np.frombuffer(run.stdout, np.uint8)
    used = a.size > 0 and int(a.max()) - int(a.min()) > 200                # a real matte holds both clear and solid areas
    return _check("check_alpha", used, {"format": fmt, "min": int(a.min()) if a.size else None, "max": int(a.max()) if a.size else None},
                  "alpha channel with clear and solid areas")


# ---- constant frame rate -------------------------------------------------------------------------------
def conform_report(info: VideoInfo, fps: Fraction | None = None) -> dict:
    """What the constant-frame-rate conversion (`fps` filter, nearest frame) does to this source.
    Reads time stamps only, no picture is decoded."""
    rate = Fraction(fps or info.nominal_fps)
    video = next(s for s in _streams(info.path) if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic"))
    base = Fraction(video["time_base"])
    pts, dur = read_timestamps(info.path, str(video["index"]))[video["index"]]
    keep = pts != np.iinfo(np.int64).min
    order = np.argsort(pts[keep], kind="stable")
    pts, dur = pts[keep][order], dur[keep][order]
    scale = rate * base                                                  # nearest output frame, halves away from zero
    slot = np.maximum(np.array([_nearest(int(p) * scale) for p in pts], np.int64), 0)
    # The last frame lasts as long as the track says; a longer time in the last packet only is not played.
    end = max(int(slot[-1]) + 1, min(_nearest(int(pts[-1] + dur[-1]) * scale), round(info.duration * rate)))
    slot[0] = 0                                                          # the grid starts at time zero, like read_frames
    gaps = np.diff(np.append(slot, end))
    double_at = np.repeat(slot, np.maximum(gaps - 1, 0))
    seconds = np.diff(pts) * float(base)
    return {"fps": str(rate), "source_frames": int(len(pts)), "output_frames": int(gaps.sum()),
            "duplicated": int(np.maximum(gaps - 1, 0).sum()), "dropped": int((gaps == 0).sum()),
            "duplicate_at": [int(x) for x in double_at[:200]],
            "longest_gap_ms": round(float(seconds.max()) * 1000, 2) if len(seconds) else 0.0,
            "shortest_gap_ms": round(float(seconds.min()) * 1000, 2) if len(seconds) else 0.0,
            "constant": bool(len(seconds) == 0 or seconds.max() - seconds.min() <= 2 * float(base)), "source": "measured"}


def _nearest(x: Fraction) -> int:
    n = abs(x)
    whole = (2 * n.numerator + n.denominator) // (2 * n.denominator)
    return whole if x >= 0 else -whole


# ---- texts ------------------------------------------------------------------------------------------------
TEXTS: dict[str, tuple[str, str]] = {                                    # key: (Persian, English)
    "check_open": ("باز شدن فایل", "File opens"),
    "check_codec": ("کدک تصویر", "Video codec"),
    "check_size": ("اندازه تصویر", "Picture size"),
    "check_frames": ("تعداد فریم‌ها", "Number of frames"),
    "check_fps": ("فریم در ثانیه", "Frames per second"),
    "check_duration": ("مدت فیلم", "Length"),
    "check_timestamps": ("زمان‌بندی فریم‌ها", "Frame timing"),
    "check_audio": ("صدا", "Sound"),
    "check_audio_codec": ("کدک صدا", "Audio codec"),
    "check_audio_identical": ("صدا همان صدای اصلی است", "Sound is the original sound"),
    "check_av_start": ("هماهنگی صدا و تصویر در شروع", "Sound and picture at the start"),
    "check_av_end": ("هماهنگی صدا و تصویر در پایان", "Sound and picture at the end"),
    "check_decode": ("پخش بدون خطا", "Plays without errors"),
    "check_black": ("فریم سیاه یا خالی", "Black or empty frames"),
    "check_frozen": ("فریم تکراری یا ثابت", "Repeated or frozen frames"),
    "check_color": ("برچسب رنگ", "Colour tags"),
    "check_alpha": ("کانال شفافیت", "Transparency channel"),
}


def describe(check: Mapping, language: str = "en") -> tuple[str, str]:
    """(measured, expected) of one check as short texts for the window. Only values of the row are used."""
    fa = language == "fa"
    v, e, key = check.get("value"), check.get("expected"), check["name_key"]
    say = lambda persian, english: persian if fa else english
    ms = lambda x: str(x).replace(" ms", "") + say(" میلی‌ثانیه", " ms")
    if key == "check_open":
        return (str(v), say("فایل سالم", "a readable video"))
    if key == "check_duration":
        return tuple(f"{x} {say('ثانیه', 's')}" for x in (v, e))
    if key in ("check_av_start", "check_av_end"):
        return ms(v), ms(e)
    if key == "check_audio":
        words = {"present": say("دارد", "present"), "none": say("ندارد", "none")}
        return words.get(v, str(v)), words.get(e, str(e))
    if key == "check_audio_identical":
        n = re.match(r"(\d+) of (\d+) packets (identical|found)", str(v))
        if n:
            a, b, how = n.groups()
            text = say(f"{a} از {b} بسته صدا یکسان است", f"{a} of {b} sound packets are identical") if how == "identical" else \
                say(f"فقط {a} از {b} بسته در صدای اصلی هست", f"only {a} of {b} packets are in the original")
        else:
            text = say("همه بایت‌ها یکسان است", "all bytes are identical") if "all bytes" in str(v) else say("بسته صدا پیدا نشد", "no sound packets found")
        return text, say("یکسان با فیلم اصلی", "identical to the original")
    if key == "check_timestamps" and isinstance(v, dict):
        bad = [(v["duplicate"], say("تکراری", "duplicate")), (v["missing"], say("گم‌شده", "missing")), (v["uneven"], say("نامنظم", "uneven"))]
        return "، ".join(f"{n} {w}" for n, w in bad if n) if fa and any(n for n, _ in bad) else \
            ", ".join(f"{n} {w}" for n, w in bad if n) or say("منظم", "even"), say("منظم", "even")
    if key == "check_decode" and isinstance(v, dict):
        text = say(f"{v['decoded']} فریم، {v['errors']} خطا", f"{v['decoded']} frames, {v['errors']} errors")
        want = e.get("decoded") if isinstance(e, dict) else None
        if isinstance(want, int):
            return text, say(f"{want} فریم، بدون خطا", f"{want} frames, no errors")
        return text, say("شروع، وسط و پایان بدون خطا", "start, middle and end without errors")
    if key == "check_black" and isinstance(v, dict):
        text = say(f"{v['black']} سیاه، {v['empty']} خالی", f"{v['black']} black, {v['empty']} empty")
        if v.get("first") is not None:
            text += say(f" (اولین: فریم {v['first']})", f" (first: frame {v['first']})")
        return text, say("هیچ", "none")
    if key == "check_frozen" and isinstance(v, dict):
        text = say(f"{v['repeated']} از {v['of']} فریم، بلندترین توقف {v['longest_run']} فریم",
                   f"{v['repeated']} of {v['of']} frames, longest stop {v['longest_run']} frames")
        share = f"{e['share_up_to'] * 100:.1f}" if isinstance(e, dict) else "0"
        return text, say(f"حداکثر {share} درصد", f"at most {share}%")
    if key == "check_color" and isinstance(v, dict):
        def tags(d):
            same = {d.get(k) for k in ("matrix", "primaries", "transfer") if k in d}
            words = [str(same.pop())] if len(same) == 1 else [str(d[k]) for k in ("matrix", "primaries", "transfer") if k in d]
            return " / ".join(words + ([str(d["range"])] if "range" in d else [])).replace("missing", say("ندارد", "missing"))
        return tags(v), tags(e)
    if key == "check_alpha":
        text = v if not isinstance(v, dict) else say(f"{v['format']}، از {v['min']} تا {v['max']}", f"{v['format']}, from {v['min']} to {v['max']}")
        return str(text), say("بدون شفافیت", "no transparency") if e == "no alpha channel" else say("دارای بخش شفاف و پر", "clear and solid areas")
    return str(v), str(e)
