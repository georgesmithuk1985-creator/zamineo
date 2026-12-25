"""A video that is a little wider than 16:9 stands on the lower edge; mattes cut before 1.0.2 keep the old place."""
import json
import subprocess

import numpy as np
import pytest

from printivo_studio.core.worker import Job
from printivo_studio.media.probe import probe
from printivo_studio.media.video_io import bars_above, read_frames


def make(path, size):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0xc0c0c0:s={size}:r=30:d=0.4", "-pix_fmt", "yuv420p", str(path)], check=True)
    return probe(path)


def bars(info, h=1080):
    f = next(read_frames(info, h * 16 // 9, h, 0, 1))[:, h // 2].mean(-1)
    return int((f[: h // 2] < 60).sum()), int((f[h // 2:] < 60).sum())


@pytest.mark.parametrize("h", [540, 720, 1080, 2160])
def test_wide_picture_has_no_gap_below(tmp_path, h):
    info = make(tmp_path / "a.mp4", "848x464")
    top, below = bars(info, h)
    assert below == 0 and top > 0 and bars_above(info)
    info.bottom = False
    top, below = bars(info, h)
    assert below > 0 and abs(top - below) <= 2


def test_other_shapes_are_unchanged(tmp_path):
    assert bars(make(tmp_path / "b.mp4", "1920x1080")) == (0, 0)
    tall = make(tmp_path / "c.mp4", "1080x1920")
    f = next(read_frames(tall, 1920, 1080, 0, 1))[540].mean(-1)
    left, right = int((f[:960] < 60).sum()), int((f[960:] < 60).sum())
    assert not bars_above(tall) and left > 600 and abs(left - right) <= 2


def test_a_finished_old_matte_keeps_its_place(tmp_path):
    class Old:
        height, width = 1080, 1920
        meta = {}

    class New(Old):
        meta = {"bottom": True}
    make(tmp_path / "a.mp4", "848x464")
    job = Job(dict(source=str(tmp_path / "a.mp4"), project_dir=str(tmp_path), models="", engine="rvm_resnet50"), None)
    assert job.info.bottom
    job._like(Old)
    assert not job.info.bottom
    job._like(New)
    assert job.info.bottom
