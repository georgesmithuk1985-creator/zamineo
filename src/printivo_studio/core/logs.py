"""The log file of the program and of its workers. Kept apart from worker.py: the window needs it before the start screen, and worker.py
loads the picture libraries, which takes more than a second."""
from __future__ import annotations

import logging
from pathlib import Path


def setup_logging(folder: Path, name: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    from logging.handlers import RotatingFileHandler
    h = RotatingFileHandler(folder / f"{name}.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.INFO)
