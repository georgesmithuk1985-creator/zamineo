"""Every theme: complete, named in both languages, and every text easy to read on every surface."""
import json
import re
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parents[1] / "src" / "printivo_studio"
CODE = (UI / "qml" / "theme" / "Theme.qml").read_text("utf-8")


def colours(line: str) -> dict:
    return dict(re.findall(r'(\w+): "#([0-9a-f]{6})"', line))


BASE = {k: colours(re.search(rf"var {k}: \(\{{(.*?)\}}\)", CODE, re.S).group(1)) for k in ("dark", "bright")}
THEMES = {m.group(1): {**BASE["bright" if m.group(1) in ("daylight", "paper") else "dark"], **colours(m.group(2))}
          for m in re.finditer(r"^        (\w+): \{ (ink:.*?) \},?$", CODE, re.M)}


def rgb(c: str) -> list[float]:
    return [int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def over(top: list[float], alpha: float, below: list[float]) -> list[float]:
    return [a * alpha + b * (1 - alpha) for a, b in zip(top, below)]


def contrast(a: list[float], b: list[float]) -> float:
    light = lambda c: sum(w * (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4) for w, x in zip((0.2126, 0.7152, 0.0722), c))
    x, y = sorted((light(a), light(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def test_the_list_is_the_same_everywhere():
    from printivo_studio.ui.controller import DEFAULTS, THEMES as allowed
    keys = tuple(re.findall(r'"(\w+)"', re.search(r"var keys: \[(.*?)\]", CODE).group(1)))
    assert keys == allowed == tuple(THEMES) and DEFAULTS["theme"] in keys
    for lang in ("fa", "en"):
        texts = json.loads((UI / "ui" / "i18n" / f"{lang}.json").read_text("utf-8"))
        assert len({texts[f"theme_{k}"] for k in keys}) == len(keys)


@pytest.mark.parametrize("name", THEMES)
def test_texts_are_readable(name):
    p = {k: rgb(v) for k, v in THEMES[name].items()}
    light = name in ("daylight", "paper")
    glass = 0.78 if light else 0.62
    surfaces = {"wall": p["top"], "window": p["ink"], "menu": p["raised"], "chosen part": p["plate"], "panel": over(p["glass"], glass, p["top"]), "dialog": over(p["glass"], 0.92 if light else 0.84, p["ink"])}
    # the coloured corner of the room behind the panel: a bright room is tinted, a dark one gets light added
    corner = over(p["glow"], 0.75, p["low"]) if light else [min(1, a + b) for a, b in zip(p["glow"], p["low"])]
    surfaces["panel in the coloured corner"] = over(p["glass"], glass, corner)
    weak = {(kind, where): round(contrast(p[kind], c), 2) for where, c in surfaces.items() for kind in ("text", "soft", "faint", "high", "good", "warn", "bad", "calm") if contrast(p[kind], c) < 4.5
            and not (where == "chosen part" and kind in ("faint", "good", "warn", "bad", "calm"))}          # only the name of the part stands there
    assert not weak
    assert contrast(p["on"], p["accent"]) >= 4.5 and contrast(p["on"], [min(1, x * 1.16) for x in p["accent"]]) >= 4.0
    assert contrast(p["accent"], p["ink"]) >= 3                                                            # switches, sliders, frames
