"""Motion-aware temporal refinement for engines that look at each frame on its own."""
from __future__ import annotations

import cv2
import numpy as np


class FlowFusion:
    """Carry the previous matte along the optical flow and blend it into uncertain edge pixels only.
    Where motion cannot be trusted (occlusion, fast hands) the new frame wins, so nothing ghosts."""

    def __init__(self, strength: float = 0.6, scale: float = 0.5):
        self.strength, self.scale = strength, scale
        self.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        self.prev_a = self.prev_g = self.grid = None

    def __call__(self, frame: np.ndarray, alpha: np.ndarray) -> np.ndarray:
        h, w = alpha.shape
        small = (int(w * self.scale), int(h * self.scale))
        g = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY), small, interpolation=cv2.INTER_AREA)
        if self.prev_a is None:
            self.grid = np.stack(np.meshgrid(np.arange(w), np.arange(h)), -1).astype(np.float32)
            self.prev_a, self.prev_g = alpha, g
            return alpha
        back = self.dis.calc(g, self.prev_g, None)
        fwd = self.dis.calc(self.prev_g, g, None)
        sg = np.stack(np.meshgrid(np.arange(small[0]), np.arange(small[1])), -1).astype(np.float32)
        round_trip = np.linalg.norm(back + cv2.remap(fwd, sg + back, None, cv2.INTER_LINEAR), axis=-1)
        photo = np.abs(g.astype(np.float32) - cv2.remap(self.prev_g, sg + back, None, cv2.INTER_LINEAR).astype(np.float32))
        trust = np.exp(-(round_trip / 1.0) ** 2 - (photo / 14.0) ** 2)
        trust = cv2.resize(cv2.GaussianBlur(trust, (0, 0), 1.5), (w, h), interpolation=cv2.INTER_LINEAR)
        flow = cv2.resize(back, (w, h), interpolation=cv2.INTER_LINEAR) / self.scale
        warped = cv2.remap(self.prev_a, self.grid + flow, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        soft = 1 - np.abs(2 * ((alpha + warped) / 2) - 1) ** 4        # 0 in solid areas, 1 on edges
        k = self.strength * trust * soft
        out = (alpha * (1 - k) + warped * k).astype(np.float32)
        self.prev_a, self.prev_g = out, g
        return out

    def export_state(self) -> dict:
        return {} if self.prev_a is None else {"a": self.prev_a, "g": self.prev_g}

    def import_state(self, state: dict) -> None:
        self.prev_a = self.prev_g = None
        if state:
            self.prev_a, self.prev_g = np.asarray(state["a"], np.float32), np.asarray(state["g"], np.uint8)
            h, w = self.prev_a.shape
            self.grid = np.stack(np.meshgrid(np.arange(w), np.arange(h)), -1).astype(np.float32)
