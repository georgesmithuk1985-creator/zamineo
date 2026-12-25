"""The 1.0.2 speed work: small videos are not cut in 4K, the fast ways give the same result, the times shown are honest."""
import os
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from printivo_studio.core.flow import Control, Progress
from printivo_studio.engines.rvm import FIXED, RVMEngine
from printivo_studio.media.video_io import useful_height

MODELS = Path(os.environ.get("PRINTIVO_MODELS", Path(__file__).resolve().parents[1] / "models"))


@pytest.mark.parametrize("w,h,wanted,used", [(848, 464, 2160, 1080), (848, 464, 720, 720), (848, 464, 1080, 1080), (1280, 720, 2160, 1080), (1920, 1080, 2160, 2160),
                                             (1920, 1080, 720, 720), (3840, 2160, 2160, 2160), (3840, 2160, 1080, 1080), (1080, 1920, 2160, 2160), (720, 1280, 2160, 2160)])
def test_only_small_videos_are_limited_and_only_from_4k_to_1080(w, h, wanted, used):
    assert useful_height(w, h, wanted) == used


def test_fixed_size_network_gives_the_same_matte_and_can_continue():
    slow, fast = (RVMEngine(MODELS / "rvm/rvm_resnet50_fp32.onnx") for _ in range(2))
    if fast.fixed is None:
        pytest.skip("only used with DirectML")
    slow.fixed = None
    rng = np.random.default_rng(1)
    yy, xx = np.mgrid[0:540, 0:960]
    frames = []
    for k in range(6):
        body = ((xx - 480 - 4 * k) / 190) ** 2 + ((yy - 520) / 330) ** 2 < 1
        frames.append(np.clip(np.where(body[..., None], (205, 160, 135), (90, 110, 120)) + rng.normal(0, 5, (540, 960, 3)), 0, 255).astype(np.uint8))
    a, b = [slow.step(f).alpha for f in frames], [fast.step(f).alpha for f in frames]
    assert fast.fast(960, 540) is not None, "the driver refused the fixed-size network"
    d = np.abs(np.stack(a) - np.stack(b))
    assert d.mean() < 1e-3 and (d > 0.02).mean() < 0.005 and np.stack(b).min() >= 0 and np.stack(b).max() <= 1
    again = RVMEngine(MODELS / "rvm/rvm_resnet50_fp32.onnx")                 # stop after 3 pictures, continue in a new process
    for f in frames[:3]:
        again.step(f)
    state = again.export_state()
    again.reset()
    again.import_state(state)
    assert np.abs(np.stack([again.step(f).alpha for f in frames[3:]]) - np.stack(b[3:])).max() < 1e-3


def test_an_unusual_size_uses_the_general_network():
    e = RVMEngine(MODELS / "rvm/rvm_resnet50_fp32.onnx")
    assert e.fast(900, 700) is None and e.fast(640, 360) is None
    assert e.step(np.full((700, 900, 3), 90, np.uint8)).alpha.shape == (700, 900)


def test_measured_speed_leaves_out_the_start(monkeypatch, capsys):
    clock = [0.0]
    monkeypatch.setattr("printivo_studio.core.flow.time.monotonic", lambda: clock[0])
    p = Progress(Control(None), 100)
    clock[0] = 20                                                             # loading the models
    for _ in range(100):
        clock[0] += 0.1
        p.step()
    clock[0] += 50                                                            # bringing back lost parts, joining the pieces
    assert p.seconds_per_frame == pytest.approx(0.1)
    short = Progress(Control(None), 5)
    assert short.seconds_per_frame is None
    for _ in range(5):
        clock[0] += 0.2
        short.step()
    clock[0] += 50
    assert short.seconds_per_frame == pytest.approx(0.2)


def test_two_halves_of_the_edge_engine_are_the_whole():
    from printivo_studio.engines.registry import create_engine
    rng = np.random.default_rng(2)
    frame = rng.integers(60, 200, (540, 960, 3), np.uint8)
    whole, halves = create_engine("rvm_hair", MODELS), create_engine("rvm_hair", MODELS)
    for _ in range(2):
        a, b = whole.step(frame).alpha, halves.second(frame, halves.first(frame)).alpha
        assert np.abs(a - b).max() < 1e-4
