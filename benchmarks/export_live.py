"""Small networks for live work.  export_live.py  ->  models/rvm/rvm_mobilenetv3_live_1280_fp16.onnx and ..._768_fp16.onnx

Same method as export_fixed.py, with two differences: the camera picture goes in as uint8 (height x width x 3), and the memory of
the network stays in half precision, so it can remain on the graphics card between two pictures."""
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "src"), str(Path(__file__).resolve().parent)]
import export_fixed as X                                                    # noqa: E402

CHANNELS = (16, 20, 40, 64)
INNER = (512, 288)


def build(width: int, height: int) -> onnx.ModelProto:
    from onnxruntime.transformers.float16 import convert_float_to_float16
    with tempfile.TemporaryDirectory(dir=X.MODELS.parent / "cache") as folder:
        copy = shutil.copy(X.MODELS / "rvm/rvm_mobilenetv3_fp32.onnx", Path(folder) / "m.onnx")
        sizes = {"src": (1, 3, height, width), **{f"r{k + 1}i": (1, c, INNER[1] >> (k + 1), INNER[0] >> (k + 1)) for k, c in enumerate(CHANNELS)}}
        m = X.freeze(Path(copy), sizes, {"downsample_ratio": np.array([INNER[0] / width], np.float32)}, ("fgr",))
    m = convert_float_to_float16(X.tidy_rvm(m), keep_io_types=False)
    g = m.graph
    g.initializer.append(numpy_helper.from_array(np.array(1 / 255, np.float16), "src_scale"))
    for n in g.node:
        for k, i in enumerate(n.input):
            if i == "src":
                n.input[k] = "src_n"
    nodes = [helper.make_node("Cast", ["src"], ["src_f"], to=TensorProto.FLOAT16), helper.make_node("Transpose", ["src_f"], ["src_t"], perm=[0, 3, 1, 2]),
             helper.make_node("Mul", ["src_t", "src_scale"], ["src_n"]), *g.node]
    del g.node[:]
    g.node.extend(nodes)
    next(i for i in g.input if i.name == "src").CopyFrom(helper.make_tensor_value_info("src", TensorProto.UINT8, [1, height, width, 3]))
    del g.value_info[:]
    onnx.checker.check_model(m)
    return m


if __name__ == "__main__":
    for w, h in ((1280, 720), (768, 432)):
        onnx.save(build(w, h), str(X.MODELS / f"rvm/rvm_mobilenetv3_live_{w}_fp16.onnx"))
