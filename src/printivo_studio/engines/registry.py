"""Production engine list. Only engines whose licence allows commercial video work may be added here.

To add an engine: write a MattingEngine subclass that needs ONNX Runtime only (no torch in the shipped app)
and append one EngineSpec. The UI, the worker and the cloud worker pick it up without further changes.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from pathlib import Path

from .base import MattingEngine


@dataclass(frozen=True)
class EngineSpec:
    key: str
    factory: str                     # "module:function", imported only when the engine is used
    files: tuple[str, ...]           # paths below the models folder
    license: str
    temporal: bool
    name: dict = field(default_factory=dict)
    description: dict = field(default_factory=dict)
    recommended: bool = False
    warmup: int = 12                 # frames of history the engine needs before its result is settled


ENGINES: dict[str, EngineSpec] = {}


def register(spec: EngineSpec) -> None:
    ENGINES[spec.key] = spec


register(EngineSpec(
    "rvm_resnet50", "printivo_studio.engines.rvm:create", ("rvm/rvm_resnet50_fp32.onnx",), "GPL-3.0", True,
    {"fa": "موتور ویدیویی پایدار", "en": "Stable video engine"},
    {"fa": "حرکت را از فریم‌های قبلی به یاد می‌سپارد. برای ویدیوهای بلند مناسب است.",
     "en": "Remembers motion from earlier frames. Suited to long videos."}, recommended=True))

register(EngineSpec(
    "rvm_hair", "printivo_studio.engines.rvm_hair:create",
    ("rvm/rvm_resnet50_fp32.onnx", "vitmatte_s/vitmatte_s_672_fp16.onnx"), "GPL-3.0 + Apache-2.0", True,
    {"fa": "موتور پایدار با لبه‌های دقیق‌تر", "en": "Stable engine with finer edges"},
    {"fa": "مثل موتور پایدار کار می‌کند و بعد مو، دست و لبه لباس را دوباره و دقیق‌تر برش می‌زند. کل کار حدود ۱۰ برابر بیشتر طول می‌کشد.",
     "en": "Works like the stable engine, then cuts hair, hands and clothing edges again in finer detail. The whole job takes about 10 times longer."}))


def missing_files(spec: EngineSpec, models: str | Path) -> list[str]:
    return [f for f in spec.files if not (Path(models) / f).is_file()]


def create_engine(key: str, models: str | Path | None = None, **options) -> MattingEngine:
    spec = ENGINES[key]
    if models is None:
        from ..core.paths import models_dir
        models = models_dir()
    missing = missing_files(spec, models)
    if missing:
        raise FileNotFoundError("Missing model files: " + ", ".join(missing))
    module, func = spec.factory.split(":")
    return getattr(importlib.import_module(module), func)(Path(models), **options)
