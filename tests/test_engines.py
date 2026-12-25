"""Every registered engine: runs, keeps the contract, continues exactly after a stop. Small frames, three steps."""
import os
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from printivo_studio.engines import registry
from printivo_studio.engines.base import MattingEngine

ROOT = Path(__file__).resolve().parents[1]
MODELS = Path(os.environ.get("PRINTIVO_MODELS", ROOT / "models"))
W, H = 960, 540


@pytest.fixture(scope="module")
def frames():
    """A real presenter over a textured background, moving a few pixels per frame; falls back to a drawn figure."""
    clip = ROOT / "samples/input/gt/0002"
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    room = np.stack([120 + 60 * np.sin(xx / 37), 130 + 50 * np.cos(yy / 23), 110 + 40 * np.sin((xx + yy) / 51)], -1)
    out = []
    for i in range(3):
        color, matte = clip / f"fgr/{i:04d}.jpg", clip / f"pha/{i:04d}.jpg"
        if color.is_file() and matte.is_file():
            fg = cv2.cvtColor(cv2.resize(cv2.imread(str(color)), (W, H), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
            a = cv2.resize(cv2.imread(str(matte), 0), (W, H), interpolation=cv2.INTER_AREA).astype(np.float32)[..., None] / 255
        else:
            a = np.zeros((H, W), np.float32)
            cv2.ellipse(a, (480 + 3 * i, 220), (70, 95), 0, 0, 360, 1, -1)
            cv2.ellipse(a, (480 + 3 * i, 560), (210, 260), 0, 0, 360, 1, -1)
            fg, a = np.full((H, W, 3), (205, 160, 135), np.float32), a[..., None]
        out.append((fg * a + room * (1 - a)).clip(0, 255).astype(np.uint8))
    return out


@pytest.fixture(scope="module", params=list(registry.ENGINES))
def engine(request):
    spec = registry.ENGINES[request.param]
    if registry.missing_files(spec, MODELS):
        pytest.skip("model files are not on this PC")
    eng = registry.create_engine(request.param, MODELS)
    yield eng
    eng.close()


def test_three_frames_and_resume(engine, frames):
    assert isinstance(engine, MattingEngine)
    engine.reset()
    a = [engine.step(f).alpha for f in frames[:2]]
    state = {k: np.array(v) for k, v in engine.export_state().items()}
    a.append(engine.step(frames[2]).alpha)
    for m in a:
        assert m.shape == (H, W) and m.dtype == np.float32
        assert np.isfinite(m).all() and m.min() >= 0 and m.max() <= 1.0001
    assert 0.1 < a[2].mean() < 0.8, "the presenter was not found"
    assert a[2][H - 40:, W // 2 - 20:W // 2 + 20].mean() > 0.98, "hole in the body"

    engine.reset()                                   # a new process after a crash starts empty ...
    engine.import_state(state)                       # ... and continues with the stored memory
    again = engine.step(frames[2]).alpha
    assert np.abs(again - a[2]).max() < 2e-3


def test_state_is_savable(engine, frames, tmp_path):
    engine.reset()
    engine.step(frames[0])
    state = engine.export_state()
    np.savez(tmp_path / "state.npz", **state)
    with np.load(tmp_path / "state.npz") as z:
        assert set(z.files) == set(state)
        engine.import_state({k: z[k] for k in z.files})
    engine.reset()
    assert engine.export_state() == {}


@pytest.mark.parametrize("key", list(registry.ENGINES))
def test_missing_model_is_a_clear_error(key, tmp_path):
    spec = registry.ENGINES[key]
    assert registry.missing_files(spec, tmp_path) == list(spec.files)
    with pytest.raises(FileNotFoundError, match="Missing model files"):
        registry.create_engine(key, tmp_path)


def test_the_fast_network_is_not_required(tmp_path):
    """A rented server has only the general network (cloud_worker/Dockerfile). Its engine must stay available."""
    from printivo_studio.engines.rvm import FIXED
    docker = (Path(__file__).resolve().parents[1] / "cloud_worker" / "Dockerfile").read_text("utf-8")
    assert FIXED not in docker
    assert all(f"models/{f}" in docker for f in registry.ENGINES["rvm_resnet50"].files)
    assert not any(FIXED in spec.files for spec in registry.ENGINES.values())


def test_registry_entries_are_complete():
    forbidden = ("matanyone", "gvm", "rmbg", "s-lab", "non-commercial")
    for key, spec in registry.ENGINES.items():
        assert spec.key == key and spec.files and spec.license
        assert set(spec.name) == set(spec.description) == {"fa", "en"}
        assert not any(word in f"{key} {spec.license} {spec.files}".lower() for word in forbidden)


def test_source_tree_needs_no_torch_and_no_forbidden_engine():
    for file in (ROOT / "src").rglob("*.py"):
        text = file.read_text(encoding="utf-8").lower()
        assert "import torch" not in text and "from torch" not in text, file
        assert "matanyone" not in text or file.name in ("licenses.py",), file
