"""AI relighting without inventing a single pixel: a depth network estimates the shape of the presenter, and the
real picture is only multiplied by a soft light map from the chosen direction. Off by default."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .render_graph import MAP_H, MAP_W

DEPTH_MODEL = "depth_anything_v2_small/model_518x294_fp16.onnx"      # fixed size, twice as fast; Depth Anything V2 Small, Apache-2.0
_MEAN, _STD = np.float32([0.485, 0.456, 0.406]), np.float32([0.229, 0.224, 0.225])


class Relighter:
    def __init__(self, models: str | Path, every: int = 6, smoothing: float = 0.947):
        from ..engines.rvm import make_session
        self.session = make_session(Path(models) / DEPTH_MODEL)
        self.input = self.session.get_inputs()[0]
        self.half = "float16" in self.input.type
        self.every, self.smoothing, self.n = every, smoothing, 0
        self.normals = self.target = None

    def export_state(self) -> dict:
        return {} if self.normals is None else {"normals": self.normals, "target": self.target, "n": np.array(self.n)}

    def import_state(self, state: dict) -> None:
        self.normals, self.n = (np.asarray(state["normals"], np.float32), int(state["n"])) if state else (None, 0)
        self.target = np.asarray(state.get("target", state["normals"]), np.float32) if state else None      # "target" is new in 1.0.2

    def _depth(self, frame: np.ndarray) -> np.ndarray:
        x = cv2.resize(frame, (518, 294), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        x = ((x - _MEAN) / _STD).transpose(2, 0, 1)[None]
        out = self.session.run(None, {self.input.name: x.astype(np.float16 if self.half else np.float32)})[0]
        return cv2.resize(out.reshape(out.shape[-2:]).astype(np.float32), (MAP_W, MAP_H), interpolation=cv2.INTER_AREA)

    def update(self, frame: np.ndarray, alpha_small: np.ndarray) -> None:
        """alpha_small: float matte in map size. The shape is measured every few frames; the light glides there in every frame."""
        if self.normals is None or self.n % self.every == 0:
            d = self._depth(frame)
            person = alpha_small > 0.9
            if person.sum() > 200:
                lo, hi = np.percentile(d[person], (3, 97))
                z = np.clip((d - lo) / max(hi - lo, 1e-3), -0.2, 1.2)
                # Fill outside the presenter with the nearest inside value, so the silhouette gets no false ridge.
                w = person.astype(np.float32)
                fill = cv2.GaussianBlur(z * w, (0, 0), 9) / (cv2.GaussianBlur(w, (0, 0), 9) + 1e-3)
                z = cv2.GaussianBlur(np.where(person, z, fill).astype(np.float32), (0, 0), 2.6)
                gx = cv2.Sobel(z, cv2.CV_32F, 1, 0, ksize=3) / 8 * 34
                gy = cv2.Sobel(z, cv2.CV_32F, 0, 1, ksize=3) / 8 * 34
                n = np.dstack([-gx, -gy, np.ones_like(z)])
                n /= np.linalg.norm(n, axis=-1, keepdims=True)
                self.target = n
                if self.normals is None:
                    self.normals = n
        if self.normals is not None:
            self.normals = self.normals * self.smoothing + self.target * (1 - self.smoothing)
        self.n += 1

    def light(self, alpha_small: np.ndarray, strength: float, angle: float, tint: np.ndarray) -> np.ndarray:
        """Light map [1,3,mh,mw]. The average over the presenter stays 1, so exposure does not drift."""
        if self.normals is None or strength <= 0:
            return np.ones((1, 3, MAP_H, MAP_W), np.float32)
        a = np.deg2rad(angle)
        d = np.float32([np.sin(a) * 0.86, -np.cos(a) * 0.86, 0.5])       # 0 = from above, 90 = from the right
        lam = np.clip(self.normals @ (d / np.linalg.norm(d)), 0, 1)
        person = alpha_small > 0.5
        mean = float(lam[person].mean()) if person.any() else float(lam.mean())
        shade = np.clip(1 + strength * 0.9 * (lam - mean), 0.45, 1.6)
        shade = cv2.GaussianBlur(shade.astype(np.float32), (0, 0), 1.6)[..., None]
        colour = 1 + (tint - 1) * strength * np.clip(shade - 0.85, 0, 1)
        return (shade * colour).astype(np.float32).transpose(2, 0, 1)[None]
