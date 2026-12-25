"""The empty room, learned from the film itself, and what it is good for: a foot or a hand that the network lost in a quick
movement is brought back, because the camera stands still and there is something in the picture that is not the room.

Only parts that the quality check (quality.py) calls lost are touched. With a moving camera or changing light there is no
empty room to compare with; Room.learn then returns None. Evidence: docs/en/QUALITY_CONTROL.md."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Iterable, Sequence

import cv2
import numpy as np

LINES = 540                                              # working size
SAMPLES = 24                                             # pictures the room is learned from
SEEN = 4                                                 # a place must have been empty this often
STILL = 4.0                                              # grey levels: more change than this in the empty room means that the camera moves
SURE, MAYBE = 26, 13                                     # grey levels away from the empty room


def _disc(r: int) -> np.ndarray:
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def small(frame: np.ndarray) -> np.ndarray:
    """The picture in the working size; more is not needed here, and many of them have to fit into the memory."""
    size = (round(frame.shape[1] * LINES / frame.shape[0]), LINES)
    return frame if frame.shape[1::-1] == size else cv2.resize(frame, size, interpolation=cv2.INTER_AREA)


def _bars(plate: np.ndarray) -> np.ndarray:
    """Black bars at the border of the film (with one pixel more): they are never presenter."""
    dark = plate.max(-1) < 24
    out = np.zeros(dark.shape, bool)
    for view, mark in ((dark, out), (dark[:, ::-1], out[:, ::-1]), (dark.T, out.T), (dark.T[:, ::-1], out.T[:, ::-1])):
        n = int(np.logical_and.accumulate(view.mean(0) > 0.9).sum())
        if n:
            mark[:, :n + 1] = True
    return out


class Room:
    def __init__(self, plate: np.ndarray, known: np.ndarray, noise: float):
        self.plate, self.known, self.noise = plate, known, noise
        self.size = plate.shape[1::-1]
        self.bars = np.zeros(known.shape, bool)

    @classmethod
    def learn(cls, pairs: Iterable[tuple[np.ndarray, np.ndarray]]) -> "Room | None":
        """pairs: some pictures (uint8 RGB) with their mattes (uint8) from the neighbourhood of the place to be repaired."""
        pics, free, size = [], [], None
        for f, a in pairs:
            pics.append(small(f))
            size = pics[0].shape[1::-1]
            half = cv2.resize(a, (size[0] // 2, size[1] // 2), interpolation=cv2.INTER_AREA)
            busy = cv2.dilate((half > 5).astype(np.uint8), np.ones((15, 15), np.uint8))       # and around the presenter: lost parts and shadows
            free.append(cv2.resize(busy, size, interpolation=cv2.INTER_NEAREST) == 0)
        if len(pics) < SEEN:
            return None
        pics, free = np.stack(pics), np.stack(free)
        count = free.sum(0)
        known = count >= SEEN
        if known.mean() < 0.1:
            return None
        order = np.where(free[..., None], pics, 255)                                           # places in use go to the end of the row ...
        order.sort(axis=0)
        middle = np.maximum(count - 1, 0) // 2                                                 # ... so this is the median of the free ones
        plate = np.take_along_axis(order, np.broadcast_to(middle[None, ..., None], (1, *order.shape[1:])), 0)[0]
        some = known[::4, ::4]
        away = np.abs(pics[:, ::4, ::4].astype(np.int16) - plate[::4, ::4]).max(-1) * free[:, ::4, ::4]
        noise = float(np.median(away.sum(0)[some] / count[::4, ::4][some]))
        if noise > STILL:
            return None
        room = cls(plate.astype(np.float32), cv2.erode(known.astype(np.uint8), _disc(2)) > 0, noise)
        room.bars = _bars(plate)
        return room

    def parts(self, img: np.ndarray, a: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """img, a: picture and matte (0..1) in the working size. (places without presenter in the matte although something
        is there that is not the room, presenter with these places, shadow)"""
        calm = cv2.blur(img, (3, 3))
        away = np.abs(calm - self.plate).max(-1)
        ratio = (calm + 4) / (self.plate + 4)
        top, low = ratio.max(-1), ratio.min(-1)
        shadow = (top < 1.02) & (low > 0.6) & (top - low < 0.07)                               # darker in the same colour: a shadow is room too
        maybe = (self.known & ~shadow & (away > MAYBE + self.noise)).astype(np.uint8)
        n, label = cv2.connectedComponents(maybe, connectivity=8)
        real = np.zeros(n, bool)
        real[np.unique(label[(maybe > 0) & (away > SURE + 2 * self.noise)])] = True
        real[0] = False
        body = (a > 0.5).astype(np.uint8)
        other = cv2.morphologyEx(real[label].astype(np.uint8), cv2.MORPH_OPEN, _disc(1))
        whole = cv2.morphologyEx(other | body, cv2.MORPH_CLOSE, _disc(3))
        whole[self.bars] = 0
        new = cv2.morphologyEx(whole & (a < 0.6), cv2.MORPH_OPEN, _disc(3))                    # without strips along the outline
        return new, whole, shadow

    def fill(self, img: np.ndarray, a: np.ndarray, add: np.ndarray, whole: np.ndarray, shadow: np.ndarray) -> np.ndarray:
        """What has to be added to the matte (0..1, working size) so that the places in `add` belong to the presenter."""
        body = (a > 0.5).astype(np.uint8)
        whole = (whole & cv2.dilate(add, _disc(14))) | body
        core = cv2.erode(whole, _disc(3))
        # The edge: how far is the pixel on the way from the colour of the room to the colour of the presenter next to it?
        weight, k = core.astype(np.float32), (31, 31)
        colour = cv2.blur(img * weight[..., None], k) / np.maximum(cv2.blur(weight, k), 1e-3)[..., None]
        way = colour - self.plate
        share = np.clip(((img - self.plate) * way).sum(-1) / np.maximum((way * way).sum(-1), 200), 0, 1)
        zone = (cv2.dilate(whole, _disc(5)) > 0) & self.known
        found = np.where(core > 0, 1, np.where(zone, share, whole)).astype(np.float32)
        found[(shadow & (whole == 0)) | self.bars] = 0
        near = cv2.dilate(add, _disc(9)) | (core & cv2.dilate(add, _disc(30)))                 # half transparent flesh around the place becomes solid too
        return np.maximum(found - a, 0) * cv2.blur(near.astype(np.float32), (9, 9))


def bring_back(room: Room, frames: Sequence[np.ndarray], mattes: Sequence[np.ndarray], lost: Sequence[np.ndarray], threads: int = 4) -> dict[int, np.ndarray]:
    """Pictures that follow each other with their mattes (uint8) and the marks of the quality check (any size, > 0 where a part is
    missing). A marked part is followed through time in both directions, so it does not come and go. Result: only the changed mattes."""
    size, spread = room.size, _disc(8)

    def look(k: int):
        img = small(frames[k]).astype(np.float32)
        a = cv2.resize(mattes[k], size, interpolation=cv2.INTER_AREA).astype(np.float32) / 255
        new, whole, shadow = room.parts(img, a)
        n, label, stats, _ = cv2.connectedComponentsWithStats(new, connectivity=8)
        limit = max(40, 0.002 * float(a.sum()))
        big = stats[:, cv2.CC_STAT_AREA] > limit
        big[0] = False
        return label, big, whole, shadow

    with ThreadPoolExecutor(threads) as pool:
        seen = list(pool.map(look, range(len(frames))))
        take = [np.zeros(len(s[1]), bool) for s in seen]
        for k, (label, big, _, _) in enumerate(seen):
            if (lost[k] > 0).any():
                seed = cv2.dilate(cv2.resize((lost[k] > 0).astype(np.uint8), size, interpolation=cv2.INTER_NEAREST), spread)
                take[k][np.unique(label[seed > 0])] = True
                take[k] &= big
        for order in (range(1, len(seen)), range(len(seen) - 2, -1, -1)):
            for k in order:
                before = k - 1 if order.step == 1 else k + 1
                if take[before].any() and seen[k][1].any():
                    there = cv2.dilate(take[before][seen[before][0]].astype(np.uint8), spread)
                    more = np.zeros(len(take[k]), bool)
                    more[np.unique(seen[k][0][there > 0])] = True
                    take[k] |= more & seen[k][1]

        def make(k: int):
            label, _, whole, shadow = seen[k]
            img = small(frames[k]).astype(np.float32)
            a = cv2.resize(mattes[k], size, interpolation=cv2.INTER_AREA).astype(np.float32) / 255
            more = room.fill(img, a, take[k][label].astype(np.uint8), whole, shadow)
            more = cv2.resize(more, mattes[k].shape[::-1], interpolation=cv2.INTER_LINEAR)
            return k, np.clip(mattes[k] + more * 255 + 0.5, 0, 255).astype(np.uint8)
        return dict(pool.map(make, [k for k in range(len(seen)) if take[k].any()]))
