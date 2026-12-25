"""The export uses the smoothed matte of the preview, and tells a calm presenter from a frozen picture."""
import json
import subprocess
from fractions import Fraction

import numpy as np
import pytest

from printivo_studio.core import worker as W
from printivo_studio.core.chunks import SEG, AlphaStore, GrayWriter, save_state
from printivo_studio.media import verify
from printivo_studio.media.video_io import read_gray


def person_film(n, step, scale=1.0, frozen=(), room=0):
    """Small grey pictures: a textured presenter that moves `step` px per picture; film = still studio, frozen pictures repeat."""
    rng = np.random.default_rng(1)
    texture = np.kron(rng.integers(60, 230, (30, 20)), np.ones((3, 3)))[:60, :40].astype(np.float32)
    studio = np.kron(rng.integers(20, 120, (30, 54)), np.ones((3, 3)))[:90, :160].astype(np.uint8)
    people, film = [], []
    for k in range(n):
        x = 40 + step * k
        p = np.zeros((90, 160), np.float32)
        a, b = int(x), x - int(x)
        p[25:85, a:a + 40] += (1 - b) * texture
        p[25:85, a + 1:a + 41] += b * texture
        g = studio.astype(np.float32)
        g[p > 0] = (g + scale * (p - g))[p > 0]
        people.append(p.astype(np.uint8))
        film.append(film[-1] if k in frozen else (g + rng.normal(0, .4, g.shape)).clip(0, 255).astype(np.uint8))
    return people, film


def look_at(people, film):
    c = verify._FreezeCheck(lambda n: people[n] if n < len(people) else None)
    c.cut()
    for n, g in enumerate(film):
        c.add(n, g)
    return c.result()


def test_a_calm_presenter_is_not_a_frozen_picture():
    assert look_at(*person_film(60, 0.0)) == (0, 0)
    assert look_at(*person_film(60, 0.01, .6)) == (0, 0)


@pytest.mark.parametrize("step, scale", [(.5, 1.0), (.5, .6), (.1, .8)])
def test_a_stop_is_found(step, scale):
    assert look_at(*person_film(60, step, scale))[0] == 0
    n, longest = look_at(*person_film(60, step, scale, frozen=range(20, 40)))
    assert longest >= 12 and n >= 12


def test_a_film_that_never_moves_is_found():
    people, film = person_film(60, .5)
    assert look_at(people, [film[0]] * 60)[0] > 30


@pytest.fixture()
def job(tmp_path):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=0.4", "-pix_fmt", "yuv420p", str(tmp_path / "a.mp4")], check=True)
    j = W.Job(dict(source=str(tmp_path / "a.mp4"), project_dir=str(tmp_path / "p"), models="", engine="rvm_resnet50"), None)
    (tmp_path / "p").mkdir(exist_ok=True)
    return j


def test_the_stored_piece_changes_its_name_with_smoothing_and_repairs(job, tmp_path):
    store = AlphaStore.create(tmp_path / "alpha", first=0, count=300, width=64, height=36)
    job.look.temporal = .7
    plain = job._smooth_file(store, [], 1)
    repaired = job._smooth_file(store, [(SEG + 5, SEG + 9, "c1")], 1)
    assert plain != repaired and plain == job._smooth_file(store, [(0, 9, "c1")], 1)       # a repair elsewhere does not matter
    job.look.temporal = .4
    assert job._smooth_file(store, [], 1) != plain
    job.look.temporal = 0
    assert job._smooth_file(store, [], 1) is None and job._smooth_file(store, [(0, 9, "p1")], 0) is None
    assert job._smooth_file(store, [(0, 9, "c1")], 0) is not None


def test_a_new_matte_removes_the_old_smoothed_pieces(tmp_path):
    store = AlphaStore.create(tmp_path / "alpha", first=0, count=30, width=64, height=36)
    w = GrayWriter(store.dir / "smooth_00000_abc.mkv", 64, 36, Fraction(30))
    pictures = np.random.default_rng(0).integers(0, 256, (5, 36, 64), np.uint8)
    for p in pictures:
        w.write(p)
    w.close()
    assert np.array_equal(np.stack(list(read_gray(store.dir / "smooth_00000_abc.mkv", 64, 36))), pictures)
    AlphaStore.create(tmp_path / "alpha", first=0, count=31, width=64, height=36)
    assert not list((tmp_path / "alpha").glob("smooth_*"))
