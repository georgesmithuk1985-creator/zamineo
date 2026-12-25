"""Frame-accurate decoding: chunk starts must return exactly the frames of a full decode."""
import subprocess
from fractions import Fraction

import numpy as np
import pytest

from printivo_studio.media import video_io
from printivo_studio.media.probe import NO_WINDOW, probe
from printivo_studio.media.video_io import VideoWriter, conformed_count, fit_size, read_frames


def make(path, jitter: bool, extra=()):
    pts = "setpts='(N+0.35*sin(N*1.7))/30/TB'" if jitter else "null"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=4", "-vf", pts,
                    "-fps_mode", "passthrough", "-enc_time_base", "1/600", "-video_track_timescale", "600",
                    "-c:v", "libx264", "-g", "48", "-bf", "2", *extra, str(path)], check=True, creationflags=NO_WINDOW)
    return probe(path)


@pytest.mark.parametrize("jitter", [False, True])
def test_any_start_equals_full_decode(tmp_path, jitter):
    info = make(tmp_path / "a.mp4", jitter)
    full = list(read_frames(info, 160, 90))
    assert abs(len(full) - conformed_count(info)) <= (2 if jitter else 0)      # jitter also moves the last timestamp
    for first in (1, 2, 3, 47, 48, 49, 100, len(full) - 1):
        part = list(read_frames(info, 160, 90, first=first))
        assert len(part) == len(full) - first, first
        assert all(np.array_equal(a, b) for a, b in zip(part, full[first:])), first


@pytest.mark.parametrize("broken_after", [0, 1, 37])
@pytest.mark.parametrize("wanted", [None, 60])
def test_a_decoder_that_ends_in_the_middle_goes_on_with_the_next_frame(tmp_path, monkeypatch, broken_after, wanted):
    from printivo_studio.media import video_io
    info = make(tmp_path / "a.mp4", False)
    good, real, calls = list(read_frames(info, 160, 90, first=20, max_frames=wanted)), video_io._raw_frames, []

    def ends(cmd, shape):
        calls.append(cmd)
        for n, frame in enumerate(real(cmd, shape)):
            if len(calls) == 1 and n == broken_after:
                raise video_io.DecoderError("ended")
            yield frame
    monkeypatch.setattr(video_io, "_raw_frames", ends)
    got = list(read_frames(info, 160, 90, first=20, max_frames=wanted))
    assert len(calls) == 2 and len(got) == len(good) and all(np.array_equal(a, b) for a, b in zip(got, good))


def test_a_file_that_cannot_be_read_is_reported(tmp_path):
    from printivo_studio.media.video_io import DecoderError
    info = make(tmp_path / "a.mp4", False)
    (tmp_path / "a.mp4").write_bytes(b"no film" * 99)
    with pytest.raises(DecoderError, match="Decoder failed .code 0x"):
        list(read_frames(info, 160, 90))


def test_portrait_is_centred_not_stretched(tmp_path):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=white:s=180x320:r=30:d=0.2",
                    str(tmp_path / "p.mp4")], check=True, creationflags=NO_WINDOW)
    info = probe(tmp_path / "p.mp4")
    assert fit_size(info, 320, 180) == (102, 180)
    f = next(read_frames(info, 320, 180))
    assert f[:, :100].max() < 8 and f[:, 220:].max() < 8 and f[90, 160].min() > 240


@pytest.mark.parametrize("codec,ext,kw", [("libx264", ".mp4", {}), ("libx265", ".mp4", dict(preset="ultrafast")), ("prores_ks", ".mov", dict(alpha=True))])
def test_colour_tags(tmp_path, codec, ext, kw):
    """Players and YouTube guess the colours when a tag is missing, so all four must be in the file."""
    out = tmp_path / ("tags" + ext)
    with VideoWriter(out, 64, 36, Fraction(30), codec=codec, **kw) as v:
        for _ in range(4):
            v.write(np.full((36, 64, 4 if kw.get("alpha") else 3), 120, np.uint8))
    got = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=color_range,color_space,color_transfer,color_primaries", "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip()
    assert got.split(",")[1:] == ["bt709"] * 3 and got.startswith("tv")


