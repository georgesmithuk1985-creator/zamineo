"""Streaming quality control of a matte. Every number is a measurement, there is no overall score.

One frame goes in at a time, the memory used never grows with the length of the video and the
state can be saved, because processing continues after a crash. The rules and the evidence for
every threshold are in docs/en/QUALITY_CONTROL.md.
"""
from __future__ import annotations

import json
from collections import deque
from statistics import median
from typing import Iterable, Mapping

import cv2
import numpy as np

KINDS = ("empty", "lost_part", "hole", "extra_blob", "area_jump", "flicker", "halo")

THRESHOLDS = {
    "empty_area_pct": 1.0,       # presenter covers less than this share of the picture
    "lost_pct": 0.22,            # share of the presenter that vanished although the picture says it is there
    "hole_pct": 0.05,
    "blob_pct": 0.06,
    "gain_pct": 0.3,             # share that appeared although the picture did not change
    "area_step_pct": 15.0,       # size change that is left after motion, also where motion is uncertain
    "flicker_reversal": 11.0,     # percent of alpha that goes and comes back, worst picture tile
    "flicker_step": 24.0,
    "halo": 45.0,                # percent of old background inside the outer edge, worst tiles
    "cut_error": 30.0,           # grey levels left after motion compensation: another shot starts
}
# An issue is "high" / "medium" when its worst value is this many times the limit. It only sorts the list.
SEVERITY = {"empty": (0, 0), "lost_part": (2, 1), "hole": (5, 2), "extra_blob": (10, 3), "area_jump": (3, 1.5),
            "flicker": (3, 1.8), "halo": (1.6, 1.25)}
MERGE_SECONDS = 0.3
CARRY_SECONDS = 2.0
_K3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
_K5 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
_K9 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
_MAPS = ("rgb", "gray", "alpha", "delta", "lost", "gained", "holes", "changed", "room", "seen")
ROOM_SAME, ROOM_OTHER = 8, 30                                            # grey levels: shows the empty room / something else
TILE = 40                                                                # pixels of the working picture (about 120 at 1080p)
MIN_TILE_WEIGHT = 25                                                     # trusted edge pixels a picture tile must hold


def _unit(alpha: np.ndarray) -> np.ndarray:
    return alpha.astype(np.float32) / 255 if alpha.dtype == np.uint8 else alpha.astype(np.float32, copy=False)


