"""A picture of the empty room for live work. The small network sometimes takes a chair behind the presenter for a part of the
body. With a photograph of the room without presenter it can be removed:

1. A compact thing that looks exactly like the room at the same place is not the presenter.
2. A thing with a strong colour (a yellow chair) moves with the presenter. Its colour, taken from the photograph, is removed around the
   place where it stood.

Nothing is removed that has a typical colour of the presenter, and nothing in the middle of the body: only what is joined to the
visible room. The soft edge of hair and quick hands is left as the network made it. Measured in docs/en/LIVE.md."""
from __future__ import annotations

import threading

import cv2
import numpy as np

SHOTS = 20                                                   # pictures that make the photograph
LEARN = 10                                                   # every so many pictures the slow parts are done
STRONG = 85                                                  # difference between the largest and the smallest channel: a strong colour
OWN = 0.0008                                                 # share of the presenter from which a colour is typical
WORN = 0.12                                                  # so much of the presenter in the colour of the thing: it is a piece of clothing
REACH = 0.14                                                 # of the width: so far a coloured thing may have moved


def _disc(r: int) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def _bins(rgb: np.ndarray) -> np.ndarray:
    """One number (0..4095) for every colour in a list, 16 steps per channel."""
    x = (rgb >> 4).astype(np.int32)
    return (x[..., 0] << 8) | (x[..., 1] << 4) | x[..., 2]


def _wider(table: np.ndarray) -> np.ndarray:
    """A colour table together with the neighbouring colours."""
    t = np.pad(table.reshape(16, 16, 16), 1)
    c = t[1:-1, 1:-1, 1:-1]
    return (c + t[:-2, 1:-1, 1:-1] + t[2:, 1:-1, 1:-1] + t[1:-1, :-2, 1:-1] + t[1:-1, 2:, 1:-1] + t[1:-1, 1:-1, :-2] + t[1:-1, 1:-1, 2:]).ravel()


def _strong(rgb: np.ndarray, limit: float) -> np.ndarray:
    """255 where the colour is strong. Red to orange is left out: that is where every skin and every lip lies."""
    r, g, b = cv2.split(rgb)
    top, low = cv2.max(cv2.max(r, g), b), cv2.min(cv2.min(r, g), b)
    strong = cv2.inRange(cv2.subtract(top, low), limit, 255)
    # hue below 40 degrees or above 330: red is the largest channel, and green lies less than two thirds of the way up from blue
    warm = cv2.compare(r, top, cv2.CMP_EQ) & cv2.compare(cv2.addWeighted(g, 1, low, -1, 0), cv2.convertScaleAbs(cv2.subtract(top, low), alpha=0.66), cv2.CMP_LT)
    return strong & cv2.bitwise_not(warm)


