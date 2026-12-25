"""Smoothing on the graphics card and on the processor must give the same matte."""
import cv2
import numpy as np
import pytest

from printivo_studio.engines.common import EdgeFusion
from printivo_studio.pipeline import render_cl

pytestmark = pytest.mark.skipif(render_cl.pick_device() is None, reason="no graphics card with OpenCL")


def film(w, h, n=6):
    rng = np.random.default_rng(5)
    room = cv2.resize(rng.integers(40, 215, (h // 12, w // 12, 3), np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)
    skin = cv2.resize(rng.integers(120, 235, (h // 9, w // 9, 3), np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)
    for i in range(n):
        a = np.zeros((h, w), np.uint8)
        x = int(w * 0.5 + i * h / 300)                                          # slow body, fast hand
        cv2.ellipse(a, (x, h), (w // 6, int(h * 0.7)), 0, 0, 360, 255, -1, cv2.LINE_AA)
        cv2.circle(a, (int(w * 0.2 + i * h / 25), h // 2), h // 14, 255, -1, cv2.LINE_AA)
        a = np.clip(cv2.GaussianBlur(a, (0, 0), h / 400).astype(np.float32) / 255 + rng.normal(0, 0.03, (h, w)).astype(np.float32) * (a > 0), 0, 1).astype(np.float32)
        body = cv2.warpAffine(skin, np.float32([[1, 0, i * h / 300], [0, 1, 0]]), (w, h), borderMode=cv2.BORDER_REFLECT)
        yield (body * a[..., None] + room * (1 - a[..., None])).astype(np.uint8), a


@pytest.mark.parametrize("h", [540, 1080, 2160])
def test_same_matte_as_on_the_processor(h, monkeypatch):
    card, processor = EdgeFusion(0.5), EdgeFusion(0.5)
    monkeypatch.setattr(processor, "_on_the_card", lambda *a: None)
    changed = 0
    for f, a in film(h * 16 // 9, h):
        x, y = card(f, a), processor(f, a)
        d = np.abs(x - y)
        changed = max(changed, float(np.abs(y - a).max()))
        assert d.max() < 0.012 and d.mean() < 1e-4, (d.max(), d.mean())
    assert card.card is not None, "the card was not used"
    assert changed > 0.02                                                       # the smoothing really did something


def test_it_continues_exactly_after_a_stop():
    pictures = list(film(960, 540))
    whole = EdgeFusion(0.5)
    want = [whole(*p) for p in pictures]
    first = EdgeFusion(0.5)
    for p in pictures[:3]:
        first(*p)
    second = EdgeFusion(0.5)
    second.import_state(first.export_state())
    assert all(np.array_equal(second(*p), w) for p, w in zip(pictures[3:], want[3:]))


def test_a_failing_card_falls_back_to_the_processor(monkeypatch):
    good, bad = EdgeFusion(0.5), EdgeFusion(0.5)
    pictures = list(film(960, 540, 4))
    for i, p in enumerate(pictures):
        if i == 2:
            monkeypatch.setattr(bad.card, "step", lambda *a: (_ for _ in ()).throw(RuntimeError("card lost")))
        assert np.abs(good(*p) - bad(*p)).max() < 0.012
    assert bad.card is None
