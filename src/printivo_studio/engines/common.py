"""Helpers shared by the ONNX engines (NumPy and OpenCV only)."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from ..pipeline.temporal import FlowFusion


_POOL = ThreadPoolExecutor(6, thread_name_prefix="edge")


def _in_parts(work, rows: int, parts: int = 6) -> None:
    """The same NumPy calculation on several strips at the same time. The numbers are exactly those of one large step."""
    cut = [rows * k // parts for k in range(parts + 1)]
    for f in [_POOL.submit(work, slice(a, b)) for a, b in zip(cut, cut[1:])]:
        f.result()


class EdgeFusion(FlowFusion):
    """FlowFusion for networks that draw every frame anew. Two extra brakes keep fast hands sharp:
    the blend fades out where the picture moves quickly, and where old and new matte really differ
    (shimmer is a small difference, a moved edge is a large one)."""

    speed = 6.0        # pixels per frame at 1080 lines
    change = 0.2       # alpha difference that is treated as a real change

    def __init__(self, strength: float = 0.6, scale: float = 0.5):
        super().__init__(strength, scale)
        # FAST needs a third of the processor time of MEDIUM and the smoothed matte is as good: same steadiness (dtSSD), distance to
        # the right matte 0.1 to 0.4 % larger, on clips with a known right matte (docs/en/HARDWARE.md). Two, for both directions at once.
        self.dis, self.dis2 = (cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST) for _ in range(2))
        self.sgrid = None
        self.card, self.card_size = None, None

    def _on_the_card(self, alpha: np.ndarray, gray: np.ndarray, back: np.ndarray, fwd: np.ndarray) -> np.ndarray | None:
        """The rest of the calculation on the graphics card (smooth_cl.py), or None: then it is done below on the processor."""
        size = (alpha.shape[1], alpha.shape[0], gray.shape[1], gray.shape[0])
        try:
            if size != self.card_size:
                self.card, self.card_size = None, size
                from .smooth_cl import CLSmooth
                self.card = CLSmooth(*size)
            return self.card and self.card.step(alpha, self.prev_a, gray, self.prev_g, back, fwd, self.scale, self.speed, self.strength, self.change)
        except Exception as exc:
            logging.getLogger("printivo.engine").info("smoothing stays on the processor: %s", str(exc)[:200])
            self.card = None
            return None

    def __call__(self, frame: np.ndarray, alpha: np.ndarray) -> np.ndarray:
        h, w = alpha.shape
        small = (int(w * self.scale), int(h * self.scale))
        gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY), small, interpolation=cv2.INTER_AREA)
        if self.prev_a is None or self.prev_a.shape != alpha.shape:
            self.grid = np.stack(np.meshgrid(np.arange(w), np.arange(h)), -1).astype(np.float32)
            self.prev_a, self.prev_g = alpha, gray
            return alpha
        if self.sgrid is None or self.sgrid.shape[:2] != gray.shape:
            self.sgrid = np.stack(np.meshgrid(np.arange(small[0]), np.arange(small[1])), -1).astype(np.float32)
        forward = _POOL.submit(self.dis2.calc, self.prev_g, gray, None)
        back = self.dis.calc(gray, self.prev_g, None)
        fwd = forward.result()
        out = self._on_the_card(alpha, gray, back, fwd)
        if out is not None:
            self.prev_a, self.prev_g = out, gray
            return out
        there = self.sgrid + back
        returned = cv2.remap(fwd, there, None, cv2.INTER_LINEAR)
        old = cv2.remap(self.prev_g, there, None, cv2.INTER_LINEAR)
        trust = np.empty(gray.shape, np.float32)

        def small_part(r: slice) -> None:
            loop = np.linalg.norm(back[r] + returned[r], axis=-1)
            photo = np.abs(gray[r].astype(np.float32) - old[r].astype(np.float32))
            speed = np.linalg.norm(back[r], axis=-1) / self.scale * 1080 / h
            trust[r] = np.exp(-loop ** 2 - (photo / 14.0) ** 2 - (speed / self.speed) ** 2)
        _in_parts(small_part, gray.shape[0])
        trust = cv2.resize(cv2.GaussianBlur(trust, (0, 0), 1.5), (w, h), interpolation=cv2.INTER_LINEAR)
        flow = cv2.resize(back, (w, h), interpolation=cv2.INTER_LINEAR)

        def move(r: slice) -> None:
            flow[r] = self.grid[r] + flow[r] / self.scale
        _in_parts(move, h)
        warped = cv2.remap(self.prev_a, flow, None, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        differs = np.empty_like(alpha)

        def compare(r: slice) -> None:
            np.clip(warped[r], 0, 1, out=warped[r])
            differs[r] = np.abs(alpha[r] - warped[r])
        _in_parts(compare, h)
        differs = cv2.blur(differs, (3, 3))
        out = np.empty_like(alpha)

        def blend(r: slice) -> None:
            k = self.strength * trust[r] * np.exp(-(differs[r] / self.change) ** 2)
            out[r] = alpha[r] * (1 - k) + warped[r] * k
        _in_parts(blend, h)
        self.prev_a, self.prev_g = out, gray
        return out


def fusion_state(fuse: FlowFusion) -> dict:
    """The memory of the optical-flow fusion with its own names, so it can be stored next to a network's memory."""
    return {"fuse_" + k: v for k, v in fuse.export_state().items()}


def restore_fusion(fuse: FlowFusion, state: dict) -> None:
    fuse.import_state({k[5:]: v for k, v in state.items() if k.startswith("fuse_")})
