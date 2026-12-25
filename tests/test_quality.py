"""Quality control on a synthetic presenter whose true matte is known. Each defect is injected on purpose."""
import io
import json
import pickle
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from printivo_studio.pipeline import quality
from printivo_studio.pipeline.quality import KINDS, QualityMonitor, analyse_stats, describe

W, H, N = 640, 360, 24


def texture(seed, colour, spread=16):
    n = cv2.GaussianBlur(np.random.default_rng(seed).normal(0, 1, (H * 2, W * 2)).astype(np.float32), (0, 0), 2)
    return np.clip(np.float32(colour) + (n / n.std() * spread)[..., None], 0, 255).astype(np.uint8)


ROOM, SHIRT = texture(1, (190, 180, 160)), texture(2, (60, 60, 120))


def person(t):
    """Head, body and a raised hand; everything sways slowly and the hand moves 3 px per frame."""
    x = 320 + round(3 * np.sin(t / 5))
    a = np.zeros((H, W), np.uint8)
    cv2.ellipse(a, (x, 330), (90, 150), 0, 0, 360, 255, -1, cv2.LINE_AA)
    cv2.circle(a, (x, 130), 48, 255, -1, cv2.LINE_AA)
    hand = (x + 150, 150 + 3 * (t % 20))
    cv2.line(a, (x + 60, 250), hand, 255, 26, cv2.LINE_AA)
    cv2.circle(a, hand, 24, 255, -1, cv2.LINE_AA)
    return a, x, hand


def picture(t):
    a, x, _ = person(t)
    f = a[..., None].astype(np.float32) / 255
    return (np.roll(SHIRT, x, 1)[:H, :W] * f + ROOM[:H, :W] * (1 - f)).astype(np.uint8)


PICTURES = [picture(t) for t in range(N)]


def run(change=lambda t, a: a, pictures=PICTURES, monitor=None, first=0):
    m = monitor or QualityMonitor(30)
    rows = [m.update(first + k, f, change(first + k, person(first + k)[0]).astype(np.float32) / 255) for k, f in enumerate(pictures)]
    return m.finish(), rows


def during(lo, hi, f):
    return lambda t, a: f(t, a.copy()) if lo <= t < hi else a


def without_hand(t, a):
    return cv2.circle(a, person(t)[2], 34, 0, -1)


def with_hole(t, a):
    return cv2.circle(a, (person(t)[1], 280), 9, 0, -1)


def with_island(t, a):
    return cv2.circle(a, (80, 120), 12, 255, -1)


def with_chair(t, a):
    return cv2.rectangle(a, (150, 270), (240, 359), 255, -1)


def breathing(t, a):
    return (cv2.dilate if t % 2 else cv2.erode)(a, np.ones((3, 3), np.uint8))


def test_clean_matte_raises_nothing_and_rows_are_plain_json():
    issues, rows = run()
    assert issues == []
    assert json.loads(json.dumps(rows)) == rows
    assert rows[0]["flicker"] is None and all(isinstance(r["flicker"], float) for r in rows[1:])


@pytest.mark.parametrize("kind, defect", [("lost_part", without_hand), ("hole", with_hole), ("extra_blob", with_island),
                                          ("area_jump", with_chair), ("empty", lambda t, a: a * 0)])
def test_three_frame_defect_is_one_issue_with_the_right_frames(kind, defect):
    issues, _ = run(during(9, 12, defect))
    assert [i["kind"] for i in issues] == [kind], issues
    assert (issues[0]["frame"], issues[0]["end_frame"]) == (9, 11)
    assert issues[0]["severity"] in ("high", "medium", "low") and issues[0]["measured"]["value"] >= 0


def test_a_part_that_stays_away_is_marked_until_it_returns():
    issues, _ = run(during(6, 20, without_hand))
    assert [i["kind"] for i in issues] == ["lost_part"] and issues[0]["frame"] == 6 and issues[0]["end_frame"] >= 17


def test_flicker_is_found_and_measured():
    issues, rows = run(during(8, 18, breathing))
    assert [i["kind"] for i in issues] == ["flicker"] and 7 <= issues[0]["frame"] <= 9 and 16 <= issues[0]["end_frame"] <= 19
    assert max(r["flicker"] for r in rows[9:18]) > 5 * max(r["flicker"] for r in rows[1:8])


def test_halo_is_found_when_the_matte_is_too_wide():
    issues, _ = run(lambda t, a: cv2.dilate(a, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))))
    halo = [i for i in issues if i["kind"] == "halo"]                       # its rim also crawls over the still room: flicker
    assert [(i["frame"], i["end_frame"]) for i in halo] == [(0, N - 1)] and halo[0]["severity"] == "high"


def test_hole_from_the_first_frame_is_dated_back():
    issues, _ = run(during(0, 7, with_hole))
    assert [i["kind"] for i in issues] == ["hole"] and (issues[0]["frame"], issues[0]["end_frame"]) == (0, 6)


