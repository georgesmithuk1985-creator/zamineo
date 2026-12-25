"""The fast OpenCL picture must be the same picture as the ONNX graph (at most rounding of one 8 bit step)."""
import cv2
import numpy as np
import pytest

from printivo_studio.engines.rvm import make_session
from printivo_studio.pipeline import render_cl, render_graph as rg

device = render_cl.pick_device()
pytestmark = pytest.mark.skipif(device is None, reason="no graphics card with OpenCL")


def scene(w, h, aw, ah):
    rng = np.random.default_rng(3)
    noise = rng.normal(0, 6, (h, w, 3))
    frame = np.clip(cv2.resize(rng.integers(0, 255, (18, 32, 3), np.uint8), (w, h), interpolation=cv2.INTER_CUBIC) + noise, 0, 255).astype(np.uint8)
    studio = cv2.resize(rng.integers(0, 255, (9, 16, 3), np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)
    a = np.zeros((ah, aw), np.uint8)
    cv2.ellipse(a, (aw // 2, ah), (aw // 4, int(ah * 0.8)), 0, 0, 360, 255, -1)
    for k in range(40):                                                     # hair: thin half-transparent lines
        x = aw // 2 + (k - 20) * aw // 90
        cv2.line(a, (x, ah // 3), (x + (k % 7 - 3) * 6, ah // 9), 160, 1, cv2.LINE_AA)
    a = cv2.GaussianBlur(a, (0, 0), ah / 500)
    maps = lambda c, lo, hi: np.ascontiguousarray(cv2.GaussianBlur(rng.uniform(lo, hi, (rg.MAP_H, rg.MAP_W, c)).astype(np.float32), (0, 0), 4).reshape(rg.MAP_H, rg.MAP_W, c).transpose(2, 0, 1)[None])
    return dict(frame=frame, alpha=a, bg=studio, light=maps(3, 0.5, 1.5), shadow=maps(1, 0, 0.5), wrap=maps(3, 0, 0.2),
                gain=np.float32([1.05, 1.0, 0.93]).reshape(1, 3, 1, 1), p=np.float32([0.1, 0.95, 0.4, 0.6]))


@pytest.mark.parametrize("h,ah,clear", [(1080, 1080, False), (1080, 540, False), (720, 720, False), (2160, 1080, False), (1440, 540, False), (1080, 540, True)])
def test_same_picture_as_the_onnx_graph(h, ah, clear):
    w, aw = h * 16 // 9, ah * 16 // 9
    feed = scene(w, h, aw, ah)
    slow = {k: v for k, v in feed.items() if not (clear and k in ("bg", "shadow", "wrap"))}
    a = make_session(rg.build(w, h, aw, ah, clear)).run(None, slow)[0].astype(np.int16)
    fast = render_cl.CLRender(w, h, aw, ah, clear, device)
    b = fast.run(None, slow)[0].astype(np.int16)
    d = np.abs(a - b)
    print(h, ah, clear, "max", d.max(), "share of changed values", (d > 0).mean())
    assert a.shape == b.shape and d.max() <= 1 and (d > 0).mean() < 0.01
    assert (fast.run(None, slow)[0] == b).all()                              # nothing is left over from the picture before
