"""Turns (camera frame, matte) into the finished studio picture. One object per canvas size and look."""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, fields
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from ..media.probe import probe
from ..media.video_io import conformed_count, read_frames
from . import render_graph as rg


@dataclass
class Look:
    """Everything that changes the presenter's look is 0 by default (owner's rule)."""
    edge_shift: float = 0.0
    edge_soft: float = 0.1
    hair_detail: float = 0.5
    temporal: float = 0.5
    bg_blur: float = 0.0
    bg_scale: float = 1.0
    bg_x: float = 0.0
    bg_y: float = 0.0
    bg_persp_x: float = 0.0
    bg_persp_y: float = 0.0
    fg_scale: float = 1.0
    fg_x: float = 0.0
    fg_y: float = 0.0
    color_match: float = 0.0
    relight: float = 0.0
    relight_angle: float = 0.0
    exposure: float = 0.0
    temperature: float = 0.0
    shadow: float = 0.0
    light_wrap: float = 0.0


    @classmethod
    def from_dict(cls, data: dict | None) -> "Look":
        names = {f.name for f in fields(cls)}
        out = cls(**{k: float(v) for k, v in (data or {}).items() if k in names})
        for k, (lo, hi) in LIMITS.items():
            setattr(out, k, min(hi, max(lo, getattr(out, k))))
        return out

    def to_dict(self) -> dict:
        return asdict(self)


LIMITS = dict(edge_shift=(-1, 1), edge_soft=(0, 1), hair_detail=(0, 1), temporal=(0, 1), bg_blur=(0, 1), bg_scale=(1, 2),
              bg_x=(-1, 1), bg_y=(-1, 1), bg_persp_x=(-1, 1), bg_persp_y=(-1, 1), fg_scale=(0.5, 1.5), fg_x=(-0.5, 0.5),
              fg_y=(-0.5, 0.5), color_match=(0, 1), relight=(0, 1), relight_angle=(-180, 180), exposure=(-1, 1),
              temperature=(-1, 1), shadow=(0, 1), light_wrap=(0, 1))
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp"}


def read_image(path: str | Path) -> np.ndarray:
    """RGB uint8; works with Persian file names; a transparent picture is placed on black."""
    img = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise ValueError(f"Cannot read picture: {path}")
    if img.dtype == np.uint16:
        img = (img / 257).astype(np.uint8)
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
    if img.shape[2] == 4:
        a = img[..., 3:].astype(np.float32) / 255
        img = (img[..., :3] * a).astype(np.uint8)
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def _studio_matrix(sw: int, sh: int, w: int, h: int, look: Look) -> np.ndarray:
    """Cover-crop, zoom, pan and perspective of the studio in one step (3x3, studio pixel -> canvas pixel)."""
    s = max(w / sw, h / sh) * look.bg_scale
    px, py = abs(look.bg_persp_x) * 0.18, abs(look.bg_persp_y) * 0.18
    s *= (1 + 2 * px) * (1 + 2 * py)                 # enough overscan, so perspective never shows an empty corner
    ex, ey = (sw * s - w) / 2, (sh * s - h) / 2
    place = np.float64([[s, 0, -ex - look.bg_x * ex], [0, s, -ey - look.bg_y * ey], [0, 0, 1]])
    if not (px or py):
        return place
    W, H = sw * s, sh * s
    x0, y0 = place[0, 2], place[1, 2]
    src = np.float32([[x0, y0], [x0 + W, y0], [x0 + W, y0 + H], [x0, y0 + H]])
    dst = src.copy()
    dy, dx = H * px * 0.5, W * py * 0.5
    side = (0, 3) if look.bg_persp_x > 0 else (1, 2)       # this side moves away from the camera
    if px:
        dst[side[0]][1] += dy
        dst[side[1]][1] -= dy
    end = (0, 1) if look.bg_persp_y > 0 else (3, 2)
    if py:
        dst[end[0]][0] += dx
        dst[end[1]][0] -= dx
    return cv2.getPerspectiveTransform(src, dst) @ place


