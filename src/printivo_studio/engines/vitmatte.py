"""ViTMatte-S (Apache-2.0) redraws the unsure edge of another engine's matte at the full resolution of the frame.

A map with three zones is made from the first matte: surely presenter, surely room, unsure. The unsure band is narrow on
clean edges (clothes) and wide where the edge is soft (hair, moving fingers). Only the band is changed, in overlapping
tiles. ViTMatte alone sometimes removes a watch or a strand that lies in the band, so `body_floor` limits how far it may
go below a first matte that is trusted."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .rvm import make_session

MODEL = "vitmatte_s/vitmatte_s_672_fp16.onnx"


def _disc(r: int) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def unsure_band(alpha: np.ndarray, narrow: float = 3, middle: float = 10, wide: float = 30,
                soft_from: float = 3.5, hair_from: float = 25) -> np.ndarray:
    """uint8 mask of the pixels to be redrawn. Sizes are pixels at 1080 lines and scale with the frame.
    Clean edges get `narrow`, soft edges (motion blur, smooth hair) `middle`, loose or curly hair `wide`."""
    k = alpha.shape[0] / 1080
    small = 0.5 if k >= 1 else 1.0
    a = cv2.resize(alpha, None, fx=small, fy=small, interpolation=cv2.INTER_AREA) if small < 1 else alpha
    k *= small
    soft = ((a > 0.04) & (a < 0.96)).astype(np.uint8)
    edge = cv2.morphologyEx((a > 0.5).astype(np.uint8), cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8))
    win = (max(3, round(40 * k)) | 1,) * 2
    # soft pixels per edge pixel nearby = how soft the edge is there (the gradient line itself is 2 px wide)
    width = cv2.blur(soft.astype(np.float32), win) / (cv2.blur(edge.astype(np.float32), win) / 2 + 2e-3) / k
    band = cv2.dilate(soft | edge, _disc(max(1, round(narrow * k))))
    for limit, radius in ((soft_from, middle), (hair_from, wide)):
        band |= cv2.dilate((soft & (width > limit)).astype(np.uint8), _disc(max(2, round(radius * k))))
    if small < 1:
        band = cv2.resize(band, (alpha.shape[1], alpha.shape[0]), interpolation=cv2.INTER_NEAREST)
    return band


def body_floor(alpha: np.ndarray, low: float = 0.3, high: float = 0.6, reach: float = 3) -> np.ndarray:
    """Lower limit for the redrawn matte: what the first matte calls solid stays solid, except `reach` pixels (at 1080
    lines) from its border, where the exact position of the edge is what the refinement has to correct."""
    solid = alpha * np.clip((alpha - low) / (high - low), 0, 1)
    return cv2.erode(solid, _disc(max(1, round(reach * alpha.shape[0] / 1080))))


def plan_tiles(band: np.ndarray, tile: int, margin: int) -> list[tuple[int, int]]:
    """Top-left corners of tiles whose inner parts (without margin) cover every band pixel."""
    h, w = band.shape
    left = band.copy()
    bottom, right = max(0, h - tile), max(0, w - tile)
    out = []
    while True:
        rows = np.flatnonzero(left.any(1))
        if len(rows) == 0:
            return out
        y = int(np.clip(rows[0] - margin, 0, bottom))
        y0, y1 = (0 if y == 0 else y + margin), (h if y == bottom else y + tile - margin)
        x = int(np.clip(np.flatnonzero(left[rows[0]:y1].any(0))[0] - margin, 0, right))
        x0, x1 = (0 if x == 0 else x + margin), (w if x == right else x + tile - margin)
        left[y0:y1, x0:x1] = 0
        out.append((y, x))


class EdgeRefiner:
    def __init__(self, model: str | Path, margin: int = 48, prefer_gpu: bool = True, threads: int = 6,
                 keep_body: bool = True, **band):
        self.session = make_session(model, prefer_gpu, threads)
        self.tile, self.margin, self.band = self.session.get_inputs()[0].shape[-1], margin, band
        t = np.arange(self.tile)
        ramp = np.clip((np.minimum(t, t[::-1]) + 1) / margin, 1e-3, 1).astype(np.float32)
        self.window = np.outer(ramp, ramp)              # neighbouring tiles fade into each other
        self.keep_body, self.tiles_used = keep_body, 0

    def __call__(self, frame: np.ndarray, alpha: np.ndarray) -> np.ndarray:
        h, w = alpha.shape
        t = self.tile
        band = unsure_band(alpha, **self.band)
        self.tiles_used = 0
        if not band.any():
            return alpha
        zones = np.where(band > 0, 0.5, alpha > 0.5).astype(np.float32)
        ph, pw = max(0, t - h), max(0, t - w)
        if ph or pw:                                    # frame smaller than one tile
            frame, zones, band = (cv2.copyMakeBorder(v, 0, ph, 0, pw, cv2.BORDER_REPLICATE) for v in (frame, zones, band))
        total, weight = np.zeros(zones.shape, np.float32), np.zeros(zones.shape, np.float32)
        for y, x in plan_tiles(band, t, self.margin):
            rgb = frame[y:y + t, x:x + t].astype(np.float32) / 127.5 - 1
            data = np.concatenate([rgb, zones[y:y + t, x:x + t, None]], -1).transpose(2, 0, 1)[None]
            total[y:y + t, x:x + t] += self.session.run(None, {"image": data})[0][0, 0] * self.window
            weight[y:y + t, x:x + t] += self.window
            self.tiles_used += 1
        fine = (total / np.maximum(weight, 1e-6))[:h, :w]
        band = band[:h, :w]
        if self.keep_body:
            fine = np.maximum(fine, body_floor(alpha))
        mix = cv2.blur(cv2.erode(band, np.ones((3, 3), np.uint8)).astype(np.float32), (5, 5)) * band
        return np.clip(alpha * (1 - mix) + fine * mix, 0, 1).astype(np.float32)
