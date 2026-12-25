"""Every check of verify.py on small generated files, including files that are broken on purpose."""
import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from printivo_studio.media import verify
from printivo_studio.media.probe import NO_WINDOW, probe
from printivo_studio.media.verify import BT709, conform_report, verify_output
from printivo_studio.media.video_io import read_frames

TAGS = ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"]
X264 = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-threads", "2"]


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *map(str, args)], check=True, creationflags=NO_WINDOW)


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    """source.mp4 (3 s, 30 fps, AAC) and good.mp4: a new picture with the original sound copied."""
    d = tmp_path_factory.mktemp("clips")
    ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=3", "-f", "lavfi", "-i", "anoisesrc=d=3:r=48000:a=0.2:seed=4", *X264, *TAGS,
       "-c:a", "aac", "-shortest", d / "source.mp4")
    ff("-i", d / "source.mp4", *X264, *TAGS, "-c:a", "copy", d / "good.mp4")
    return d


def want(d, **more):
    return dict(codec="h264", width=320, height=180, frames=90, fps="30", duration=3.0, audio=True, audio_copied=True,
                source_path=str(d / "source.mp4"), color=BT709, alpha=False) | more


def failed(rows):
    return {r["name_key"] for r in rows if not r["ok"]}


def value(rows, key):
    return next(r["value"] for r in rows if r["name_key"] == key)


@pytest.mark.parametrize("quick", [False, True])
def test_good_file_passes_every_check(clips, quick):
    done = []
    rows = verify_output(clips / "good.mp4", want(clips), quick=quick, progress=done.append)
    assert failed(rows) == set(), [r for r in rows if not r["ok"]]
    assert {r["name_key"] for r in rows} == set(verify.TEXTS)
    assert all(r["source"] == "measured" for r in rows) and done[-1] == 1.0
    assert quick or value(rows, "check_decode")["decoded"] == 90


def test_every_row_has_short_texts_in_both_languages(clips):
    rows = json.loads(json.dumps(verify_output(clips / "good.mp4", want(clips))))          # as stored in the library
    for r in rows + [r for r in verify_output(clips / "good.mp4", want(clips, width=640, audio=False, alpha=True))]:
        for lang in ("fa", "en"):
            pair = verify.describe(r, lang)
            assert len(pair) == 2 and all(isinstance(x, str) and 0 < len(x) < 90 and "{" not in x and "—" not in x for x in pair), (r, pair)


def test_unreadable_and_missing_files(tmp_path, clips):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes((clips / "good.mp4").read_bytes()[1000:20000])
    for p in (bad, tmp_path / "nothing.mp4"):
        rows = verify_output(p, want(clips))
        assert [r["name_key"] for r in rows] == ["check_open"] and not rows[0]["ok"]


def test_damaged_picture_data_is_found(tmp_path, clips):
    data = bytearray((clips / "good.mp4").read_bytes())
    middle = len(data) // 2
    data[middle:middle + 6000] = b"\x55" * 6000
    (tmp_path / "x.mp4").write_bytes(data)
    assert "check_decode" in failed(verify_output(tmp_path / "x.mp4", want(clips)))


def test_wrong_size_codec_rate_and_colour(clips):
    bad = failed(verify_output(clips / "good.mp4", want(clips, width=3840, height=2160, codec="hevc", fps="30000/1001",
                                                        color=dict(BT709, transfer="arib-std-b67"))))
    assert {"check_size", "check_codec", "check_fps", "check_color"} <= bad


def test_dropped_frames_are_counted(tmp_path, clips):
    ff("-i", clips / "good.mp4", "-vf", "select='not(between(n,40,44))'", "-fps_mode", "vfr", *X264, "-c:a", "copy", tmp_path / "x.mp4")
    rows = verify_output(tmp_path / "x.mp4", want(clips, color=None))
    assert {"check_frames", "check_timestamps"} <= failed(rows)
    assert value(rows, "check_frames") == 85 and value(rows, "check_timestamps")["missing"] == 5


def test_shorter_video_is_found(tmp_path, clips):
    ff("-i", clips / "good.mp4", "-an", "-frames:v", "75", *X264, *TAGS, tmp_path / "v.mp4")
    ff("-i", tmp_path / "v.mp4", "-i", clips / "source.mp4", "-map", "0:v", "-map", "1:a", "-c", "copy", tmp_path / "x.mp4")
    assert {"check_frames", "check_duration", "check_av_end"} <= failed(verify_output(tmp_path / "x.mp4", want(clips)))


@pytest.mark.parametrize("ms, wrong", [(0, False), (100, True), (-100, True)])
def test_shifted_sound(tmp_path, clips, ms, wrong):
    late = ["-itsoffset", f"{ms / 1000}"] if ms > 0 else []
    early = ["-itsoffset", f"{-ms / 1000}"] if ms < 0 else []
    ff(*early, "-i", clips / "good.mp4", *late, "-i", clips / "source.mp4", "-map", "0:v", "-map", "1:a", "-c", "copy", tmp_path / "x.mp4")
    rows = verify_output(tmp_path / "x.mp4", want(clips, frames=90))
    assert ("check_av_start" in failed(rows)) == wrong
    if wrong:
        assert abs(value(rows, "check_av_start") - ms) < 2
    assert "check_audio_identical" not in failed(rows)                         # the packets themselves are untouched