@pytest.mark.parametrize("late", [0.034, 0.5])
def test_picture_that_begins_after_the_sound(tmp_path, late):
    """Seen in a real interview clip: every picture stays with its sound, and the last pictures are not lost."""
    from printivo_studio.core.chunks import join_segments
    from printivo_studio.media.verify import verify_output

    def bars(n):                                                                # the frame number as nine black or white bars
        return np.repeat(np.array([[235 if n >> b & 1 else 16 for b in range(9)]], np.uint8), 32, 1).repeat(160, 0)

    def number(f):
        return sum(int(f[80, b * 32 + 16, 1] > 127) << b for b in range(8))

    ff = ["ffmpeg", "-v", "error", "-y"]
    subprocess.run([*ff, "-f", "rawvideo", "-pix_fmt", "gray", "-s", "288x160", "-r", "30", "-i", "-", "-pix_fmt", "yuv420p", "-crf", "8", str(tmp_path / "b.mp4")],
                   input=b"".join(bars(n + 256).tobytes() for n in range(90)), check=True, creationflags=NO_WINDOW)
    src = tmp_path / "late.mp4"
    subprocess.run([*ff, "-itsoffset", str(late), "-i", str(tmp_path / "b.mp4"), "-f", "lavfi", "-i", "sine=440:duration=4", "-c:v", "copy", "-c:a", "aac", str(src)],
                   check=True, creationflags=NO_WINDOW)
    info = probe(src)
    frames = list(read_frames(info, 288, 160))
    shift = round(late * 30)
    assert len(frames) == conformed_count(info) == 90 + shift
    assert [number(f) for f in frames] == [0] * shift + list(range(90))
    assert [number(f) for f in read_frames(info, 288, 160, first=60)] == list(range(60 - shift, 90))
    with VideoWriter(tmp_path / "part.mp4", 288, 160, Fraction(30)) as v:
        for f in frames:
            v.write(f)
    join_segments([tmp_path / "part.mp4"], tmp_path / "out.mp4", info, Fraction(30))
    rows = verify_output(tmp_path / "out.mp4", dict(audio=True, audio_copied=True, source_path=str(src), frames=len(frames), fps="30"))
    assert not [r for r in rows if r["ok"] is False], rows
    subprocess.run([*ff, "-i", str(tmp_path / "out.mp4"), "-itsoffset", "0.12", "-i", str(tmp_path / "out.mp4"), "-map", "0:v", "-map", "1:a", "-c", "copy", str(tmp_path / "wrong.mp4")],
                   check=True, creationflags=NO_WINDOW)
    rows = verify_output(tmp_path / "wrong.mp4", dict(audio=True, audio_copied=True, source_path=str(src), frames=len(frames), fps="30"))
    assert "check_av_start" in [r["name_key"] for r in rows if r["ok"] is False]


# --- HDR films: the colour step remembers its preparation -----------------------------------------------------------------
def hdr_film(path):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=0.4", "-vf", "format=yuv420p10le,setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc:range=tv",
                    "-c:v", "ffv1", str(path)], check=True)
    info = probe(path)
    assert info.is_hdr
    return info


def test_an_hdr_film_looks_the_same_with_the_remembered_preparation(tmp_path, monkeypatch):
    info = hdr_film(tmp_path / "hdr.mkv")
    monkeypatch.setenv("PRINTIVO_HOME", str(tmp_path / "home, with a comma"))                 # FFmpeg cannot take this name: works without
    plain = list(read_frames(info, 640, 360))
    assert "shader_cache" not in video_io.color_filter(info, 640, 360)
    monkeypatch.setenv("PRINTIVO_HOME", str(tmp_path / "my home"))
    first = list(read_frames(info, 640, 360))
    files = list((tmp_path / "my home" / "shaders").iterdir())
    second = list(read_frames(info, 640, 360))
    assert files and len(plain) == len(first) == len(second) == 12
    assert all(np.array_equal(a, b) and np.array_equal(a, c) for a, b, c in zip(plain, first, second))


def test_the_remembered_preparation_cannot_grow_for_ever(tmp_path, monkeypatch):
    monkeypatch.setenv("PRINTIVO_HOME", str(tmp_path))
    video_io.shader_cache()
    for i in range(401):
        (tmp_path / "shaders" / f"z_{i}").write_bytes(b"x")
    video_io.shader_cache()
    assert not list((tmp_path / "shaders").iterdir())


def test_the_graphics_chip_is_opened_once_and_an_old_driver_still_works(tmp_path, monkeypatch):
    monkeypatch.setenv("PRINTIVO_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(video_io, "_one_start", True)
    info = hdr_film(tmp_path / "hdr.mkv")
    once = list(read_frames(info, 640, 360, max_frames=3))
    assert video_io.color_device(info) and video_io._one_start
    monkeypatch.setattr(video_io, "color_device", lambda i: ["-init_hw_device", "vulkan=vk:99", "-filter_hw_device", "vk"] if video_io._one_start else [])
    old = list(read_frames(info, 640, 360, max_frames=3))                                      # FFmpeg refuses, the colour step opens the chip itself
    assert not video_io._one_start and len(once) == len(old) == 3
    assert all(np.array_equal(a, b) for a, b in zip(once, old))