class Studio:
    """The background: a picture (prepared once) or a looping video (streamed)."""

    def __init__(self, path: str | Path, width: int, height: int, look: Look, fps: Fraction = Fraction(30), first: int = 0):
        self.path, self.w, self.h, self.look = Path(path), width, height, look
        self.is_video = self.path.suffix.lower() not in IMAGE_TYPES
        self._iter = None
        if self.is_video:
            self.info, self.fps = probe(self.path), fps
            self.length = max(1, round(self.info.duration * fps))
            self._size = (self.info.width, self.info.height)
            k = max(1.0, min(self.info.width / width, self.info.height / height))
            self._read = (round(self.info.width / k / 2) * 2, round(self.info.height / k / 2) * 2)
            self._next = first % self.length
            self._last = None
            self.still = self._prepare(next(read_frames(self.info, *self._read, max_frames=1, fps=fps)))
        else:
            self.still = self._prepare(read_image(self.path))
        self._measure()

    def _prepare(self, img: np.ndarray) -> np.ndarray:
        sh, sw = img.shape[:2]
        m = _studio_matrix(sw, sh, self.w, self.h, self.look)
        shrink = np.sqrt(abs(np.linalg.det(m[:2, :2])))
        if shrink < 0.7:                                    # clean downscale before the warp, no aliasing
            nw, nh = round(sw * shrink), round(sh * shrink)
            img = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA)
            m = m @ np.diag([sw / nw, sh / nh, 1])
        out = cv2.warpPerspective(img, m, (self.w, self.h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        blur = self.look.bg_blur ** 1.5 * 0.022 * self.h
        if blur > 0.4:
            f = 4 if blur > 12 else 2 if blur > 5 else 1
            small = cv2.resize(out, (self.w // f, self.h // f), interpolation=cv2.INTER_AREA) if f > 1 else out
            small = cv2.GaussianBlur(small, (0, 0), blur / f)
            out = cv2.resize(small, (self.w, self.h), interpolation=cv2.INTER_CUBIC) if f > 1 else small
        return out

    def _measure(self) -> None:
        small = cv2.resize(self.still, (rg.MAP_W, rg.MAP_H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        self.small = small
        self.mean = small.reshape(-1, 3).mean(0) + 1e-3
        lum = small @ np.float32([0.299, 0.587, 0.114])
        w = np.clip(lum - np.percentile(lum, 85), 0, None) + 1e-6
        ys, xs = np.mgrid[0:rg.MAP_H, 0:rg.MAP_W]
        dx = float((w * (xs / rg.MAP_W - 0.5)).sum() / w.sum())
        dy = float((w * (ys / rg.MAP_H - 0.62)).sum() / w.sum())
        self.light_angle = float(np.degrees(np.arctan2(dx, -min(dy, -0.05))))        # measured main light direction
        light = (small * w[..., None]).sum((0, 1)) / w.sum() + 1e-3
        self.light_tint = np.clip((light / light.mean()) ** 0.6, 0.8, 1.25).astype(np.float32)
        self.wrap = cv2.GaussianBlur(small, (0, 0), rg.MAP_H * 0.03)

    def frame(self) -> np.ndarray:
        """Studio picture for the next output frame."""
        if not self.is_video:
            return self.still
        while True:
            if self._iter is None:
                self._iter = read_frames(self.info, *self._read, first=self._next, fps=self.fps, threads=2)
            img = next(self._iter, None)
            if img is not None:
                self._next += 1
                self._last = self._prepare(img)
                return self._last
            if self._next == 0:
                raise IOError("The studio video has no readable frame.")
            self._iter, self._next = None, 0                 # loop

    def close(self) -> None:
        if self._iter is not None:
            self._iter.close()


def measure_presenter(frame: np.ndarray, alpha: np.ndarray) -> list[float] | None:
    """Median presenter colour. Measured once per project and then frozen, so the grade cannot flicker."""
    small = cv2.resize(frame, (alpha.shape[1], alpha.shape[0]), interpolation=cv2.INTER_AREA)
    w = alpha > 242
    return [float(x) for x in np.median(small[w], axis=0) / 255] if w.sum() > 500 else None


def presenter_gain(k: Look, presenter, studio: Studio | None) -> np.ndarray:
    """Three factors for red, green and blue: match to the studio light, brightness and warmth."""
    g = np.ones(3, np.float32)
    if k.color_match > 0 and presenter is not None and len(presenter) and studio is not None:
        src, ref = np.float32(presenter) + 1e-3, studio.mean
        cast = np.clip((ref / ref.mean()) ** 0.5, 0.88, 1.12)
        level = np.clip((ref.mean() / src.mean()) ** 0.25, 0.85, 1.12)
        g = 1 + (cast * level - 1) * k.color_match
    return (g * 2 ** (k.exposure * 0.7) * np.float32([1 + 0.14 * k.temperature, 1, 1 - 0.14 * k.temperature])).astype(np.float32)


def soft_shadow(small: np.ndarray, k: Look) -> np.ndarray:
    """Soft shadow close to the body: falls away from the light, strongest near the bottom of the picture. small: matte in map size."""
    a = np.deg2rad(k.relight_angle)
    m = np.float32([[1, 0, -np.sin(a) * 5], [0, 1, 3]])
    wide = cv2.warpAffine(small, m, (rg.MAP_W, rg.MAP_H), borderMode=cv2.BORDER_REPLICATE)
    near = cv2.GaussianBlur(wide, (0, 0), 2.5) * 0.55 + cv2.GaussianBlur(wide, (0, 0), 8) * 0.45
    fall = np.linspace(0.55, 1, rg.MAP_H, dtype=np.float32)[:, None]
    return (near * fall * k.shadow * 0.65).astype(np.float32)


class Renderer:
    def __init__(self, width: int, height: int, alpha_width: int, alpha_height: int, look: Look, studio: Studio | None,
                 presenter: list[float] | None = None, models: str | Path | None = None, alpha_output: bool = False,
                 prefer_gpu: bool = True):
        from ..engines.rvm import make_session
        self.w, self.h, self.aw, self.ah = width, height, alpha_width, alpha_height
        self.studio, self.presenter, self.alpha_output = studio, presenter, alpha_output
        self.session = None
        if prefer_gpu:
            try:
                from .render_cl import CLRender
                self.session = CLRender(width, height, alpha_width, alpha_height, alpha_output)       # same picture, 6 times faster
            except Exception as exc:
                logging.getLogger("printivo.render").info("OpenCL is not used: %s", str(exc)[:200])
        if self.session is None:
            self.session = make_session(rg.build(width, height, alpha_width, alpha_height, alpha_output), prefer_gpu)
        self.device_name = self.session.get_providers()[0]
        self.models, self.relighter = models, None
        self.set_look(look)

    def set_look(self, look: Look, studio: Studio | None = None) -> None:
        self.look, self.studio = look, studio or self.studio
        shift = look.edge_shift * 0.6
        self.p = np.float32([max(0.0, -shift), 1 - max(0.0, shift), look.edge_soft, look.hair_detail])
        self.gain = self._gain()
        if look.relight > 0 and self.relighter is None and self.models is not None:
            from .relight import Relighter
            self.relighter = Relighter(self.models)

    def _gain(self) -> np.ndarray:
        return presenter_gain(self.look, self.presenter, self.studio).reshape(1, 3, 1, 1)

    def _place(self, frame: np.ndarray, alpha: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        k = self.look
        if k.fg_scale == 1 and not k.fg_x and not k.fg_y:
            return frame, alpha
        def move(img, border):                               # scaled around the bottom centre: the seat stays put
            h, w = img.shape[:2]
            m = np.float32([[k.fg_scale, 0, w * (0.5 - k.fg_scale / 2 + k.fg_x)],
                            [0, k.fg_scale, h * (1 - k.fg_scale + k.fg_y)]])
            return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_CUBIC if k.fg_scale > 1 else cv2.INTER_LINEAR, borderMode=border)
        return move(frame, cv2.BORDER_REPLICATE), move(alpha, cv2.BORDER_CONSTANT)

    def __call__(self, frame: np.ndarray, alpha: np.ndarray) -> np.ndarray:
        """frame: RGB u8 canvas size, alpha: u8 processing size."""
        return self.draw(self.prepare(frame, alpha))

    def draw(self, feed: dict) -> np.ndarray:
        return self.session.run(None, feed)[0]

    def prepare(self, frame: np.ndarray, alpha: np.ndarray) -> dict:
        """Everything that depends on earlier frames (light, studio video). Long jobs run it in a thread before `draw`."""
        k = self.look
        if alpha.shape != (self.ah, self.aw):
            alpha = cv2.resize(alpha, (self.aw, self.ah), interpolation=cv2.INTER_AREA)
        frame, alpha = self._place(frame, alpha)
        small = cv2.resize(alpha, (rg.MAP_W, rg.MAP_H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        light = np.ones((1, 3, rg.MAP_H, rg.MAP_W), np.float32)
        if k.relight > 0 and self.relighter is not None:
            self.relighter.update(frame, small)
            tint = self.studio.light_tint if self.studio is not None else np.ones(3, np.float32)
            light = self.relighter.light(small, k.relight, k.relight_angle, tint)
        feed = dict(frame=frame, alpha=alpha, light=light, gain=self.gain, p=self.p)
        if not self.alpha_output:
            edge = np.clip(cv2.GaussianBlur(1 - small, (0, 0), 1.1), 0, 1)[..., None] * k.light_wrap
            feed.update(bg=self.studio.frame(), shadow=self._shadow(small),
                        wrap=(self.studio.wrap * edge).astype(np.float32).transpose(2, 0, 1)[None])
        return feed

    def _shadow(self, small: np.ndarray) -> np.ndarray:
        return (soft_shadow(small, self.look) if self.look.shadow > 0 else np.zeros((rg.MAP_H, rg.MAP_W), np.float32))[None, None]

    def export_state(self) -> dict:
        return self.relighter.export_state() if self.relighter else {}

    def import_state(self, state: dict) -> None:
        if self.relighter:
            self.relighter.import_state(state)