def test_missing_and_re_encoded_sound(tmp_path, clips):
    ff("-i", clips / "good.mp4", "-c", "copy", "-an", tmp_path / "silent.mp4")
    assert "check_audio" in failed(verify_output(tmp_path / "silent.mp4", want(clips)))
    ff("-i", clips / "good.mp4", "-c:v", "copy", "-c:a", "aac", "-b:a", "96k", tmp_path / "again.mp4")
    assert "check_audio_identical" in failed(verify_output(tmp_path / "again.mp4", want(clips)))


def test_cut_out_sound_is_still_the_original(tmp_path, clips):
    ff("-ss", "1", "-t", "1", "-i", clips / "source.mp4", *X264, *TAGS, "-c:a", "copy", tmp_path / "x.mp4")
    rows = verify_output(tmp_path / "x.mp4", want(clips, frames=30, duration=1.0, source_start=1.0))
    assert "check_audio_identical" not in failed(rows), value(rows, "check_audio_identical")


def test_black_and_frozen_pictures(tmp_path, clips):
    ff("-i", clips / "good.mp4", "-vf", "drawbox=c=black:t=fill:enable='between(n,50,52)'", *X264, "-c:a", "copy", tmp_path / "b.mp4")
    rows = verify_output(tmp_path / "b.mp4", want(clips, color=None))
    assert failed(rows) == {"check_black"}
    assert value(rows, "check_black") == {"black": 3, "empty": 0, "first": 50}
    ff("-i", clips / "good.mp4", "-vf", "loop=20:1:40,setpts=N/30/TB,trim=end_frame=90", *X264, "-c:a", "copy", tmp_path / "f.mp4")
    rows = verify_output(tmp_path / "f.mp4", want(clips, color=None))
    assert failed(rows) == {"check_frozen"} and value(rows, "check_frozen")["longest_run"] == 20


def test_repeats_that_the_source_already_has_are_allowed(tmp_path):
    """A 15 fps recording inside a 30 fps file repeats every second picture. That is not our fault."""
    ff("-f", "lavfi", "-i", "testsrc2=s=320x180:r=15:d=2", "-r", "30", *X264, tmp_path / "s.mp4")
    ff("-i", tmp_path / "s.mp4", *X264, tmp_path / "o.mp4")
    rows = verify_output(tmp_path / "o.mp4", dict(frames=60, fps=30, source_path=str(tmp_path / "s.mp4")))
    assert failed(rows) == set() and value(rows, "check_frozen")["repeated"] >= 28
    assert "check_frozen" in failed(verify_output(tmp_path / "o.mp4", dict(frames=60, fps=30)))
    assert failed(verify_output(tmp_path / "o.mp4", dict(source_still=.5))) == set()


def test_prores_with_transparency(tmp_path):
    ff("-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=0.5", "-vf", "format=yuva444p10le,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='if(gt(X,80),1023,0)'",
       "-c:v", "prores_ks", "-profile:v", "4444", tmp_path / "a.mov")
    rows = verify_output(tmp_path / "a.mov", dict(codec="prores", width=160, height=90, frames=15, fps=30, alpha=True))
    assert failed(rows) == set(), rows
    ff("-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=0.5", "-vf", "format=yuva444p10le", "-c:v", "prores_ks", "-profile:v", "4444", tmp_path / "b.mov")
    assert failed(verify_output(tmp_path / "b.mov", dict(alpha=True))) == {"check_alpha"}         # a channel, but nothing in it
    assert "check_alpha" in failed(verify_output(tmp_path / "a.mov", dict(alpha=False)))


def test_unknown_expectation_is_an_error(clips):
    with pytest.raises(ValueError):
        verify_output(clips / "good.mp4", {"heigth": 180})


def test_conform_report_matches_what_ffmpeg_really_does(tmp_path):
    """Variable frame rate like an iPhone: jitter, a missing stretch, and two frames that are too close."""
    pts = "'(N/30 + 0.006*sin(N*1.7) + if(gte(N,30),0.1,0) - if(eq(N,45),0.030,0))/TB'"
    ff("-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=3", "-vf", f"settb=1/600,setpts={pts}", "-fps_mode", "passthrough", "-enc_time_base", "1/600", *X264, tmp_path / "v.mp4")
    i = probe(tmp_path / "v.mp4")
    r = conform_report(i, Fraction(30))
    assert r["source_frames"] == 90 and not r["constant"] and r["duplicated"] >= 3 and r["dropped"] >= 1
    assert r["output_frames"] == r["source_frames"] + r["duplicated"] - r["dropped"]
    real = sum(1 for _ in read_frames(i, 160, 90, fps=Fraction(30)))
    assert real == r["output_frames"], r


def test_conform_report_of_a_constant_file(clips):
    r = conform_report(probe(clips / "source.mp4"))
    assert r["constant"] and (r["duplicated"], r["dropped"], r["output_frames"]) == (0, 0, 90)


def test_pictures_cut_away_by_an_edit_list_are_not_counted(clips, tmp_path):
    """A clip trimmed without encoding again keeps hidden pictures before its first visible one."""
    cut = tmp_path / "trimmed.mp4"
    ff("-ss", "1.5", "-i", clips / "source.mp4", "-map", "0:v", "-c", "copy", cut)
    info = probe(cut)
    stored = int(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames",
                                 "-of", "csv=p=0", str(cut)], capture_output=True, text=True, creationflags=NO_WINDOW).stdout.strip())
    shown = sum(1 for _ in read_frames(info, 160, 90))
    assert stored > shown, "the test clip has no hidden pictures"
    assert conform_report(info)["output_frames"] == shown
    rows = {c["name_key"]: c for c in verify_output(cut, {"frames": shown})}
    assert rows["check_frames"]["ok"] and rows["check_decode"]["ok"], rows
