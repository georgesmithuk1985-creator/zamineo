"""Live single-frame view for the Pro controls: a helper process that keeps the last frame and matte in memory, so
moving a slider only repeats the blend. One JSON request per stdin line, one answer per stdout line."""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import cv2
import numpy as np

from ..engines.registry import ENGINES, create_engine
from ..media.probe import probe
from ..media.video_io import read_frames
from ..pipeline.renderer import Look, Renderer, Studio, measure_presenter
from .chunks import AlphaStore
from .flow import die_together, emit
from .worker import even, setup_logging

H = 1080
W = 1920
STUDIO_KEYS = ("bg_blur", "bg_scale", "bg_x", "bg_y", "bg_persp_x", "bg_persp_y")


class StillServer:
    def __init__(self):
        self.engine = self.engine_key = self.render = None
        self.frame_key = self.studio_key = None
        self.frame = self.alpha = self.studio = self.info = None

    def _load_frame(self, r: dict) -> None:
        key = (r["source"], r["frame"], r["engine"], r["alpha_height"], r.get("alpha_version"))
        if key == self.frame_key:
            return
        if self.info is None or self.info.path != r["source"]:
            self.info = probe(r["source"])
        n, ah = int(r["frame"]), int(r["alpha_height"])
        aw = even(ah * 16 / 9)
        self.alpha, self.info.bottom = None, True
        for folder in r["alpha_dirs"]:                                   # use the finished matte if there is one
            store = AlphaStore(folder)
            if store.covers(n):
                self.alpha, self.info.bottom = next(store.read(n)), bool(store.meta.get("bottom"))
                break
        self.frame = next(read_frames(self.info, W, H, n, 1))
        if self.alpha is None:
            if self.engine_key != r["engine"]:
                self.engine, self.engine_key = create_engine(r["engine"], r["models"]), r["engine"]
            warm = min(n, ENGINES[r["engine"]].warmup)
            self.engine.reset()
            for k, f in enumerate(read_frames(self.info, aw, ah, n - warm, warm + 1)):
                if k < warm:
                    self.engine.warm(f)
                else:
                    a = self.engine.step(f).alpha
            self.alpha = (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)
        self.frame_key = key

    def answer(self, r: dict) -> None:
        self._load_frame(r)
        look = Look.from_dict(r["look"])
        x = self.alpha
        corr = Path(r["corrections"])
        if corr.exists() and any(corr.iterdir()):
            from ..pipeline.corrections import CorrectionSet
            small = self.frame if x.shape[0] == H else cv2.resize(self.frame, (x.shape[1], x.shape[0]), interpolation=cv2.INTER_AREA)
            x = (np.clip(CorrectionSet.load(corr).apply(int(r["frame"]), small, x.astype(np.float32) / 255), 0, 1) * 255 + 0.5).astype(np.uint8)
        sk = (r["studio"], *(getattr(look, k) for k in STUDIO_KEYS))
        if sk != self.studio_key:
            self.studio, self.studio_key = Studio(r["studio"], W, H, look, self.info.nominal_fps, int(r["frame"])), sk
        if self.render is None or (self.render.aw, self.render.ah) != (x.shape[1], x.shape[0]):
            self.render = Renderer(W, H, x.shape[1], min(H, x.shape[0]), look, self.studio, None, r["models"])
        self.render.presenter = measure_presenter(self.frame, x) if not r.get("presenter") else r["presenter"]
        self.render.set_look(look, self.studio)
        if self.render.relighter:
            self.render.relighter.import_state({})
        out = self.render(self.frame, x)
        ok, data = cv2.imencode(".jpg", out[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 92])
        data.tofile(r["out"])
        emit(type="still", id=r["id"], path=r["out"], light_angle=self.studio.light_angle)


def main(log_dir: str) -> int:
    die_together()
    setup_logging(Path(log_dir), "still")
    try:
        import psutil
        psutil.Process().nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)            # one picture that a person is waiting for
    except Exception as exc:
        logging.getLogger("printivo.still").info("priority unchanged: %s", exc)
    server = StillServer()
    for line in sys.stdin:
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("quit"):
            break
        try:
            server.answer(r)
        except Exception as exc:
            logging.getLogger("printivo.still").exception("still failed")
            server.frame_key = None
            emit(type="still_error", id=r.get("id"), detail=str(exc)[:300])
    return 0
