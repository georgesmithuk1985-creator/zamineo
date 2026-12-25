"""Hand corrections on a synthetic moving hand, so the true matte is known for every frame."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from printivo_studio.pipeline.corrections import CorrectionSet, propagate, rasterize_strokes, snap_to_edges

W, H, N, KEY = 320, 180, 25, 12


def texture(seed, colour, w=W * 2, h=H * 2):
    n = np.random.default_rng(seed).normal(0, 1, (h, w)).astype(np.float32)
    n = cv2.GaussianBlur(n, (0, 0), 2.5)
    return np.clip(np.float32(colour) + (n / n.std() * 14)[..., None], 0, 255).astype(np.uint8)


ROOM, SKIN = texture(1, (70, 90, 110)), texture(2, (205, 150, 120))


def place(t):
    return 90 + 4 * (t - KEY), 90 + (t - KEY)          # 4 px per frame


def scene(t, wall_from=None):
    """(picture, true hand matte). With wall_from the hand moves behind a wall that starts at that column."""
    a = np.zeros((H, W), np.uint8)
    cv2.ellipse(a, place(t), (26, 18), 20, 0, 360, 255, -1, cv2.LINE_AA)
    x, y = place(t)
    skin = np.roll(SKIN, (y, x), (0, 1))[:H, :W]
    f = np.where((a > 127)[..., None], skin, ROOM[:H, :W])
    if wall_from:
        f[:, wall_from:] = texture(3, (60, 130, 60))[:H, wall_from:W]
        a[:, wall_from:] = 0
    return f.astype(np.uint8), a


def reader(**kw):
    return lambda first, count: (scene(t, **kw)[0] for t in range(first, first + count))


def stroke(t, mode="keep", size=.075):
    x, y = place(t)
    return [{"mode": mode, "size": size, "points": [[(x - 11) / W, (y - 4) / H], [(x + 11) / W, (y + 4) / H]]}]


def missing(first, count):
    return (np.zeros((H, W), np.uint8) for _ in range(count))


def iou(a, b):
    a, b = a > .5, b > .5
    return (a & b).sum() / max(1, (a | b).sum())


def test_brush_is_measured_in_picture_height_with_a_soft_edge():
    keep, remove = rasterize_strokes([{"mode": "keep", "size": .1, "points": [[.5, .5]]}], 400, 200)
    assert remove.max() == 0 and keep[100, 200] == 1
    row = keep[100]
    assert abs(row[220] - .5) < .08 and row[212] == 1 and row[228] == 0      # radius 20 px
    keep, remove = rasterize_strokes([{"mode": "keep", "size": .1, "points": [[.5, .5]]},
                                      {"mode": "remove", "size": .05, "points": [[.5, .5]]}], 400, 200)
    assert remove[100, 200] == 1 and keep[100, 200] == 0 and keep[100, 214] > .9


def test_strokes_outside_the_picture_and_empty_strokes_do_not_fail():
    keep, _ = rasterize_strokes([{"mode": "keep", "size": .2, "points": [[-.05, .5], [1.05, .5]]},
                                 {"mode": "keep", "size": .1, "points": []}], 100, 50)
    assert keep[25].min() == 1 and keep[0].max() == 0
    with pytest.raises(ValueError):
        rasterize_strokes([{"mode": "erase", "size": .1, "points": [[.5, .5]]}], 10, 10)


def test_rough_stroke_snaps_to_the_real_edge():
    f, true = scene(KEY)
    keep, _ = rasterize_strokes(stroke(KEY, size=.09), W, H)
    snapped = snap_to_edges(f, keep, 6)
    assert iou(snapped, true / 255) > iou(keep, true / 255) + .04
    assert iou(snapped, true / 255) > .9


def test_missing_hand_is_followed_in_both_directions(tmp_path):
    c = CorrectionSet.load(tmp_path / "corrections")
    c.add(7, KEY, stroke(KEY, size=.09), 0, N - 1, reader(), missing)
    assert c.ranges()[0][:2] == (0, N)
    values = []
    for t in range(N):
        f, true = scene(t)
        values.append(iou(c.apply(t, f, np.zeros((H, W), np.float32)), true / 255))
    assert min(values) > .8, values


def test_mask_never_ghosts_when_the_hand_is_hidden(tmp_path):
    kw, wall = dict(wall_from=130), 130
    c = CorrectionSet.load(tmp_path)
    c.add(1, KEY, stroke(KEY), 0, 40, reader(**kw), missing)
    for t in range(KEY, 41):
        f, true = scene(t, **kw)
        a = c.apply(t, f, np.zeros((H, W), np.float32))
        assert (a[:, wall + 6:] > .3).sum() == 0, t                        # nothing painted on the wall
    lo, hi, _ = c.ranges()[0]
    assert hi <= 34                                                        # the hand is fully hidden at frame 32


def test_remove_takes_away_only_the_painted_piece(tmp_path):
    c = CorrectionSet.load(tmp_path)
    full = np.ones((H, W), np.float32)
    ones = lambda first, count: (np.full((H, W), 255, np.uint8) for _ in range(count))
    c.add(2, KEY, stroke(KEY, "remove"), KEY - 2, KEY + 2, reader(), ones)
    f, true = scene(KEY + 2)
    a = c.apply(KEY + 2, f, full)
    x, y = place(KEY + 2)
    assert a[y, x] < .05 and a[:, :30].min() == 1 and full.min() == 1      # the input is never changed


def test_saved_set_gives_the_same_result_and_names_follow_the_data(tmp_path):
    c = CorrectionSet.load(tmp_path / "none")
    assert c.ranges() == []
    c.add(1, KEY, stroke(KEY), KEY - 3, KEY + 3, reader(), missing)
    c.add(2, KEY, stroke(KEY, "remove", .03), KEY - 3, KEY + 3, reader(), missing)
    again = CorrectionSet.load(tmp_path / "none")
    assert again.ranges() == c.ranges() and len({n for *_, n in c.ranges()}) == 2
    f, _ = scene(KEY - 1)
    zero = np.zeros((H, W), np.float32)
    assert np.array_equal(again.apply(KEY - 1, f, zero), c.apply(KEY - 1, f, zero))
    assert again.apply(500, f, zero) is zero                                # outside every range nothing is touched
    before = c.ranges()[0][2]
    c.add(1, KEY, stroke(KEY, size=.05), KEY - 3, KEY + 3, reader(), missing)
    assert c.ranges()[0][2] != before
    c.remove(1)
    assert len(CorrectionSet.load(tmp_path / "none").ranges()) == 1
    assert sum(f.stat().st_size for f in (tmp_path / "none").iterdir()) < 60_000


def test_works_when_the_matte_is_larger_than_the_stored_mask(tmp_path):
    big = lambda t: cv2.resize(scene(t)[0], (W * 4, H * 4), interpolation=cv2.INTER_CUBIC)
    c = CorrectionSet.load(tmp_path)
    c.add(1, KEY, stroke(KEY, size=.09), KEY, KEY + 1, lambda a, n: (big(t) for t in range(a, a + n)),
          lambda a, n: (np.zeros((H * 4, W * 4), np.uint8) for _ in range(n)))
    a = c.apply(KEY + 1, big(KEY + 1), np.zeros((H * 4, W * 4), np.float32))
    true = cv2.resize(scene(KEY + 1)[1], (W * 4, H * 4), interpolation=cv2.INTER_CUBIC) / 255
    assert a.shape == (H * 4, W * 4) and a.dtype == np.float32 and iou(a, true) > .88


def test_propagate_stops_at_a_cut():
    f = [scene(t)[0] for t in range(4)] + [255 - scene(t)[0][::-1] for t in range(4)]
    m, _ = rasterize_strokes(stroke(0), W, H)
    assert len(list(propagate(m, f[0], f[1:]))) == 3


def test_the_film_is_opened_only_once_for_a_correction(tmp_path):
    """Every start of the decoder takes seconds with an HDR film."""
    asked = []
    read = reader()
    c = CorrectionSet.load(tmp_path)
    c.add(1, KEY, stroke(KEY, size=.09), 0, N - 1, lambda first, n: (asked.append((first, n)), read(first, n))[1], missing)
    assert asked == [(0, N)] and c.ranges()[0][:2] == (0, N)