def test_hand_entering_at_the_border_is_not_an_extra_piece():
    def enter(t):
        a = np.zeros((H, W), np.uint8)
        cv2.circle(a, (560, H + 40 - 3 * t), 40, 255, -1, cv2.LINE_AA)
        return a
    m = QualityMonitor(30)
    for t in range(N):
        f = enter(t)[..., None] / 255
        img = (np.roll(SHIRT, (-3 * t, 0), (0, 1))[:H, :W] * f + PICTURES[t] * (1 - f)).astype(np.uint8)
        m.update(t, img, np.maximum(person(t)[0], enter(t)).astype(np.float32) / 255)
    assert m.finish() == []


def test_missing_hand_in_fast_motion_is_found_with_the_learned_room():
    """40 px per frame: optical flow is lost, but the place of the hand does not show the empty room."""
    def scene(t):
        a = np.zeros((H, W), np.uint8)
        cv2.ellipse(a, (320, 330), (90, 150), 0, 0, 360, 255, -1, cv2.LINE_AA)
        hand = (500, 60 + abs(40 * t % 400 - 200))
        body = a.copy()
        cv2.line(a, (340, 230), hand, 255, 30, cv2.LINE_AA)
        cv2.circle(a, hand, 28, 255, -1, cv2.LINE_AA)
        f = a[..., None].astype(np.float32) / 255
        return (np.roll(SHIRT, 40 * t, 0)[:H, :W] * f + ROOM[:H, :W] * (1 - f)).astype(np.uint8), a, body

    def watch(lost):
        m = QualityMonitor(30)
        for t in range(N):
            image, whole, body = scene(t)
            m.update(t, image, body if t in lost else whole)
        return m.finish()
    assert [i for i in watch(()) if i["kind"] != "flicker"] == []
    lost = [i for i in watch(range(14, 17)) if i["kind"] == "lost_part"]
    assert [(i["frame"], i["end_frame"]) for i in lost] == [(14, 16)], lost


def test_scene_cut_is_not_a_defect():
    other = [255 - p[:, ::-1] for p in PICTURES[12:]]
    m = QualityMonitor(30)
    rows = [m.update(t, p, (person(t)[0] if t < 12 else person(t)[0][:, ::-1]).astype(np.float32) / 255) for t, p in enumerate(PICTURES[:12] + other)]
    assert [r["frame"] for r in rows if r["cut"]] == [12] and m.finish() == []


def test_resume_after_a_crash_gives_identical_rows():
    change = during(9, 16, without_hand)
    issues, rows = run(change)
    m = QualityMonitor(30)
    head = [m.update(t, PICTURES[t], change(t, person(t)[0]).astype(np.float32) / 255) for t in range(11)]
    buffer = io.BytesIO()
    np.savez_compressed(buffer, **m.export_state())
    buffer.seek(0)
    n = QualityMonitor(30)
    n.import_state(np.load(buffer))
    n = pickle.loads(pickle.dumps(n))
    again, tail = run(change, PICTURES[11:], n, first=11)
    assert head + tail == rows and again == issues
    # Saved rows give the same answer, also when some frames were measured twice.
    assert analyse_stats(rows, 30) == issues == QualityMonitor.analyse_stats(iter(rows[:13] + rows[9:]), 30)


def test_a_jump_in_frame_numbers_restarts_the_comparison():
    m = QualityMonitor(30)
    m.update(0, PICTURES[0], person(0)[0])                                   # uint8 mattes are accepted as well
    assert m.update(9, PICTURES[9], person(9)[0])["paired"] is False


def test_neighbours_are_merged_within_the_window():
    base = {"frame": 0, "area_pct": 25.0}
    bad = {5, 6, 13, 30}
    rows = [dict(base, frame=t, lost_pct=2.0 if t in bad else 0.0) for t in range(40)]
    assert [(i["frame"], i["end_frame"]) for i in analyse_stats(rows, 30)] == [(5, 13), (30, 30)]
    assert [(i["frame"], i["end_frame"]) for i in analyse_stats(rows, 10)] == [(5, 6), (13, 13), (30, 30)]


def test_sentences_hold_the_measured_value():
    for kind in KINDS:
        assert f"issue_{kind}" in quality.TEXTS
        issue = {"kind": kind, "frame": 4, "end_frame": 6, "measured": {"value": 12.34}}
        for lang in ("fa", "en"):
            text = describe(issue, lang)
            assert "12.3" in text and "3" in text and "{" not in text and "—" not in text and "score" not in text.lower()


def test_memory_does_not_grow():
    m = QualityMonitor(30)
    sizes = []
    for t in range(N):
        m.update(t, PICTURES[t], person(t)[0])
        sizes.append(sum(v.nbytes for v in m.export_state().values()))
    assert max(sizes[5:]) - min(sizes[5:]) < 2000