class LiveRoom:
    def __init__(self, width: int, height: int):
        self.full, self.size = (width, height), (width // 2, height // 2)
        self.lock = threading.Lock()
        self.plate: np.ndarray | None = None
        self.shots: list | None = None
        self.forget()

    def forget(self) -> None:
        with self.lock:
            self.plate, self.shots, self.presenter = None, None, 0.0

    def photograph(self) -> None:
        """The next pictures show the room without presenter."""
        with self.lock:
            self.shots, self.presenter = [], 0.0

    @property
    def ready(self) -> bool:
        return self.plate is not None

    def _photo(self, small: np.ndarray) -> None:
        self.shots.append(small)
        if len(self.shots) < SHOTS:
            return
        shots, self.shots = np.stack(self.shots).astype(np.float32), None
        self.plate = shots.mean(0)
        self.noise = max(1.5, float(np.median(np.abs(shots[:, ::4, ::4] - self.plate[::4, ::4]).max(-1))))
        self.gain, self.count, self.typical = np.ones(3, np.float32), 0, None
        self.before = np.zeros(self.size[::-1], np.uint8)
        self._level()

    def _level(self) -> None:
        """The room as the camera would show it now: a webcam changes its exposure when somebody sits down."""
        self.now = np.clip(self.plate * self.gain, 0, 255).astype(np.uint8)
        strong = cv2.morphologyEx(_strong(self.now, STRONG), cv2.MORPH_OPEN, _disc(6)) >> 7               # things, not small spots
        count = np.bincount(_bins(self.now[strong > 0]), minlength=4096)
        self.strong = _wider(count) > 0
        w, h = self.size
        less = cv2.resize(strong * 255, (w // 8, h // 8), interpolation=cv2.INTER_AREA)
        self.near = cv2.resize(cv2.dilate(less, _disc(max(1, round(REACH * w / 8)))), self.size, interpolation=cv2.INTER_LINEAR)

    def _learn(self, small: np.ndarray, a: np.ndarray, away: np.ndarray) -> None:
        room = cv2.erode((a < 8).astype(np.uint8), _disc(9))[::4, ::4] > 0
        x, y = small[::4, ::4], self.plate[::4, ::4]
        room &= away[::4, ::4] < 60
        if room.sum() > 400:
            gain = np.clip(np.median((x[room] + 2.0) / (y[room] + 2.0), axis=0), 0.6, 1.6).astype(np.float32)
            if np.abs(gain - self.gain).max() > 0.01:
                self.gain = self.gain + 0.5 * (gain - self.gain)
                self._level()
        core = cv2.erode((a > 247).astype(np.uint8), _disc(8))[::2, ::2] > 0
        if core.sum() > 600:
            table = np.bincount(_bins(small[::2, ::2][core]), minlength=4096) / core.sum()
            worn = table[self.strong].sum() > WORN                                                     # a shirt in the colour of the chair
            table = _wider(table)
            if not worn:                                                                              # a piece of the chair that the network took along
                table[self.strong] = 0
            self.typical = table if self.typical is None else 0.85 * self.typical + 0.15 * table

    def __call__(self, rgb: np.ndarray, matte: np.ndarray) -> np.ndarray:
        """rgb and matte in the size of the network. Returns the matte without the places that are clearly the room."""
        if self.plate is None and self.shots is None:
            return matte
        small = cv2.resize(rgb, self.size, interpolation=cv2.INTER_AREA)
        with self.lock:
            if self.shots is not None:
                self.presenter = max(self.presenter, float((matte[::8, ::8] > 0.5).mean()))   # somebody who did not step out
                self._photo(small)
            if self.plate is None or self.shots is not None:
                return matte
            a = (np.clip(matte[::2, ::2].astype(np.float32), 0, 1) * 255).astype(np.uint8)             # the network gives values far below 0
            d = cv2.split(cv2.absdiff(small, self.now))
            away = cv2.max(cv2.max(d[0], d[1]), d[2])
            self.count += 1
            if self.count % LEARN == 1:
                self._learn(small, a, away)
            if self.typical is None:
                return matte
            # Only places that the network calls presenter are in question, and only compact ones: the soft edge of hair and hands
            # always looks a little like the room and has to stay as it is.
            solid, limit = cv2.inRange(a, 170, 255), 5 + 2.5 * self.noise
            same = cv2.inRange(cv2.blur(away, (5, 5)), 0, limit) & cv2.inRange(away, 0, 2 * limit) & solid
            same = cv2.morphologyEx(same, cv2.MORPH_OPEN, _disc(4))
            y, x = np.nonzero(solid & self.near & _strong(small, STRONG * 0.8))
            if len(y):
                hit = self.strong[_bins(small[y, x])]
                same[y[hit], x[hit]] = 255
            y, x = np.nonzero(same)
            if len(y):
                own = self.typical[_bins(small[y, x])] > OWN
                same[y[own], x[own]] = 0
            same = cv2.morphologyEx(same, cv2.MORPH_OPEN, _disc(1))
            y, x = np.nonzero(cv2.dilate(same, _disc(4)) & cv2.inRange(a, 1, 255) & cv2.bitwise_not(same))   # with the soft edge of the thing itself
            if len(y):
                more = (a[y, x] < 170) | (self.typical[_bins(small[y, x])] < OWN)
                same[y[more], x[more]] = 255
            bx, by, bw, bh = cv2.boundingRect(same)
            if bw:
                # only what is joined to the visible room, never a place in the middle of the body
                box = np.s_[max(0, by - 2):by + bh + 2, max(0, bx - 2):bx + bw + 2]
                n, label = cv2.connectedComponents(same[box] | cv2.inRange(a[box], 0, 25), connectivity=4, ltype=cv2.CV_16U)
                free = np.bincount(label[a[box] <= 25], minlength=n) > 0
                free[0] = False
                same[box] &= free[label].astype(np.uint8) * 255
            cut = cv2.blur(same, (3, 3))
            self.before = cv2.addWeighted(cut, 0.65, self.before, 0.35, 0)
            x, y, w, h = cv2.boundingRect(self.before)
            if not w:
                return matte
            keep = 1 - cv2.resize(self.before[y:y + h, x:x + w], (2 * w, 2 * h), interpolation=cv2.INTER_LINEAR).astype(np.float32) / 255
        out, box = matte.copy(), np.s_[2 * y:2 * (y + h), 2 * x:2 * (x + w)]
        out[box] = out[box].astype(np.float32) * keep
        return out
