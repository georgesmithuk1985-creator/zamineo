"""Non-generative compositing: clean edge colour, match light, place the presenter in the studio."""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class CompositeSettings:
    background_blur: float = 0.0     # sigma as a fraction of frame height (0.004 = subtle depth of field)
    color_match: float = 0.35        # 0 = keep the camera look, 1 = full match to the studio light
    light_wrap: float = 0.0          # studio light spilling over the presenter's edge
    scale: float = 1.0
    offset_x: float = 0.0            # fraction of frame width
    offset_y: float = 0.0


def _box(x: np.ndarray, r: int) -> np.ndarray:
    return cv2.blur(x, (r, r))


def estimate_foreground(img: np.ndarray, alpha: np.ndarray, work_height: int = 540) -> np.ndarray:
    """Remove the old room's colour from semi-transparent pixels (hair, motion blur).
    Multi-scale blur fusion (Forte, 2021). The smooth colour fields are solved at a reduced size, the
    detail comes from the full-size picture. Fully opaque pixels are returned bit-exact."""
    h, w = alpha.shape
    s = min(1.0, work_height / h)
    size = (max(8, round(w * s)), max(8, round(h * s)))
    im = cv2.resize(img, size, interpolation=cv2.INTER_AREA) if s < 1 else img
    al = cv2.resize(alpha, size, interpolation=cv2.INTER_AREA) if s < 1 else alpha
    a = al[..., None]
    f = b = im
    for frac in (0.083, 0.0056):                      # wide search first, then local detail
        r = max(3, int(size[1] * frac)) | 1
        ba = _box(al, r)[..., None]
        lf = _box(f * a, r) / (ba + 1e-5)
        lb = _box(b * (1 - a), r) / (1 - ba + 1e-5)
        if frac > 0.01:
            f, b = np.clip(lf + a * (im - a * lf - (1 - a) * lb), 0, 1), lb
    if s < 1:
        lf, lb = (cv2.resize(x, (w, h), interpolation=cv2.INTER_LINEAR) for x in (lf, lb))
    out = np.where((alpha > 0.0)[..., None], img, lf).astype(np.float32)
    soft = (alpha > 0) & (alpha < 0.999)
    ae = alpha[soft][:, None]
    fe, be = lf[soft], lb[soft]
    out[soft] = np.clip(fe + ae * (img[soft] - ae * fe - (1 - ae) * be), 0, 1)
    return out


def fit_background(bg: np.ndarray, width: int, height: int) -> np.ndarray:
    """Cover-crop a uint8 RGB background to the frame size, as float32 0..1."""
    h, w = bg.shape[:2]
    s = max(width / w, height / h)
    nw, nh = max(width, round(w * s)), max(height, round(h * s))
    out = cv2.resize(bg, (nw, nh), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    x, y = (nw - width) // 2, (nh - height) // 2
    return out[y:y + height, x:x + width].astype(np.float32) / 255


class Compositor:
    """Colour statistics are frozen from the first frames, so the grade can never flicker."""

    def __init__(self, background: np.ndarray, width: int, height: int, settings: CompositeSettings | None = None):
        self.s = settings or CompositeSettings()
        bg = fit_background(background, width, height)
        if self.s.background_blur > 0:
            bg = cv2.GaussianBlur(bg, (0, 0), self.s.background_blur * height)
        self.bg = bg
        self.wrap = cv2.GaussianBlur(bg, (0, 0), height * 0.03)
        self.gain = None

    def _calibrate(self, fg, alpha):
        w = alpha > 0.95
        if w.sum() < 100:
            return np.ones(3, np.float32)
        src = np.median(fg[w], axis=0) + 1e-3
        ref = self.bg.reshape(-1, 3).mean(0) + 1e-3
        cast = (ref / ref.mean()) ** 0.5                     # tint only; exposure is handled below
        exposure = np.clip((ref.mean() / src.mean()) ** 0.25, 0.85, 1.12)
        return (1 + (np.clip(cast, 0.88, 1.12) * exposure - 1) * self.s.color_match).astype(np.float32)

    def _place(self, fg, alpha):
        s = self.s
        if s.scale == 1 and not s.offset_x and not s.offset_y:
            return fg, alpha
        h, w = alpha.shape
        m = np.float32([[s.scale, 0, w * (0.5 - s.scale / 2 + s.offset_x)],
                        [0, s.scale, h * (1 - s.scale + s.offset_y)]])
        flag = cv2.INTER_AREA if s.scale < 1 else cv2.INTER_CUBIC
        return (cv2.warpAffine(fg, m, (w, h), flags=flag),
                np.clip(cv2.warpAffine(alpha, m, (w, h), flags=flag), 0, 1))

    def __call__(self, frame: np.ndarray, alpha: np.ndarray, foreground: np.ndarray | None = None) -> np.ndarray:
        img = frame.astype(np.float32) / 255
        fg = estimate_foreground(img, alpha) if foreground is None else foreground
        if self.gain is None:
            self.gain = self._calibrate(fg, alpha)
        fg = fg * self.gain
        fg, alpha = self._place(fg, alpha)
        a = alpha[..., None]
        if self.s.light_wrap > 0:
            h = alpha.shape[0]
            edge = np.clip(cv2.GaussianBlur(1 - alpha, (0, 0), h * 0.006), 0, 1)[..., None] * self.s.light_wrap
            fg = 1 - (1 - fg) * (1 - self.wrap * edge)       # screen blend
        out = fg * a + self.bg * (1 - a)
        return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)