def _outside(solid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Split everything that is not presenter into the open background and enclosed holes."""
    n, labels, stats, _ = cv2.connectedComponentsWithStats(1 - solid, connectivity=4)
    h, w = solid.shape
    x, y, bw, bh = (stats[:, i] for i in range(4))
    is_open = ((x == 0) | (y == 0) | (x + bw == w) | (y + bh == h)).astype(np.uint8)
    is_open[0] = 0
    is_hole = 1 - is_open
    is_hole[0] = 0
    if not is_hole.any():
        return 1 - solid, np.zeros_like(solid)
    return is_open[labels], is_hole[labels]


def _largest_channel(x: np.ndarray) -> np.ndarray:
    r, g, b = cv2.split(x)
    return cv2.max(cv2.max(r, g), b)


def _length2(v: np.ndarray) -> np.ndarray:
    return cv2.transform(cv2.multiply(v, v), np.float32([[1, 1]]))


def _tiles(x: np.ndarray) -> np.ndarray:
    """Sum in every TILE x TILE square."""
    h, w = x.shape
    x = cv2.copyMakeBorder(x, 0, -h % TILE, 0, -w % TILE, cv2.BORDER_CONSTANT)
    return cv2.resize(x, (x.shape[1] // TILE, x.shape[0] // TILE), interpolation=cv2.INTER_AREA) * TILE * TILE


class QualityMonitor:
    """update() for every frame in order, then finish()."""

    def __init__(self, fps: float = 30.0, work_side: int = 360, thresholds: Mapping[str, float] | None = None):
        self.fps, self.side = float(fps), int(work_side)
        self.thresholds = {**THRESHOLDS, **(thresholds or {})}
        self._dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
        self._maps: dict[str, np.ndarray] = {}
        self._grid = None
        self._last = -1
        self._areas: deque[float] = deque(maxlen=15)
        self._issues = _IssueBuilder(self.fps, self.thresholds)

    @property
    def lost(self) -> np.ndarray:
        """Marks (> 0) where a part of the presenter is missing in the newest frame, in the working size."""
        return self._maps["lost"].copy()

    def twin(self) -> "QualityMonitor":
        """A second monitor that has seen the same pictures so far: to compare two mattes for what comes now."""
        other = QualityMonitor(self.fps, self.side, self.thresholds)
        other._maps, other._last, other._grid = {k: v.copy() for k, v in self._maps.items()}, self._last, self._grid
        other._areas.extend(self._areas)
        return other

    # ---- one frame -------------------------------------------------------------------------
    def update(self, frame_index: int, frame_rgb: np.ndarray, alpha: np.ndarray) -> dict:
        h0, w0 = alpha.shape[:2]
        s = min(1.0, self.side / min(h0, w0))
        size = (max(16, round(w0 * s)), max(16, round(h0 * s)))
        rgb = cv2.resize(frame_rgb, size, interpolation=cv2.INTER_AREA)
        a = cv2.resize(_unit(alpha), size, interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        area = float(cv2.mean(a)[0])
        reference = median(self._areas) if self._areas else area
        presenter_px = max(reference, .001) * a.size
        usable = (self._last >= 0 and frame_index == self._last + 1 and bool(self._maps)
                  and self._maps["gray"].shape == gray.shape)
        maps = {"rgb": rgb, "gray": gray, "alpha": a}
        maps.update({k: np.zeros(a.shape, np.float32) for k in ("delta", "lost", "gained")})
        maps.update({k: np.zeros(a.shape, np.uint8) for k in ("holes", "changed")})
        row: dict = {"frame": int(frame_index), "area_pct": area * 100,
                     "area_change_pct": 0.0 if reference <= 0 else (area / reference - 1) * 100,
                     "hole_total_pct": 0.0, "flicker": None, "paired": usable, "cut": False, "blob_pct": 0.0,
                     "halo": 0.0, "halo_tile": 0.0}

        clear = cv2.erode(cv2.inRange(a, 0, .02), _K9)
        is_room, is_other, lesson = self._look_at_room(maps, clear, usable)
        box = self._surroundings(a, self._maps["alpha"] if usable else a)
        if box is not None:
            here = a[box]
            open_bg, holes = _outside((here > .5).astype(np.uint8))
            maps["holes"][box] = holes
            row["hole_total_pct"] = float(cv2.countNonZero(holes)) / presenter_px * 100
            if usable:
                self._compare(row, maps, box, open_bg, presenter_px, is_room[box], is_other[box])
            self._detached(row, here, maps["gained"][box], box, a.shape, presenter_px)
            self._halo(row, rgb[box], here, box, a.shape)
        elif usable:                                                     # nobody in two frames: remember what is missing
            maps["lost"] = self._maps["lost"]
        if row["cut"]:
            self._areas.clear()
            row["area_change_pct"] = 0.0
            maps["seen"][:] = 0
        self._learn_room(maps, *lesson)
        if area * 100 >= self.thresholds["empty_area_pct"]:
            self._areas.append(area)
        self._maps, self._last = maps, int(frame_index)
        row = {k: round(v, 4) if isinstance(v, float) else v for k, v in row.items()}
        self._issues.add(row)
        return row

    def _look_at_room(self, maps, clear, usable):
        """Where does this picture show the empty room, and where something else? The room is learned from pixels the
        matte leaves out, so this works in fast motion too, where no optical flow can be trusted. Half size is enough,
        because whole regions are judged. Returns two masks in working size and what is needed to learn from this frame."""
        before = self._maps if usable else {}
        clear = clear[::2, ::2].copy()
        rgb = cv2.resize(maps["rgb"], clear.shape[::-1], interpolation=cv2.INTER_AREA)
        maps["room"] = before.get("room", rgb.astype(np.float32))
        maps["seen"] = before.get("seen", np.zeros(clear.shape, np.uint8))
        away = _largest_channel(cv2.absdiff(rgb, cv2.convertScaleAbs(maps["room"])))
        known = cv2.inRange(maps["seen"], 3, 255)
        check = cv2.bitwise_and(known, clear)
        if before:                                                       # what vanished just now is the question, not the ruler
            check[(before["alpha"][::2, ::2] > .02) | (before["lost"][::2, ::2] > 0)] = 0
        n = cv2.countNonZero(check)
        shows_room, shows_other = np.zeros((2, *clear.shape), np.uint8)
        # More than 5 % does not fit: the camera moved or the light changed. Then the learned room says nothing.
        if n >= 125 and cv2.countNonZero(cv2.bitwise_and(check, cv2.inRange(away, ROOM_OTHER - 5, 255))) <= .05 * n:
            shows_room = cv2.bitwise_and(known, cv2.inRange(away, 0, ROOM_SAME))
            shows_other = cv2.bitwise_and(known, cv2.inRange(away, ROOM_OTHER + 1, 255))
        size = maps["alpha"].shape[::-1]
        return (*(cv2.resize(x, size, interpolation=cv2.INTER_NEAREST) > 0 for x in (shows_room, shows_other)), (rgb, clear))

    @staticmethod
    def _learn_room(maps, rgb, clear) -> None:
        clear[maps["lost"][::2, ::2] > 0] = 0                            # a missing hand is not room
        cv2.copyTo(rgb.astype(np.float32), cv2.bitwise_and(clear, cv2.inRange(maps["seen"], 0, 0)), maps["room"])
        cv2.accumulateWeighted(rgb, maps["room"], .05, clear)
        maps["seen"] = cv2.add(maps["seen"], clear // 255)

    @staticmethod
    def _surroundings(a: np.ndarray, before: np.ndarray):
        """Everything is measured around the presenter only. Snapped to the tile grid; None when both mattes are empty."""
        used = cv2.max(a, before)
        rows = np.nonzero(cv2.reduce(used, 1, cv2.REDUCE_MAX).ravel() > .02)[0]
        cols = np.nonzero(cv2.reduce(used, 0, cv2.REDUCE_MAX).ravel() > .02)[0]
        if not len(rows):
            return None
        room, (h, w) = TILE // 2, a.shape
        y0, x0 = (max(0, int(v[0]) - room) // TILE * TILE for v in (rows, cols))
        y1, x1 = (min(n, -(-(int(v[-1]) + 1 + room) // TILE) * TILE) for v, n in ((rows, h), (cols, w)))
        return np.s_[y0:y1, x0:x1]

    def _compare(self, row, maps, box, open_bg, presenter_px, is_room, is_other) -> None:
        """Bring the previous matte to this frame with the picture's own motion and explain every difference."""
        prev, a, shape = self._maps, maps["alpha"][box], maps["alpha"].shape
        if self._grid is None or self._grid.shape[:2] != shape:
            self._grid = np.stack(np.meshgrid(np.arange(shape[1]), np.arange(shape[0])), -1).astype(np.float32)
        now, old = np.ascontiguousarray(maps["gray"][box]), np.ascontiguousarray(prev["gray"][box])
        back, fwd = self._dis.calc(now, old, None), self._dis.calc(old, now, None)
        where = cv2.add(self._grid[box], back)

        def warp(x, how=cv2.INTER_LINEAR, border=cv2.BORDER_REPLICATE):
            return cv2.remap(x, where, None, how, borderMode=border)

        away = _largest_channel(cv2.absdiff(np.ascontiguousarray(maps["rgb"][box]), warp(prev["rgb"])))
        photo = cv2.GaussianBlur(away.astype(np.float32), (0, 0), 1.0)
        row["picture_error"] = float(cv2.mean(photo)[0])
        if row["picture_error"] > self.thresholds["cut_error"]:
            row["cut"] = True
            return
        there = cv2.remap(fwd, where - np.float32([box[1].start, box[0].start]), None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        trust = cv2.exp(-_length2(cv2.add(back, there)) - cv2.multiply(photo, photo, scale=1 / 14.0 ** 2))
        # Pixels that came from outside the picture have no history.
        trust *= cv2.inRange(where, (0, 0), (shape[1] - 1, shape[0] - 1)) > 0
        before = warp(prev["alpha"])
        d = cv2.subtract(a, before)
        maps["delta"][box] = d

        # Regions that changed while the picture did not. `lost` and `gained` hold the age in frames, so a
        # missing hand stays marked until it comes back, and its return is not reported a second time.
        lost_before = warp(prev["lost"], cv2.INTER_NEAREST, cv2.BORDER_CONSTANT)
        gained_before = warp(prev["gained"], cv2.INTER_NEAREST, cv2.BORDER_CONSTANT)
        was_lost, was_gained = lost_before > 0, gained_before > 0
        # Motion explains `before`; what is left is the change nobody moved. Known defects that end are not counted.
        row["area_step_pct"] = (float(cv2.sumElems(d)[0]) - float(d[was_lost | was_gained].sum())) / presenter_px * 100
        gone = ((before - a > .4) & (before > .6)) | self._still(was_lost, a < .6)
        came = ((d > .4) & (a > .6)) | self._still(was_gained, a > .5)
        changed = maps["changed"][box]                                   # no edge flicker is measured in there
        row.update(lost_pct=0.0, hole_pct=0.0, gain_pct=0.0, hole_closed_pct=0.0)
        near_open = cv2.dilate(open_bg, _K3) > 0
        for part, mask, px in self._regions(gone):
            changed[part][mask] = 1
            share = lambda x: x[part][mask].mean()
            if share(was_gained) > .3 or share(is_room) > .6:
                continue                                                 # an extra piece left, or the room is really visible
            if share(trust > .5) < .5 and share(is_other) < max(.45, share(is_room)):
                continue                                                 # too much motion to be sure
            is_part = near_open[part][mask].mean() > .1
            self._largest(row, "lost" if is_part else "hole", px / presenter_px * 100, part, box, shape)
            maps["lost"][box][part][mask] = lost_before[part][mask].max() + 1
        old_holes = warp(prev["holes"], cv2.INTER_NEAREST, cv2.BORDER_CONSTANT) > 0
        for part, mask, px in self._regions(came):
            changed[part][mask] = 1
            share = lambda x: x[part][mask].mean()
            age, closed = gained_before[part][mask], share(old_holes) > .4
            if share(was_lost) > .3 or (share(is_other) > .6 and not closed):
                continue                                                 # a part came back or moved in
            sure, room = share(trust > .5), share(is_room)
            if sure < .5 and room < .8 and not (sure > .3 and room > .6) and not age.any():
                continue
            self._largest(row, "hole_closed" if closed else "gain", px / presenter_px * 100, part, box, shape)
            if not closed:
                maps["gained"][box][part][mask] = age.max() + 1
        for name in ("lost", "gained"):
            maps[name][maps[name] > CARRY_SECONDS * self.fps] = 0

        # Edge flicker: only edges that move slowly, because the eye cannot see flicker inside motion blur.
        def edges(x):
            line = cv2.morphologyEx((x > .5).astype(np.uint8), cv2.MORPH_GRADIENT, _K3) * 255
            return cv2.dilate(cv2.bitwise_or(line, cv2.inRange(x, .05, .95)), _K3)

        band = cv2.bitwise_or(edges(a), edges(before))
        recent = cv2.bitwise_or(changed, prev["changed"][box])
        if cv2.countNonZero(recent):
            band[cv2.dilate(recent, np.ones((9, 9), np.uint8)) > 0] = 0
        weight = cv2.divide(trust, 1 + _length2(back) / 4)
        weight[band == 0] = 0
        size, old_d = np.abs(d), warp(prev["delta"])
        back_and_forth = cv2.min(size, np.abs(old_d))
        back_and_forth[cv2.multiply(d, old_d) >= 0] = 0
        total = float(cv2.sumElems(weight)[0])
        row["flicker"] = float(cv2.sumElems(cv2.multiply(size, weight))[0]) / total * 100 if total > 20 else None
        sums = _tiles(weight)
        for name, value in (("flicker_tile", size), ("reversal_tile", back_and_forth)):
            t = np.where(sums > MIN_TILE_WEIGHT, _tiles(cv2.multiply(value, weight)) / np.maximum(sums, 1e-6), 0)
            k = np.unravel_index(int(t.argmax()), t.shape)
            row[name] = float(t[k]) * 100
            if name == "reversal_tile":
                row["flicker_at"] = [round((o.start + (i + .5) * TILE) / n, 3) for o, i, n in zip(box[::-1], k[::-1], shape[::-1])]

    @staticmethod
    def _still(marked: np.ndarray, holds: np.ndarray) -> np.ndarray:
        """Marked regions that are still wrong. When most of a region is right again, its crumbs do not count."""
        left = marked & holds
        if left.any():
            n, labels = cv2.connectedComponents(marked.astype(np.uint8))
            share = np.bincount(labels.ravel(), left.ravel(), n) / np.bincount(labels.ravel(), minlength=n)
            left &= (share > .5)[labels]
        return left

    @staticmethod
    def _regions(mask: np.ndarray):
        """Compact regions only: strips along the outline are edge flicker, not a missing part."""
        m = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, _K3)
        if not cv2.countNonZero(m):
            return
        n, labels, stats, _ = cv2.connectedComponentsWithStats(m)
        for k in range(1, n):
            x, y, bw, bh, px = stats[k]
            if px < 9:
                continue
            part = np.s_[y:y + bh, x:x + bw]
            region = labels[part] == k
            framed = cv2.copyMakeBorder(region.astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT)
            deep = float(cv2.distanceTransform(framed, cv2.DIST_L2, 3).max())
            if deep < 4 and px > 30 * deep * deep:                       # a long thin strip: the edge moved, no part is missing
                continue
            yield part, region, int(px)

    @staticmethod
    def _largest(row, name, pct, part, box, shape) -> None:
        """Keep the largest region of each kind: its size in percent of the presenter and its place 0..1."""
        if pct > row[name + "_pct"]:
            row[name + "_pct"] = float(pct)
            (y, x), (oy, ox), (h, w) = part, (b.start for b in box), shape
            row[name.split("_")[0] + "_box"] = [round(float(v), 3) for v in ((ox + x.start) / w, (oy + y.start) / h, (ox + x.stop) / w, (oy + y.stop) / h)]

    def _detached(self, row, a, gained, box, shape, presenter_px) -> None:
        """Islands that are not joined to the presenter. A hand that enters from outside the picture is normal,
        so an island on the picture border counts only when it appeared without any motion."""
        n, labels, stats, _ = cv2.connectedComponentsWithStats((a > .3).astype(np.uint8))
        if n <= 2:
            return
        main = 1 + int(stats[1:, 4].argmax())
        for k in range(1, n):
            x, y, bw, bh, px = (int(v) for v in stats[k])
            if k == main or px < 6:
                continue
            part = np.s_[y:y + bh, x:x + bw]
            top, left = y + box[0].start, x + box[1].start
            on_border = left == 0 or top == 0 or left + bw == shape[1] or top + bh == shape[0]
            if on_border and (gained[part][labels[part] == k] > 0).mean() < .3:
                continue
            self._largest(row, "blob", px / presenter_px * 100, part, box, shape)

    def _halo(self, row, rgb, a, box, shape) -> None:
        """How much old background is inside the outer edge of the matte. The picture itself tells how much
        presenter a pixel holds: its place on the line from the local background to the local presenter colour."""
        h, w = a.shape
        solid, empty = (a > .95).astype(np.uint8), (a < .05).astype(np.uint8)
        inner, outer = cv2.erode(solid, _K5), cv2.erode(empty, _K5)
        ring = cv2.findNonZero(cv2.bitwise_and((a > .5).astype(np.uint8), 1 - inner))
        if ring is None:
            return
        x, y = ring.reshape(-1, 2).T                                    # OpenCV 4 and 5 differ in the shape
        # Local colours are smooth, so they are solved at half size; the edge itself is read at full working size.
        half = (max(1, w // 2), max(1, h // 2))
        img = cv2.resize(rgb, half, interpolation=cv2.INTER_NEAREST)
        r = (max(5, min(shape) // 48 | 1),) * 2
        ys, xs = np.minimum(y // 2, half[1] - 1), np.minimum(x // 2, half[0] - 1)

        def local_colour(mask):
            m = cv2.resize(mask, half, interpolation=cv2.INTER_NEAREST)
            colour = cv2.blur(cv2.bitwise_and(img, img, mask=m).astype(np.float32), r)[ys, xs]
            share = cv2.blur(m.astype(np.float32), r)[ys, xs]
            return colour / np.maximum(share, 1e-6)[:, None], share > .04

        fg, ok_f = local_colour(inner)
        bg, ok_b = local_colour(outer)
        line = fg - bg
        contrast2 = (line * line).sum(1)
        keep = ok_f & ok_b & (contrast2 > 40 ** 2)                      # same colours: a halo would be invisible
        if keep.sum() < 50:
            return
        y, x, line, bg = y[keep], x[keep], line[keep], bg[keep]
        shown = np.clip(((rgb[y, x] - bg) * line).sum(1) / contrast2[keep], 0, 1)
        excess = np.maximum(a[y, x] - shown, 0)
        row["halo"] = float(excess.mean()) * 100
        across = -(-w // TILE)
        where = y // TILE * across + x // TILE
        count = np.bincount(where)
        mean = (np.bincount(where, excess) / np.maximum(count, 1))[count > 25]
        if len(mean) >= 3:
            row["halo_tile"] = float(np.sort(mean)[-3]) * 100           # third worst: one odd tile is not a halo

    # ---- result and saved state ---------------------------------------------------------------
    def finish(self) -> list[dict]:
        return self._issues.finish()

    @staticmethod
    def analyse_stats(rows: Iterable[Mapping], fps: float, thresholds: Mapping[str, float] | None = None) -> list[dict]:
        return analyse_stats(rows, fps, thresholds)

    def export_state(self) -> dict[str, np.ndarray]:
        """Arrays for numpy.savez. import_state(numpy.load(...)) continues exactly where this stopped."""
        meta = {"fps": self.fps, "side": self.side, "thresholds": self.thresholds, "last": self._last,
                "areas": list(self._areas), "issues": self._issues.state()}
        return {"qc_meta": np.array(json.dumps(meta)), **{f"qc_{k}": v for k, v in self._maps.items()}}

    def import_state(self, state: Mapping[str, np.ndarray]) -> None:
        meta = json.loads(str(state["qc_meta"]))
        self.fps, self.side, self.thresholds = meta["fps"], meta["side"], meta["thresholds"]
        self._last = meta["last"]
        self._areas = deque(meta["areas"], maxlen=15)
        self._maps = {k: np.array(state[f"qc_{k}"]) for k in _MAPS if f"qc_{k}" in state}
        self._issues = _IssueBuilder(self.fps, self.thresholds, meta["issues"])

    def __getstate__(self):
        return self.export_state()

    def __setstate__(self, state):
        self.__init__()
        self.import_state(state)


class _IssueBuilder:
    """Turns rows into issues, one row at a time. The same code runs live and on a saved stats.jsonl."""

    def __init__(self, fps: float, thresholds: Mapping[str, float], state: dict | None = None):
        self.t, self.fps = thresholds, fps
        self.gap = max(1, round(MERGE_SECONDS * fps))
        state = state or {}
        self.open: dict[str, dict] = state.get("open", {})
        self.closed: list[dict] = state.get("closed", [])
        self.hole_since = state.get("hole_since")

    def state(self) -> dict:
        return {"open": self.open, "closed": self.closed, "hole_since": self.hole_since}

    def _mark(self, kind: str, first: int, last: int, value: float, limit: float, place=None, unit: str = "pct") -> None:
        at = self.open.get(kind)
        if at and first - at["end_frame"] > self.gap:
            self.closed.append(self.open.pop(kind))
            at = None
        if at is None:
            at = self.open[kind] = {"frame": first, "end_frame": last, "kind": kind, "peak": 0.0,
                                    "measured": {"limit": limit, "frames_over_limit": 0}}
        at["frame"], at["end_frame"] = min(at["frame"], first), max(at["end_frame"], last)
        at["measured"]["frames_over_limit"] += 1
        if value / limit > at["peak"]:                                   # keep the worst moment
            at["peak"] = value / limit
            at["measured"].update(limit=limit, worst_frame=last, unit=unit, value=round(value, 2))
            if place is not None:
                at["measured"]["place"] = place

    def add(self, row: Mapping) -> None:
        t, n = self.t, int(row["frame"])
        get = lambda key: row.get(key) or 0.0
        if get("hole_total_pct") >= t["hole_pct"] / 2:
            self.hole_since = n if self.hole_since is None else self.hole_since
        since, self.hole_since = self.hole_since, self.hole_since if get("hole_total_pct") >= t["hole_pct"] / 2 else None
        if row["area_pct"] < t["empty_area_pct"]:
            self._mark("empty", n, n, 100 - row["area_pct"], 100 - t["empty_area_pct"])
            self.open["empty"]["measured"]["value"] = round(min(row["area_pct"], self.open["empty"]["measured"].get("area_pct", 100)), 2)
            self.open["empty"]["measured"]["area_pct"] = self.open["empty"]["measured"]["value"]
            return                                                       # nothing else can be judged
        if get("lost_pct") >= t["lost_pct"]:
            self._mark("lost_part", n, n, get("lost_pct"), t["lost_pct"], row.get("lost_box"))
        if get("hole_pct") >= t["hole_pct"]:
            self._mark("hole", n, n, get("hole_pct"), t["hole_pct"], row.get("hole_box"))
        if get("hole_closed_pct") >= t["hole_pct"]:                      # it was open until the frame before
            first = max(since if since is not None else n - 1, n - round(CARRY_SECONDS * self.fps), 0)
            self._mark("hole", min(first, n - 1), n - 1, get("hole_closed_pct"), t["hole_pct"], row.get("hole_box"))
        if get("blob_pct") >= t["blob_pct"]:
            self._mark("extra_blob", n, n, get("blob_pct"), t["blob_pct"], row.get("blob_box"))
        if get("gain_pct") >= t["gain_pct"]:
            self._mark("area_jump", n, n, get("gain_pct"), t["gain_pct"], row.get("gain_box"))
        elif abs(get("area_step_pct")) >= t["area_step_pct"]:
            self._mark("area_jump", n, n, abs(get("area_step_pct")), t["area_step_pct"])
        if get("reversal_tile") >= t["flicker_reversal"]:
            self._mark("flicker", n - 1, n, get("reversal_tile"), t["flicker_reversal"], row.get("flicker_at"))
        elif get("flicker_tile") >= t["flicker_step"]:
            self._mark("flicker", n, n, get("flicker_tile"), t["flicker_step"], row.get("flicker_at"))
        if get("halo_tile") >= t["halo"]:
            self._mark("halo", n, n, get("halo_tile"), t["halo"])

    def finish(self) -> list[dict]:
        """May be called at any time; the open issues stay open."""
        found = [*self.closed, *self.open.values()]
        near = lambda a, b: a["frame"] <= b["end_frame"] + self.gap and b["frame"] <= a["end_frame"] + self.gap
        within = lambda a, b: a["frame"] >= b["frame"] - self.gap and a["end_frame"] <= b["end_frame"] + self.gap
        # One defect, one issue: a missing hand also makes the edge flicker and the size jump.
        covers = {"area_jump": (near, ("lost_part", "hole", "extra_blob", "empty")), "lost_part": (within, ("empty",)),
                  "hole": (within, ("empty", "lost_part")), "extra_blob": (within, ("empty",)), "halo": (within, ("empty", "area_jump")),
                  "flicker": (within, ("empty", "lost_part", "extra_blob", "area_jump", "hole"))}
        out = []
        for i in found:
            rule, stronger = covers.get(i["kind"], (near, ()))
            # What lasts much longer than the other defect is a defect of its own.
            worth = i["measured"]["frames_over_limit"] / 2 if i["kind"] in ("flicker", "area_jump") else 0
            if any(j["kind"] in stronger and rule(i, j) and j["measured"]["frames_over_limit"] >= worth for j in found):
                continue
            # A breathing edge is too wide in every other frame only. A real halo stays.
            if i["kind"] == "halo" and i["measured"]["frames_over_limit"] < .75 * (i["end_frame"] - i["frame"] + 1) \
                    and any(j["kind"] == "flicker" and within(i, j) for j in found):
                continue
            high, medium = SEVERITY[i["kind"]]
            severity = "high" if i["peak"] >= high else "medium" if i["peak"] >= medium else "low"
            out.append({"frame": i["frame"], "end_frame": i["end_frame"], "kind": i["kind"], "severity": severity,
                        "measured": dict(i["measured"])})
        return sorted(out, key=lambda i: (i["frame"], KINDS.index(i["kind"])))


def analyse_stats(rows: Iterable[Mapping], fps: float, thresholds: Mapping[str, float] | None = None) -> list[dict]:
    """Repeat the judgement from saved rows. A frame that was measured again after a crash counts once, the last time."""
    latest = {int(r["frame"]): r for r in rows}
    b = _IssueBuilder(float(fps), {**THRESHOLDS, **(thresholds or {})})
    for n in sorted(latest):
        b.add(latest[n])
    return b.finish()


# key: (Persian, English). issue_* is the short name, measured_* the sentence: {v} measured value, {n} length in frames.
TEXTS: dict[str, tuple[str, str]] = {
    "issue_empty": ("شخصی پیدا نشد", "No person found"),
    "issue_lost_part": ("احتمال حذف بخشی از بدن", "A body part may be missing"),
    "issue_hole": ("سوراخ در تصویر", "Hole in the picture"),
    "issue_extra_blob": ("تکه اضافه از اتاق", "Extra piece of the room"),
    "issue_area_jump": ("تغییر ناگهانی اندازه", "Sudden change of size"),
    "issue_flicker": ("لرزش لبه", "Edge flicker"),
    "issue_halo": ("هاله دور لبه", "Halo around the edge"),
    "measured_empty": ("در {n} فریم کسی در تصویر پیدا نشد. ماسک فقط {v} درصد تصویر را پوشاند.",
                       "No person was found in {n} frames. The matte covered only {v}% of the picture."),
    "measured_lost_part": ("تا {v} درصد از بدن مجری در {n} فریم حذف شد، ولی در فیلم اصلی هنوز دیده می‌شود.",
                           "Up to {v}% of the presenter disappeared in {n} frames, but it is still visible in the original."),
    "measured_hole": ("سوراخی به اندازه {v} درصد بدن مجری در {n} فریم دیده شد.",
                      "A hole of {v}% of the presenter's size was open in {n} frames."),
    "measured_extra_blob": ("تکه‌ای جدا از مجری به اندازه {v} درصد بدن او در {n} فریم باقی ماند.",
                            "A separate piece of {v}% of the presenter's size stayed in {n} frames."),
    "measured_area_jump": ("ماسک ناگهان {v} درصد تغییر کرد، ولی حرکتی در فیلم آن را توضیح نمی‌دهد. طول: {n} فریم.",
                           "The matte suddenly changed by {v}% without a matching movement in the video. Length: {n} frames."),
    "measured_flicker": ("لبه مجری در {n} فریم لرزید. تغییر شفافیت لبه تا {v} درصد بود.",
                         "The edge flickered in {n} frames. Its opacity changed by up to {v}%."),
    "measured_halo": ("در {n} فریم رنگ اتاق قبلی دور لبه مانده است. سهم آن در لبه تا {v} درصد است.",
                      "The colour of the old room remains around the edge in {n} frames, up to {v}% of the edge."),
}


def describe(issue: Mapping, language: str = "en") -> str:
    """One plain sentence with the values that were really measured."""
    m = issue.get("measured", {})
    n = int(issue["end_frame"]) - int(issue["frame"]) + 1
    text = TEXTS["measured_" + issue["kind"]][0 if language == "fa" else 1].format(v=f"{float(m.get('value', 0)):.1f}", n=n)
    return text.replace(" 1 frames", " 1 frame") if language != "fa" else text
