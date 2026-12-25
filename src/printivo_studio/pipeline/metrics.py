"""Matting measurements. `reference_*` need a true matte; `stability` works on any footage."""
from __future__ import annotations

import cv2
import numpy as np


def reference_metrics(pred: np.ndarray, true: np.ndarray) -> dict:
    """pred/true: uint8 TxHxW. Scales follow common video-matting papers (MAD, MSE x1e3; dtSSD x1e2)."""
    mad, mse, grad, dt, edge = [], [], [], [], []
    prev = None
    for p8, t8 in zip(pred, true):
        p, t = p8.astype(np.float32) / 255, t8.astype(np.float32) / 255
        d = p - t
        mad.append(np.abs(d).mean()), mse.append((d * d).mean())
        gp = np.hypot(cv2.GaussianBlur(cv2.Sobel(p, 5, 1, 0), (0, 0), 1.4), cv2.GaussianBlur(cv2.Sobel(p, 5, 0, 1), (0, 0), 1.4))
        gt = np.hypot(cv2.GaussianBlur(cv2.Sobel(t, 5, 1, 0), (0, 0), 1.4), cv2.GaussianBlur(cv2.Sobel(t, 5, 0, 1), (0, 0), 1.4))
        grad.append(((gp - gt) ** 2).sum() / 1000)
        band = cv2.dilate(((t > .02) & (t < .98)).astype(np.uint8), np.ones((15, 15), np.uint8)) > 0
        edge.append(np.abs(d)[band].mean() if band.any() else 0.0)
        if prev is not None:
            dt.append(np.sqrt((((p - prev[0]) - (t - prev[1])) ** 2).mean()))
        prev = (p, t)
    return dict(MAD=float(np.mean(mad) * 1e3), MSE=float(np.mean(mse) * 1e3), Grad=float(np.mean(grad)),
                EdgeMAD=float(np.mean(edge) * 1e3), dtSSD=float(np.mean(dt) * 1e2) if dt else 0.0)


def _edges(a: np.ndarray) -> np.ndarray:
    solid = (a > .5).astype(np.uint8)
    line = cv2.morphologyEx(solid, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > 0
    soft = (a > .05) & (a < .95)
    return cv2.dilate((line | soft).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0


def stability(alphas: np.ndarray, grays: np.ndarray, scale: float = 0.5) -> dict:
    """No-reference flicker: warp the previous matte with the video's own optical flow and measure what is
    left inside the edge band. Also counts sudden area jumps and interior holes."""
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    flick, area, holes = [], [], []
    pa = pg = grid = None
    for a8, g8 in zip(alphas, grays):
        a = cv2.resize(a8, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        g = cv2.resize(g8, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_AREA)
        if grid is None:
            grid = np.stack(np.meshgrid(np.arange(a.shape[1]), np.arange(a.shape[0])), -1).astype(np.float32)
        solid = (a > .5).astype(np.uint8)
        n, _, st, _ = cv2.connectedComponentsWithStats(1 - solid)
        inner = [s for s in st[1:] if s[0] > 0 and s[1] > 0 and s[0] + s[2] < a.shape[1] and s[1] + s[3] < a.shape[0]]
        holes.append(int(sum(s[4] for s in inner)))
        area.append(float(a.sum()))
        if pa is not None:
            flow = dis.calc(g, pg, None)
            warped = cv2.remap(pa, grid + flow, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            # Union of both frames' edges, so a hard edge that jumps is counted as well as a soft one.
            band = _edges(a) | _edges(warped)
            flick.append(float(np.abs(warped - a)[band].mean()) if band.any() else 0.0)
        pa, pg = a, g
    ar = np.array(area)
    jumps = np.abs(np.diff(ar)) / np.maximum(ar[:-1], 1) if len(ar) > 1 else np.zeros(1)
    return dict(edge_flicker=float(np.mean(flick) * 100) if flick else 0.0,
                edge_flicker_p95=float(np.percentile(flick, 95) * 100) if flick else 0.0,
                max_area_jump_pct=float(jumps.max() * 100), mean_hole_px=float(np.mean(holes) / scale ** 2))
