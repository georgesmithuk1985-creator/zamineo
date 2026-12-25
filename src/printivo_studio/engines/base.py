"""Common contract for every matting engine."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterable, Iterator

import numpy as np


@dataclass
class Matte:
    alpha: np.ndarray                    # float32 HxW, 0..1, same size as the input frame
    foreground: np.ndarray | None = None # float32 HxWx3, 0..1, decontaminated colour if the model predicts it


@dataclass(frozen=True)
class EngineInfo:
    key: str
    title: str
    license: str
    commercial_use: bool
    temporal: bool
    notes: str = ""


class MattingEngine(ABC):
    """Frames are RGB uint8 and must be fed in order. The engine keeps its own memory between frames; that
    memory can be exported after any frame, so a long job continues after a crash without a visible seam."""
    info: EngineInfo
    device_name: str = "CPUExecutionProvider"

    @abstractmethod
    def step(self, frame: np.ndarray) -> Matte:
        """Matte for the next frame."""

    def warm(self, frame: np.ndarray) -> None:
        """A frame before the first wanted one: builds up the memory, its matte is not used."""
        self.step(frame)

    def reset(self) -> None:
        """Forget all earlier frames."""

    def export_state(self) -> dict:
        """Memory as a dict of numpy arrays (np.savez-able)."""
        return {}

    def import_state(self, state: dict) -> None:
        pass

    def process(self, frames: Iterable[np.ndarray]) -> Iterator[Matte]:
        self.reset()
        for frame in frames:
            yield self.step(frame)

    def close(self) -> None:
        pass
