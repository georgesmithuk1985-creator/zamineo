"""Fixed-size half precision networks for DirectML.  export_fixed.py  ->  models/rvm/rvm_resnet50_768_fp16.onnx,
models/depth_anything_v2_small/model_518x294_fp16.onnx

With changing sizes DirectML runs every step on its own. With fixed sizes it builds the whole network once and runs it in one
piece. The inner size of RVM is always 768x432 in this program; only the outer picture size differs, and engines/rvm.py sets that."""
import sys
from pathlib import Path

import numpy as np
import onnx
import onnxruntime as ort
from onnx import helper, numpy_helper

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "src"), str(Path(__file__).resolve().parent)]
MODELS = Path(__file__).resolve().parents[1] / "models"
STATE = {"r1i": (1, 16, 216, 384), "r2i": (1, 32, 108, 192), "r3i": (1, 64, 54, 96), "r4i": (1, 128, 27, 48)}


def freeze(model: Path, sizes: dict, constants: dict, drop: tuple = ()) -> onnx.ModelProto:
    m = onnx.load(str(model))
    g = m.graph
    for i in list(g.input):
        if i.name in constants:
            g.input.remove(i)
            g.initializer.append(numpy_helper.from_array(constants[i.name], i.name))
        else:
            i.type.tensor_type.shape.ClearField("dim")
            for d in sizes[i.name]:
                i.type.tensor_type.shape.dim.add().dim_value = d
    for o in list(g.output):
        if o.name in drop:
            g.output.remove(o)
        else:
            o.type.tensor_type.ClearField("shape")
    del g.value_info[:]
    a, b = model.with_name("tmp_a.onnx"), model.with_name("tmp_b.onnx")
    onnx.save(m, str(a))
    o = ort.SessionOptions()
    o.log_severity_level, o.optimized_model_filepath = 3, str(b)
    o.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC            # folds every size calculation
    ort.InferenceSession(str(a), o, providers=["CPUExecutionProvider"])
    out = onnx.load(str(b))
    a.unlink(), b.unlink()
    return out


def tidy_rvm(m: onnx.ModelProto) -> onnx.ModelProto:
    """Removes steps that do nothing at this size and the unused colour output. The last limiter (0..1) is done in NumPy:
    DirectML refuses it inside the whole network."""
    m = onnx.shape_inference.infer_shapes(m)
    g = m.graph
    shape = {v.name: [d.dim_value for d in v.type.tensor_type.shape.dim] for v in [*g.value_info, *g.input, *g.output]}
    alias, kept = {}, []
    for n in g.node:
        for k, i in enumerate(n.input):
            while i in alias:
                i = alias[i]
            n.input[k] = i
        if n.op_type in ("Expand", "Slice") and shape.get(n.input[0]) and shape[n.input[0]] == shape.get(n.output[0]):
            alias[n.output[0]] = n.input[0]
        else:
            kept.append(n)
    need, live = {o.name for o in g.output}, []
    for n in reversed(kept):
        if set(n.output) & need:
            live.append(n)
            need |= set(n.input)
    live.reverse()
    end = next(n for n in live if n.op_type == "Clip" and n.output[0] == "pha")
    live.remove(end)
    split = next(n for n in live if end.input[0] in n.output)                         # colour (3) and matte (1)
    assert split.op_type == "Split" and list(split.output).index(end.input[0]) == 1
    for name, value in (("pha_from", 3), ("pha_to", 4), ("pha_axis", 1)):
        g.initializer.append(numpy_helper.from_array(np.array([value], np.int64), name))
    live[live.index(split)] = helper.make_node("Slice", [split.input[0], "pha_from", "pha_to", "pha_axis"], ["pha"], name="matte_only")
    del g.node[:]
    g.node.extend(live)
    need = {i for n in live for i in n.input}
    for i in [i for i in g.initializer if i.name not in need]:
        g.initializer.remove(i)
    del g.value_info[:]
    onnx.checker.check_model(m)
    return m


def main():
    from onnxruntime.transformers.float16 import convert_float_to_float16
    m = freeze(MODELS / "rvm/rvm_resnet50_fp32.onnx", {"src": (1, 3, 1080, 1920), **STATE}, {"downsample_ratio": np.array([0.4], np.float32)}, ("fgr",))
    m = convert_float_to_float16(tidy_rvm(m), keep_io_types=True)
    for r in [n for n in m.graph.node if n.op_type == "Resize"]:
        print(r.name, list(r.input))
    onnx.save(m, str(MODELS / "rvm/rvm_resnet50_768_fp16.onnx"))
    d = freeze(MODELS / "depth_anything_v2_small/model_fp16.onnx", {"pixel_values": (1, 3, 294, 518)}, {})
    onnx.save(d, str(MODELS / "depth_anything_v2_small/model_518x294_fp16.onnx"))


if __name__ == "__main__":
    main()
