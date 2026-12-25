"""RVM follows the presenter through time, ViTMatte-S redraws only the unsure edge, optical flow keeps that edge calm."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .base import EngineInfo, Matte, MattingEngine
from .common import EdgeFusion, fusion_state, restore_fusion
from .rvm import RVMEngine
from .vitmatte import MODEL, EdgeRefiner


class RVMHairEngine(MattingEngine):
    info = EngineInfo("rvm_hair", "RVM + ViTMatte edge refinement", "GPL-3.0 (RVM), Apache-2.0 (ViTMatte)", True, True,
                      "GPL-3.0: a distributed application that bundles RVM must also be GPL.")

    def __init__(self, rvm: str | Path, vitmatte: str | Path, downsample: float | None = None, temporal: float = 0.7,
                 prefer_gpu: bool = True, threads: int = 6):
        self.base = RVMEngine(rvm, downsample, prefer_gpu, threads)
        self.refine = EdgeRefiner(vitmatte, prefer_gpu=prefer_gpu, threads=threads)
        self.device_name = self.base.device_name
        self.fuse = EdgeFusion(temporal)

    def step(self, frame: np.ndarray) -> Matte:
        return self.second(frame, self.first(frame))

    # Long jobs run the two halves in two threads: the next picture is already followed while the edge is redrawn.
    def first(self, frame: np.ndarray) -> np.ndarray:
        return self.base.step(frame).alpha

    def second(self, frame: np.ndarray, alpha: np.ndarray) -> Matte:
        return Matte(self.fuse(frame, self.refine(frame, alpha)))

    def warm(self, frame: np.ndarray) -> None:
        self.base.step(frame)                                             # the slow edge step has no memory worth waiting for

    def reset(self) -> None:
        self.base.reset()
        restore_fusion(self.fuse, {})

    def export_state(self) -> dict:
        return {**self.export_first(), **self.export_second()}

    def export_first(self) -> dict:                                       # the halves run apart, so each one is asked at its own moment
        return self.base.export_state()

    def export_second(self) -> dict:
        return fusion_state(self.fuse)

    def import_state(self, state: dict) -> None:
        self.base.import_state(state)
        restore_fusion(self.fuse, state)


def create(models: Path, **options) -> RVMHairEngine:
    ratio = options.get("downsample")
    return RVMHairEngine(models / "rvm/rvm_resnet50_fp32.onnx", models / options.get("vitmatte", MODEL),
                         float(ratio) if ratio else None, float(options.get("temporal", 0.7)),
                         prefer_gpu=bool(options.get("prefer_gpu", True)), threads=int(options.get("threads", 6)))
