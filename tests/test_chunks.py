"""Pieces joined without re-encoding must give exact timestamps, exact pictures and the untouched sound track."""
import json
import subprocess
from fractions import Fraction

import numpy as np
import pytest

from printivo_studio.core.chunks import AlphaStore, GrayWriter, join_segments, save_state, SEG
from printivo_studio.media.probe import NO_WINDOW, probe
from printivo_studio.media.video_io import VideoWriter, read_frames


def run(*a):
    return subprocess.run(a, capture_output=True, text=True, check=True, creationflags=NO_WINDOW).stdout


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    p = tmp_path_factory.mktemp("s") / "src.mov"
    run("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=3", "-f", "lavfi", "-i", "sine=500:d=3", "-c:v", "libx264", "-c:a", "aac", str(p))
    return probe(p)


@pytest.mark.parametrize("codec,kw,fps", [("libx264", dict(crf=18, preset="fast"), "30"), ("libx265", dict(crf=20, preset="ultrafast"), "30000/1001"),
                                          ("libx264", dict(bitrate_mbps=4, preset="medium"), "60"), ("prores_ks", dict(alpha=True), "25")])
def test_join(tmp_path, source, codec, kw, fps):
    fps, ext = Fraction(fps), ".mov" if codec == "prores_ks" else ".mp4"
    frames, parts = list(read_frames(source, 320, 180)), []
    for i in range(3):
        parts.append(tmp_path / f"seg {i}'{ext}")                        # blank and quote in the name
        with VideoWriter(parts[-1], 320, 180, fps, codec=codec, keyint=30, threads=2, **kw) as v:
            for f in frames[i * 30:i * 30 + 30]:
                v.write(f if not kw.get("alpha") else np.dstack([f, np.full((180, 320), 255, np.uint8)]))
    out = tmp_path / ("خروجی" + ext)
    join_segments(parts, out, source, fps, hevc=codec == "libx265")
    pts = [float(x.strip().strip(",")) for x in run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=best_effort_timestamp_time", "-of", "csv=p=0", str(out)).split()]
    assert len(pts) == 90 and pts[0] == 0
    assert np.allclose(np.diff(pts), float(1 / fps), atol=1e-4)
    back = list(read_frames(probe(out), 320, 180))
    assert len(back) == 90
    assert max(float(np.abs(a.astype(int) - b).mean()) for a, b in zip(back, frames)) < 6
    digest = lambda p, s: run("ffmpeg", "-v", "error", "-i", str(p), "-map", s, "-c", "copy", "-f", "md5", "-")
    assert digest(out, "0:a:0") == digest(source.path, "0:a:0")


def test_alpha_store(tmp_path):
    meta = dict(first=5, count=SEG + 9, width=64, height=36)
    s = AlphaStore.create(tmp_path / "a", **meta)
    value = lambda n: np.full((36, 64), n % 251, np.uint8)
    for i, n in ((0, SEG), (1, 9)):
        w = GrayWriter(s.seg(i), 64, 36, Fraction(30))
        for k in range(n):
            w.write(value(5 + i * SEG + k))
        w.close()
        assert not s.complete                                           # no marker yet: the piece does not count
        save_state(s.state(i), engine={"x": np.arange(3)})
    assert s.complete and s.covers(5) and not s.covers(4)
    for start in (5, 37, 5 + SEG - 2, 5 + SEG + 3):
        got = list(s.read(start))
        assert len(got) == 5 + SEG + 9 - start and all((a == value(start + k)).all() for k, a in enumerate(got))
    w = GrayWriter(s.dir / "patch_1.mkv", 64, 36, Fraction(30))
    for _ in range(6):
        w.write(np.full((36, 64), 255, np.uint8))
    w.close()
    (s.dir / "patch_1.json").write_text(json.dumps(dict(id="1", first=5 + SEG - 3, count=6)))
    got = list(s.read(5 + SEG - 5))
    assert [int(a[0, 0]) for a in got[:9]] == [value(5 + SEG - 5)[0, 0], value(SEG + 1)[0, 0]] + [255] * 6 + [value(5 + SEG + 3)[0, 0]]
    assert AlphaStore.create(tmp_path / "a", **meta).complete            # same settings: everything is reused
    assert AlphaStore.create(tmp_path / "a", **{**meta, "first": 6}).frames_ready == 0
