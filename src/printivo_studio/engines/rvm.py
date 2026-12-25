"""Robust Video Matting: recurrent network that carries memory from frame to frame."""
from __future__ import annotations

import logging
import threading
from pathlib import Path

import numpy as np
import onnxruntime as ort

from .base import EngineInfo, Matte, MattingEngine


_GPU = threading.Lock()


class GpuSession:
    """DirectML crashes (access violation) when two sessions of one process run at the same moment. The graphics
    card can only do one thing at a time anyway, so all sessions of the process take turns."""

    def __init__(self, session: ort.InferenceSession):
        self._s = session
        self._shared = session.get_providers()[0] != "CPUExecutionProvider"

    def run(self, outputs, feed):
        if not self._shared:
            return self._s.run(outputs, feed)
        with _GPU:
            return self._s.run(outputs, feed)

    def __getattr__(self, name):
        return getattr(self._s, name)


def make_session(model: str | Path, prefer_gpu: bool = True, threads: int = 6) -> GpuSession:
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    opts.intra_op_num_threads = threads
    available = ort.get_available_providers()
    # Computers with two graphics cards: DirectML would take the one the monitor hangs on, so ask for the strongest.
    options = {"DmlExecutionProvider": dict(performance_preference="high_performance", device_filter="gpu"), "CUDAExecutionProvider": {}}
    providers = [(p, options[p]) for p in ("CUDAExecutionProvider", "DmlExecutionProvider") if prefer_gpu and p in available]
    if any(p == "DmlExecutionProvider" for p, _ in providers):                            # required by DirectML
        opts.enable_mem_pattern = False
        opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    with _GPU:
        return GpuSession(ort.InferenceSession(model if isinstance(model, bytes) else str(model), opts, providers=[*providers, "CPUExecutionProvider"]))


FIXED = "rvm/rvm_resnet50_768_fp16.onnx"       # same network, inner size 768x432 built in (benchmarks/export_fixed.py)
INNER = (768, 432)


def fixed_network(model: str | Path, width: int, height: int) -> bytes:
    """The fixed-size network for one outer picture size. It takes the camera picture as it is (uint8, height x width x 3)."""
    import onnx
    from onnx import TensorProto, helper, numpy_helper
    m = onnx.load(str(model))
    g = m.graph
    const = {i.name: i for i in g.initializer}
    for n in g.node:
        if n.op_type == "Resize" and len(n.input) == 4:                                  # matte back to the outer size
            const[n.input[3]].CopyFrom(numpy_helper.from_array(np.array([1, 4, height, width], np.int64), n.input[3]))
    first = next(n for n in g.node if "src" in n.input)                                  # float32 -> float16 of the picture
    small = next(n for n in g.node if n.op_type == "Resize" and n.input[0] == first.output[0])
    scale = np.array([1, 1, INNER[1] / height, INNER[0] / width], np.float32)
    const[small.input[2]].CopyFrom(numpy_helper.from_array(scale, small.input[2]))
    g.initializer.append(numpy_helper.from_array(np.array(1 / 255, np.float32), "src_scale"))
    head = [helper.make_node("Cast", ["src"], ["src_f"], to=TensorProto.FLOAT), helper.make_node("Unsqueeze", ["src_f"], ["src_u"], axes=[0]),
            helper.make_node("Transpose", ["src_u"], ["src_t"], perm=[0, 3, 1, 2]), helper.make_node("Mul", ["src_t", "src_scale"], ["src_n"])]
    first.input[0] = "src_n"
    nodes = head + list(g.node)
    del g.node[:]
    g.node.extend(nodes)
    src = next(i for i in g.input if i.name == "src")
    src.CopyFrom(helper.make_tensor_value_info("src", TensorProto.UINT8, [height, width, 3]))
    del g.value_info[:]
    return m.SerializeToString()


class RVMEngine(MattingEngine):
    info = EngineInfo("rvm_resnet50", "Robust Video Matting (ResNet50)", "GPL-3.0", True, True,
                      "GPL-3.0: a distributed application that bundles it must also be GPL.")

    def __init__(self, model: str | Path, downsample: float | None = None, prefer_gpu: bool = True, threads: int = 6):
        self.session = make_session(model, prefer_gpu, threads)
        self.device_name = self.session.get_providers()[0]
        self.downsample = downsample
        self._rec = None
        fixed = Path(model).parent.parent / FIXED
        self.fixed = fixed if fixed.is_file() and self.device_name.startswith("Dml") and not downsample else None
        self._fast: dict[tuple[int, int], GpuSession | None] = {}

    def fast(self, w: int, h: int) -> GpuSession | None:
        """The network in one piece for this picture size (1.5 times faster), or None: other shape, or the driver refuses it."""
        if self.fixed is None or w * INNER[1] != h * INNER[0] or w < INNER[0]:
            return None
        if (w, h) not in self._fast:
            try:
                self._fast = {(w, h): make_session(fixed_network(self.fixed, w, h))}
            except Exception as exc:
                logging.getLogger("printivo.engine").warning("fixed-size network refused, using the general one: %s", str(exc)[:200])
                self._fast = {(w, h): None}
        return self._fast[w, h]

    def step(self, frame: np.ndarray) -> Matte:
        h, w = frame.shape[:2]
        fast = self.fast(w, h)
        if fast is not None:
            shapes = [i.shape for i in fast.get_inputs()[1:]]
            rec = self._rec if self._rec and [list(r.shape) for r in self._rec] == [list(s) for s in shapes] else [np.zeros(s, np.float32) for s in shapes]
            pha, *self._rec = fast.run(["pha", "r1o", "r2o", "r3o", "r4o"],
                                       {"src": np.ascontiguousarray(frame), "r1i": rec[0], "r2i": rec[1], "r3i": rec[2], "r4i": rec[3]})
            return Matte(np.clip(pha[0, 0], 0, 1))
        ratio = self.downsample or min(1.0, 768 / max(h, w))
        rec = self._rec or [np.zeros((1, 1, 1, 1), np.float32)] * 4
        src = frame.astype(np.float32).transpose(2, 0, 1)[None] / 255.0
        fgr, pha, *self._rec = self.session.run(None, {
            "src": src, "r1i": rec[0], "r2i": rec[1], "r3i": rec[2], "r4i": rec[3],
            "downsample_ratio": np.array([ratio], np.float32)})
        return Matte(pha[0, 0], fgr[0].transpose(1, 2, 0))

    # The recurrent memory is saved with every finished chunk, so a stopped job continues without a visible seam.
    def reset(self) -> None:
        self._rec = None

    def export_state(self) -> dict:
        return {} if self._rec is None else {f"r{i}": r for i, r in enumerate(self._rec)}

    def import_state(self, state: dict) -> None:
        self._rec = [np.asarray(state[f"r{i}"], np.float32) for i in range(4)] if state else None


def create(models: Path, **options) -> RVMEngine:
    ratio = options.get("downsample")
    return RVMEngine(models / "rvm/rvm_resnet50_fp32.onnx", float(ratio) if ratio else None,
                     prefer_gpu=bool(options.get("prefer_gpu", True)), threads=int(options.get("threads", 6)))
