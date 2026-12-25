"""The matting network for live work: small, in one piece, and its memory never leaves the graphics card."""
from __future__ import annotations

from pathlib import Path

import numpy as np

# quality -> file, picture size of the network. Measured on a Radeon 680M: about 20 and 16 ms per picture (docs/en/LIVE.md).
NETWORKS = {"exact": ("rvm/rvm_mobilenetv3_live_1280_fp16.onnx", (1280, 720)), "light": ("rvm/rvm_mobilenetv3_live_768_fp16.onnx", (768, 432))}


class LiveMatte:
    def __init__(self, models: str | Path, quality: str = "exact"):
        import onnxruntime as ort
        from ..engines.rvm import make_session
        file, (self.w, self.h) = NETWORKS[quality]
        self.quality, self._ort = quality, ort
        self.session = make_session(Path(models) / file)
        self.device_name = self.session.get_providers()[0]
        self.where = ("dml", 0) if self.device_name.startswith("Dml") else ("cpu", 0)
        self._shapes = [tuple(i.shape) for i in self.session.get_inputs()[1:]]
        self._half = "float16" in self.session.get_inputs()[1].type
        self.reset()

    def reset(self) -> None:
        kind = np.float16 if self._half else np.float32
        self._rec = [self._ort.OrtValue.ortvalue_from_numpy(np.zeros(s, kind), *self.where) for s in self._shapes]

    def step(self, rgb: np.ndarray) -> np.ndarray:
        """rgb: uint8 picture in the size of the network. Returns the matte as float16, 0..1 with tiny overshoots."""
        from ..engines.rvm import _GPU
        with _GPU:
            b = self.session._s.io_binding()
            b.bind_cpu_input("src", rgb[None])
            for k, v in enumerate(self._rec):
                b.bind_ortvalue_input(f"r{k + 1}i", v)
                b.bind_output(f"r{k + 1}o", *self.where)
            b.bind_output("pha", "cpu")
            self.session._s.run_with_iobinding(b)
            out = b.get_outputs()
            names = [o.name for o in self.session.get_outputs()]
            at = {n: i for i, n in enumerate(("r1o", "r2o", "r3o", "r4o", "pha"))}            # in the order of binding
            assert set(at) == set(names)
            self._rec = [out[at[f"r{k + 1}o"]] for k in range(4)]
            return out[at["pha"]].numpy()[0, 0]
