"""Shared helpers for the ONNX exports (developer tools, PyTorch allowed here)."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import onnx


def optimise(src: Path, dst: Path) -> None:
    """Fold constants and simplify with ONNX Runtime's hardware-independent passes, keep one self-contained file."""
    import onnxruntime as ort
    o = ort.SessionOptions()
    o.log_severity_level = 3
    o.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    o.optimized_model_filepath = str(dst)
    ort.InferenceSession(str(src), o, providers=["CPUExecutionProvider"])
    m = onnx.load(str(dst))
    for n in m.graph.node:                 # DirectML rejects allowzero=1; no dimension is zero here, so the meaning is the same
        if n.op_type == "Reshape":
            del n.attribute[:]
    onnx.save(m, str(dst))


def to_fp16(src: Path, dst: Path, keep_float: tuple[str, ...] = ()) -> None:
    """Half precision weights and maths, float32 input/output. Node types in keep_float stay in float32."""
    from onnxruntime.transformers.float16 import convert_float_to_float16
    m = onnx.load(str(src))
    m = convert_float_to_float16(m, keep_io_types=True, disable_shape_infer=False, op_block_list=list(keep_float))
    onnx.save(m, str(dst))


def ops(path: Path) -> dict:
    count: dict[str, int] = {}
    for n in onnx.load(str(path), load_external_data=False).graph.node:
        count[n.op_type] = count.get(n.op_type, 0) + 1
    return dict(sorted(count.items(), key=lambda kv: -kv[1]))


def diff(a: np.ndarray, b: np.ndarray) -> str:
    d = np.abs(a.astype(np.float64) - b.astype(np.float64))
    return f"max {d.max():.6f}  mean {d.mean():.7f}  p99.9 {np.percentile(d, 99.9):.6f}"


def low_priority() -> None:
    import psutil
    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
