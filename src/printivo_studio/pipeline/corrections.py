"""Hand corrections: brush strokes on one frame, carried to the neighbouring frames with the picture's own motion.

The strokes become one mask per frame (keep / remove), computed once and stored small. While rendering, the mask
is snapped to the real edges of that frame, so a rough stroke still gives a clean contour. Where the motion cannot
be followed the mask fades to nothing: then the engine's own matte is used and nothing ghosts.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import os
from pathlib import Path
from typing import Callable, Iterable, Iterator

import cv2
import numpy as np

WORK_SIDE = 540          # short side of the stored masks and of the motion analysis
STOP_SHARE = 0.10        # less of the painted area than this is still followed: stop here
SNAP_EPS = 4e-4          # picture contrast below about 2 % is not an edge


# ---- strokes -----------------------------------------------------------------------------------------
def rasterize_strokes(strokes: Iterable[dict], width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    """(keep, remove) masks, float32 0..1. The mask is 1 up to 0.7 of the radius, 0.5 on the drawn circle and 0 at
    1.3 radii; inside that soft border the picture decides where the edge is. A later stroke wins over an earlier one."""
    keep, remove = np.zeros((height, width), np.float32), np.zeros((height, width), np.float32)
    for s in strokes:
        pts = np.asarray(s.get("points") or [], np.float64).reshape(-1, 2)
        if not len(pts):
            continue
        if s["mode"] not in ("keep", "remove"):
            raise ValueError(f"unknown stroke mode {s['mode']!r}")
        r = max(1.5, float(s["size"]) * height)
        m = _brush(pts * (width, height), r, width, height)
        mine, other = (keep, remove) if s["mode"] == "keep" else (remove, keep)
        np.maximum(mine, m, out=mine)
        np.minimum(other, 1 - m, out=other)
    return keep, remove


def _brush(pts: np.ndarray, r: float, width: int, height: int) -> np.ndarray:
    out, pad = np.zeros((height, width), np.float32), 1.3 * r + 2
    x0, y0 = np.floor(np.maximum(pts.min(0) - pad, 0)).astype(int)
    x1, y1 = np.ceil(np.minimum(pts.max(0) + pad, (width, height))).astype(int)
    if x1 <= x0 or y1 <= y0:
        return out
    # The line itself may leave the picture, so the canvas is larger than the visible box.
    e = int(np.ceil(pad))
    line = np.full((y1 - y0 + 2 * e, x1 - x0 + 2 * e), 255, np.uint8)
    p = np.round((pts - (x0 - e, y0 - e)) * 16).astype(np.int32).reshape(-1, 1, 2)
    if len(p) == 1:
        p = np.repeat(p, 2, 0)
    cv2.polylines(line, [p], False, 0, 1, cv2.LINE_8, 4)
    d = cv2.distanceTransform(line, cv2.DIST_L2, 5)[e:e + y1 - y0, e:e + x1 - x0]
    out[y0:y1, x0:x1] = _smoothstep((1.3 * r - d) / (0.6 * r))
    return out


def _smoothstep(x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0, 1)
    return (x * x * (3 - 2 * x)).astype(np.float32)


# ---- motion ------------------------------------------------------------------------------------------
def propagate(mask: np.ndarray, key: np.ndarray, frames: Iterable[np.ndarray]) -> Iterator[np.ndarray]:
    """Carry `mask` (-1 remove .. +1 keep, float32) from picture `key` along `frames`, walking away from the key.

    The motion is chained and the mask is warped once from the key frame, so it never gets blurrier. Every step is
    also compared with the key picture itself, which removes the drift that chained motion collects. A pixel is trusted
    while the motion agrees forwards and backwards on every step and it still looks like the key picture.
    Stops early when almost nothing can be followed any more."""
    h, w = mask.shape
    dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    grid = np.stack(np.meshgrid(np.arange(w), np.arange(h)), -1).astype(np.float32)
    warp = lambda x, at: cv2.remap(x, at, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    blur = lambda x, s: cv2.GaussianBlur(x, (0, 0), s)
    differs = lambda x, y: cv2.absdiff(x, y).max(-1).astype(np.float32)
    length2 = lambda f: (f * f).sum(-1)
    gray = lambda x: cv2.cvtColor(x, cv2.COLOR_RGB2GRAY)
    soft_key = soft0 = blur(key, 1.5)
    g0 = gray(key)
    total, safe, part = np.zeros((h, w, 2), np.float32), np.ones((h, w), np.float32), np.abs(mask)
    mass, reach, room = float(part.sum()), max(3.0, h * .012), round(h * .2)
    closer = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * round(1.5 * reach) + 1,) * 2)
    for frame in frames:
        # Only the surroundings of the painted part are analysed.
        ys, xs = np.nonzero(part.max(1) > .05)[0], np.nonzero(part.max(0) > .05)[0]
        if not len(ys):
            return
        box = np.s_[max(0, ys[0] - room):ys[-1] + room, max(0, xs[0] - room):xs[-1] + room]
        g1, soft1, here, corner = gray(frame), blur(frame, 1.5), grid[box], np.float32([box[1].start, box[0].start])
        now0, now1, look1 = np.ascontiguousarray(g0[box]), np.ascontiguousarray(g1[box]), soft1[box]
        back, fwd = dis.calc(now1, now0, None), dis.calc(now0, now1, None)
        there = warp(fwd, here + back - corner)
        slack = .5 + .01 * (length2(back) + length2(there))                  # fast motion is measured less exactly
        step = cv2.exp(-(length2(back + there) / (4 * slack)).astype(np.float32))
        # Along the outline of a moving hand the measured motion is a mix of hand and room. There the motion of the
        # hand's inside is used whenever it explains the picture as well. For the room beside the hand that is harmless:
        # seen from the hand it was outside the mask before and it stays outside.
        sure = (np.maximum(step - .5, 0) * (warp(part, here + back) > .5)).astype(np.float32)
        near = blur(sure, reach)
        inner = blur(back * sure[..., None], reach) / np.maximum(near, 1e-6)[..., None]
        error, error_inner = differs(look1, warp(soft0, here + back)), differs(look1, warp(soft0, here + inner))
        use = (near > 1e-3) & (error_inner <= error + 2)
        back = np.where(use[..., None], inner, back).astype(np.float32)
        step = np.where(use, np.maximum(step, cv2.exp(-(error_inner / 20) ** 2)), step).astype(np.float32)
        at = here + back
        move, trusted = back + warp(total, at), np.minimum(step, warp(safe, at))
        # Drift: the key picture brought here must lie exactly on this picture. Small rests are corrected.
        rest = blur(dis.calc(now1, gray(warp(key, here + move)), None), 2)
        small = (np.maximum(1 - length2(rest) / 9, 0))[..., None]
        rest = (rest * small).astype(np.float32)
        better = rest + warp(move, here + rest - corner)
        gain = differs(look1, warp(soft_key, here + better)) < differs(look1, warp(soft_key, here + move))
        move = np.where((blur(gain.astype(np.float32), 2) > .5)[..., None], better, move).astype(np.float32)

        origin = here + move
        same = cv2.exp(-(differs(look1, warp(soft_key, origin)) / 30) ** 2)
        inside = (origin[..., 0] > -1) & (origin[..., 1] > -1) & (origin[..., 0] < w) & (origin[..., 1] < h)
        carried = cv2.remap(mask, origin, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        # Averaged over the painted part only, so its outline is not weakened by the background beside it.
        size = np.abs(carried)
        trust = blur((trusted * same * inside * size).astype(np.float32), 3) / np.maximum(blur(size, 3), 1e-3)
        kept = size * _smoothstep((trust - .35) / .3)
        # Small gaps inside a part that is followed all around belong to it (moving folds of a sleeve).
        kept = np.where(size > .9, np.maximum(kept, cv2.morphologyEx(kept, cv2.MORPH_CLOSE, closer)), kept)
        out = np.zeros((h, w), np.float32)
        out[box] = kept * np.sign(carried)
        part = np.abs(out)
        if float(part.sum()) < STOP_SHARE * mass:
            return
        yield out
        total, safe = total.copy(), np.zeros((h, w), np.float32)
        total[box], safe[box] = move, trusted
        g0, soft0 = g1, soft1


# ---- edges -------------------------------------------------------------------------------------------
def snap_to_edges(rgb: np.ndarray, mask: np.ndarray, radius: float) -> np.ndarray:
    """Guided filter (He, 2010; fast form of 2015) with the colour picture as guide. rgb is the full-size crop,
    mask 0..1 the small one. Only the soft border of the mask moves, its solid core and the far outside stay."""
    size = (rgb.shape[1], rgb.shape[0])
    m = cv2.resize(mask, size, interpolation=cv2.INTER_LINEAR)
    ys, xs = np.nonzero(cv2.inRange(m, .003, .997))
    if not len(ys):
        return np.clip(m, 0, 1)
    # The colour model of a wide window is smooth, so it is solved on a coarser grid (the 2015 paper's speed-up).
    f = 2 if radius >= 6 and min(mask.shape) >= 32 else 1
    w, h = mask.shape[1] // f, mask.shape[0] // f
    if f > 1:
        mask = cv2.resize(mask, (w, h), interpolation=cv2.INTER_AREA)
    r = (2 * max(2, int(round(radius / f))) + 1,) * 2
    box = lambda x: cv2.blur(x, r)
    img = cv2.resize(rgb, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    mi, mp = box(img), box(mask)
    cov = box(img * mask[..., None]) - mi * mp[..., None]
    pair = lambda i, j: box(img[..., i] * img[..., j]) - mi[..., i] * mi[..., j]
    rr, rg, rb, gg, gb, bb = pair(0, 0) + SNAP_EPS, pair(0, 1), pair(0, 2), pair(1, 1) + SNAP_EPS, pair(1, 2), pair(2, 2) + SNAP_EPS
    i00, i01, i02 = gg * bb - gb * gb, rb * gb - rg * bb, rg * gb - rb * gg
    i11, i12, i22 = rr * bb - rb * rb, rb * rg - rr * gb, rr * gg - rg * rg
    det = rr * i00 + rg * i01 + rb * i02
    c0, c1, c2 = cv2.split(cov)
    scale = 1 / np.maximum(det, 1e-12)
    a = cv2.merge([(x * c0 + y * c1 + z * c2) * scale for x, y, z in ((i00, i01, i02), (i01, i11, i12), (i02, i12, i22))])
    b = mp - cv2.transform(cv2.multiply(a, mi), np.float32([[1, 1, 1]]))
    # Only the soft border is worked out at full size: a few percent of a 4K picture.
    n = len(ys)
    fold = lambda v: np.pad(v.astype(np.float32), (0, -n % 1024)).reshape(-1, 1024)      # remap takes no longer lists
    where = fold((xs + .5) * w / size[0] - .5), fold((ys + .5) * h / size[1] - .5)
    at = lambda x: cv2.remap(x, *where, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).reshape(where[0].size, -1)[:n]
    q = (at(box(a)) * rgb[ys, xs]).sum(1) / 255 + at(box(b))[:, 0]
    v = m[ys, xs]
    border = 1 - np.abs(2 * v - 1) ** 6                                 # 0 in the core and outside
    m[ys, xs] = v * (1 - border) + _smoothstep((q - .5) * 2.2 + .5) * border
    return np.clip(m, 0, 1)


# ---- storage -----------------------------------------------------------------------------------------
class CorrectionSet:
    """All corrections of one project. One file per correction: corrections/correction_<id>.npz"""

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        self.items: dict[int, dict] = {}

    @classmethod
    def load(cls, folder: str | Path) -> "CorrectionSet":
        """The folder may not exist yet."""
        self = cls(folder)
        for f in sorted(self.folder.glob("correction_*.npz")) if self.folder.is_dir() else []:
            if f.name.endswith(".part.npz"):
                continue
            with np.load(f, allow_pickle=False) as z:
                meta = json.loads(str(z["meta"]))
                self.items[meta["id"]] = {**meta, "boxes": z["boxes"], "at": z["at"], "png": z["png"]}
        return self

    def save(self, correction_id: int | None = None) -> None:
        """Write one correction or all of them. A file is replaced in one step, so a crash cannot leave half a file."""
        self.folder.mkdir(parents=True, exist_ok=True)
        for i in ([correction_id] if correction_id is not None else list(self.items)):
            c = self.items[i]
            meta = {k: v for k, v in c.items() if k not in ("boxes", "at", "png")}
            path = self._path(i)
            part = path.with_name(path.stem + ".part.npz")
            np.savez(part, meta=np.array(json.dumps(meta)), boxes=c["boxes"], at=c["at"], png=c["png"])
            os.replace(part, path)

    def _path(self, correction_id: int) -> Path:
        return self.folder / f"correction_{int(correction_id):06d}.npz"

    def ranges(self) -> list[tuple[int, int, str]]:
        """(first, end_exclusive, name); the name changes whenever the stored masks change."""
        return [(c["lo"], c["hi"] + 1, f"{i}_{c['hash']}") for i, c in sorted(self.items.items())]

    def remove(self, correction_id: int) -> None:
        self.items.pop(int(correction_id), None)
        self._path(correction_id).unlink(missing_ok=True)

    def add(self, id: int, frame: int, strokes: list[dict], lo: int, hi: int,
            read_frames: Callable[[int, int], Iterable[np.ndarray]],
            read_alphas: Callable[[int, int], Iterable[np.ndarray]] | None = None) -> None:
        """Compute the masks for frames lo..hi (inclusive) around the painted `frame` and save them."""
        frame, lo, hi = int(frame), int(lo), int(hi)
        if not lo <= frame <= hi:
            raise ValueError("The painted frame must lie inside lo..hi.")
        size = None
        frames = iter(read_frames(lo, hi - lo + 1))                          # one start of the decoder: with an HDR film each start takes seconds
        small = lambda f: cv2.resize(f, size, interpolation=cv2.INTER_AREA) if size != f.shape[1::-1] else np.array(f)
        before = []
        for f in itertools.islice(frames, frame - lo):
            size = size or _work_size(f)
            before.append(small(f))
        key_full = next(frames, None)
        if key_full is None:
            raise ValueError(f"Frame {frame} cannot be read.")
        size = size or _work_size(key_full)
        key = small(key_full)
        keep, remove = rasterize_strokes(strokes, *size)
        # Follow the true shape, not the paint that ran over into the room. Then soft again: room for the edge search.
        radius = _radius(strokes, size[1])
        shape = snap_to_edges(key, keep, radius) - snap_to_edges(key, remove, radius)
        shape = cv2.GaussianBlur(shape, (0, 0), max(1.0, radius / 5))
        carried = shape
        alpha = next(iter(read_alphas(frame, 1)), None) if read_alphas is not None else None
        if alpha is not None:
            # Carry only what the strokes really change (plus a margin). Paint over parts that were right stays at home.
            a = small(np.asarray(alpha)).astype(np.float32) / (255 if alpha.dtype == np.uint8 else 1)
            change = (np.maximum(shape - a, 0) + np.maximum(-shape - (1 - a), 0) > .1).astype(np.uint8)
            grow = 2 * max(2, round(size[1] * .02)) + 1
            near = cv2.dilate(change, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grow, grow)))
            carried = shape * cv2.GaussianBlur(near.astype(np.float32), (0, 0), grow / 6)
        masks = {frame: shape}
        if np.abs(carried).max() > .1:
            for n, m in enumerate(propagate(carried, key, (small(f) for f in frames)), frame + 1):
                masks[n] = m
            for k, m in enumerate(propagate(carried, key, reversed(before)), 1):
                masks[frame - k] = m
        self.items[int(id)] = self._pack(int(id), frame, strokes, masks, size)
        self.save(int(id))

    @staticmethod
    def _pack(id: int, frame: int, strokes, masks: dict[int, np.ndarray], size) -> dict:
        first, last = min(masks), max(masks)
        boxes, at, parts = [], [0], []
        for n in range(first, last + 1):
            v = np.round(masks[n] * 127).astype(np.int16) + 128                 # 128 = untouched, 255 keep, 1 remove
            ys, xs = np.nonzero(v != 128)
            box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1) if len(xs) else (0, 0, 0, 0)
            data = b""
            if len(xs):
                x0, y0, x1, y1 = box
                data = cv2.imencode(".png", v[y0:y1, x0:x1].astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 6])[1].tobytes()
            boxes.append(box), parts.append(data), at.append(at[-1] + len(data))
        png = np.frombuffer(b"".join(parts), np.uint8)
        radius = _radius(strokes, size[1])
        boxes, at = np.array(boxes, np.int32).reshape(-1, 4), np.array(at, np.int64)
        digest = hashlib.sha1(png.tobytes() + boxes.tobytes() + str((first, size, radius)).encode()).hexdigest()[:10]
        return {"id": id, "frame": frame, "lo": first, "hi": last, "size": list(size), "radius": radius, "hash": digest,
                "strokes": strokes, "boxes": boxes, "at": at, "png": png}

    def _mask(self, c: dict, n: int) -> tuple[np.ndarray, np.ndarray] | None:
        """(signed mask -1..1, box) of frame n, in the small size."""
        k = n - c["lo"]
        if not 0 <= k < len(c["boxes"]) or c["at"][k + 1] == c["at"][k]:
            return None
        v = cv2.imdecode(c["png"][c["at"][k]:c["at"][k + 1]], cv2.IMREAD_GRAYSCALE)
        return (v.astype(np.float32) - 128) / 127, c["boxes"][k]

    def apply(self, frame_index: int, frame_rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
        """Corrected matte of one frame, float32 0..1. Frames may come in any order."""
        out = alpha.astype(np.float32, copy=False)
        h, w = out.shape
        for _, c in sorted(self.items.items()):                                 # a later correction wins
            found = self._mask(c, int(frame_index))
            if found is None:
                continue
            small, (x0, y0, x1, y1) = found
            sw, sh = c["size"]
            pad = int(np.ceil(2 * c["radius"])) + 1                              # room for the edge search
            bx0, by0, bx1, by1 = max(0, x0 - pad), max(0, y0 - pad), min(sw, x1 + pad), min(sh, y1 + pad)
            m = np.zeros((by1 - by0, bx1 - bx0), np.float32)
            m[y0 - by0:y1 - by0, x0 - bx0:x1 - bx0] = small
            fx0, fx1, fy0, fy1 = round(bx0 * w / sw), round(bx1 * w / sw), round(by0 * h / sh), round(by1 * h / sh)
            view = frame_rgb[fy0:fy1, fx0:fx1]
            if out is alpha:
                out = out.copy()
            part = out[fy0:fy1, fx0:fx1]
            if small.max() > .02:
                np.maximum(part, snap_to_edges(view, np.maximum(m, 0), c["radius"]), out=part)
            if small.min() < -.02:
                np.minimum(part, 1 - snap_to_edges(view, np.maximum(-m, 0), c["radius"]), out=part)
        return out


def _work_size(frame: np.ndarray) -> tuple[int, int]:
    h, w = frame.shape[:2]
    s = min(1.0, WORK_SIDE / min(h, w))
    return max(16, round(w * s)), max(16, round(h * s))


def _radius(strokes, height: int) -> float:
    """Window of the edge search in small pixels: the soft border of the thinnest stroke."""
    sizes = [float(s["size"]) for s in strokes if s.get("points")]
    return float(np.clip(.6 * (min(sizes) if sizes else .02) * height, 3, 24))
