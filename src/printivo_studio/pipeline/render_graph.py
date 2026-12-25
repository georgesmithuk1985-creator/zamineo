"""Compositing as a small ONNX graph, so 4K rendering runs on any GPU that ONNX Runtime supports (and on the CPU).

The graph has no learned weights. It is built for one fixed canvas size and does, for every frame:
  1. matte refinement to full size with a guided filter (the matte follows the real 4K picture edges),
  2. matte levels and softness (edge controls),
  3. removal of the old room's colour from semi-transparent pixels (multi-scale blur fusion, Forte 2021),
  4. colour gain, light map, light wrap, shadow, final blend.
"""
from __future__ import annotations

import numpy as np

MAP_W, MAP_H = 240, 135          # small maps from the CPU: light, shadow, wrap


class _G:
    def __init__(self):
        self.nodes, self.inits, self.n = [], [], 0

    def const(self, value, dtype=np.float32) -> str:
        self.n += 1
        self.inits.append(numpy_helper.from_array(np.asarray(value, dtype), f"c{self.n}"))
        return f"c{self.n}"

    def __call__(self, op: str, *inputs, **attrs) -> str:
        self.n += 1
        names = [i if isinstance(i, str) else self.const(i) for i in inputs]
        self.nodes.append(helper.make_node(op, names, [f"t{self.n}"], **attrs))
        return f"t{self.n}"

    def named(self, op: str, out: str, *inputs, **attrs) -> None:
        self.nodes.append(helper.make_node(op, list(inputs), [out], **attrs))

    def resize(self, x: str, h: int, w: int, channels: int) -> str:
        self.n += 1
        sizes = self.const([1, channels, h, w], np.int64)
        self.nodes.append(helper.make_node("Resize", [x, "", "", sizes], [f"t{self.n}r"], mode="linear",
                                           coordinate_transformation_mode="half_pixel"))
        return f"t{self.n}r"

    def box(self, x: str, k: int) -> str:
        """Box mean with border handling (only real pixels count)."""
        p = k // 2
        a = self("AveragePool", x, kernel_shape=[1, k], pads=[0, p, 0, p], strides=[1, 1])
        return self("AveragePool", a, kernel_shape=[k, 1], pads=[p, 0, p, 0], strides=[1, 1])

    def clip01(self, x: str) -> str:
        return self("Max", self("Min", x, 1.0), 0.0)


def build(width: int, height: int, alpha_width: int, alpha_height: int, alpha_output: bool = False) -> bytes:
    """Inputs : frame u8 [H,W,3] RGB, alpha u8 [h,w], bg u8 [H,W,3], light f32 [1,3,mh,mw], shadow f32 [1,1,mh,mw],
                wrap f32 [1,3,mh,mw] (already multiplied by the edge weight), gain f32 [1,3,1,1],
                p f32 [4] = matte low point, matte high point, softness, hair detail.
    Output  : out u8 [H,W,3]; with alpha_output u8 [H,W,4] straight colour + alpha (for transparent export)."""
    global onnx, T, helper, numpy_helper                     # half a second to load, and only this way of building pictures needs them
    import onnx
    from onnx import TensorProto as T
    from onnx import helper, numpy_helper
    H, W, h, w = height, width, alpha_height, alpha_width
    g = _G()

    def scalar(i: int) -> str:
        return g("Reshape", g("Gather", "p", g.const(i, np.int64), axis=0), g.const([1, 1, 1, 1], np.int64))

    def picture(name: str) -> str:
        x = g("Cast", name, to=T.FLOAT)
        x = g("Transpose", g("Unsqueeze", x, g.const([0], np.int64)), perm=[0, 3, 1, 2])
        return g("Mul", x, 1 / 255)

    img, bg = picture("frame"), picture("bg")
    alo = g("Mul", g("Cast", g("Unsqueeze", "alpha", g.const([0, 1], np.int64)), to=T.FLOAT), 1 / 255)
    lo, hi, soft, detail = (scalar(i) for i in range(4))

    # 1. Matte to full size ------------------------------------------------------------------------------------
    luma = g("Conv", img, g.const(np.array([0.299, 0.587, 0.114], np.float32).reshape(1, 3, 1, 1)))
    if H % h == 0 and W % w == 0 and H > h:
        k = H // h
        il = g("AveragePool", luma, kernel_shape=[k, k], strides=[k, k])
    else:
        il = luma if H == h else g.resize(luma, h, w, 1)
    r = max(3, round(h * 0.0065)) | 1
    mi, ma = g.box(il, r), g.box(alo, r)
    cov = g("Sub", g.box(g("Mul", il, alo), r), g("Mul", mi, ma))
    var = g("Sub", g.box(g("Mul", il, il), r), g("Mul", mi, mi))
    a = g("Div", cov, g("Add", var, 4e-4))
    b = g("Sub", ma, g("Mul", a, mi))
    a, b, plain = g.box(a, r), g.box(b, r), alo
    if H != h:
        a, b, plain = g.resize(a, H, W, 1), g.resize(b, H, W, 1), g.resize(alo, H, W, 1)
    guided = g.clip01(g("Add", g("Mul", a, luma), b))
    # Only the soft edge band follows the picture. Solid presenter and clean background stay untouched.
    band = g.clip01(g("Mul", g("Mul", plain, g("Sub", 1.0, plain)), 12.0))
    A = g("Add", plain, g("Mul", g("Mul", g("Sub", guided, plain), band), detail))

    # 2. Edge controls -----------------------------------------------------------------------------------------
    A = g("Add", A, g("Mul", g("Sub", g.box(A, max(3, round(H * 0.0028)) | 1), A), soft))
    A = g.clip01(g("Div", g("Sub", A, lo), g("Sub", hi, lo)))

    # 3. True colour of soft pixels, solved small, detail from the full picture --------------------------------
    f = max(1, H // 540)
    if H % f or W % f:
        f = 1
    sh, sw = H // f, W // f
    im = g("AveragePool", img, kernel_shape=[f, f], strides=[f, f]) if f > 1 else img
    al = g("AveragePool", A, kernel_shape=[f, f], strides=[f, f]) if f > 1 else A
    ia = g("Sub", 1.0, al)
    F, B = im, im
    for frac in (0.083, 0.0056):
        k = max(3, int(sh * frac)) | 1
        lf = g("Div", g.box(g("Mul", F, al), k), g("Add", g.box(al, k), 1e-4))
        lb = g("Div", g.box(g("Mul", B, ia), k), g("Add", g.box(ia, k), 1e-4))
        if frac > 0.01:
            rest = g("Sub", g("Sub", im, g("Mul", al, lf)), g("Mul", ia, lb))
            F, B = g.clip01(g("Add", lf, g("Mul", al, rest))), lb
    if f > 1:
        lf, lb = g.resize(lf, H, W, 3), g.resize(lb, H, W, 3)
    IA = g("Sub", 1.0, A)
    rest = g("Sub", g("Sub", img, g("Mul", A, lf)), g("Mul", IA, lb))
    solved = g.clip01(g("Add", lf, g("Mul", A, rest)))
    # Weight 0 on fully opaque pixels: the presenter's own pixels pass through unchanged.
    keep = g.clip01(g("Mul", g("Sub", A, 0.97), 1 / 0.029))
    fg = g("Add", solved, g("Mul", g("Sub", img, solved), keep))

    # 4. Light and blend ---------------------------------------------------------------------------------------
    fg = g("Mul", g("Mul", fg, "gain"), g.resize("light", H, W, 3))
    if not alpha_output:
        fg = g("Sub", 1.0, g("Mul", g("Sub", 1.0, g.clip01(fg)), g("Sub", 1.0, g.resize("wrap", H, W, 3))))
        back = g("Mul", bg, g("Sub", 1.0, g.resize("shadow", H, W, 1)))
        out = g("Add", g("Mul", fg, A), g("Mul", back, IA))
    else:
        out = g("Concat", g.clip01(fg), A, axis=1)
    out = g("Floor", g("Add", g("Mul", g.clip01(out), 255.0), 0.5))
    out = g("Squeeze", g("Transpose", out, perm=[0, 2, 3, 1]), g.const([0], np.int64))
    g.named("Cast", "out", out, to=T.UINT8)

    vi = helper.make_tensor_value_info
    maps = [vi("light", T.FLOAT, [1, 3, MAP_H, MAP_W])]
    if not alpha_output:
        maps += [vi("shadow", T.FLOAT, [1, 1, MAP_H, MAP_W]), vi("wrap", T.FLOAT, [1, 3, MAP_H, MAP_W])]
        maps += [vi("bg", T.UINT8, [H, W, 3])]
    else:                                                 # the background is not part of a transparent export
        g.nodes = [n for n in g.nodes if "bg" not in n.input and bg not in n.output]
        _drop_unused(g, "out")
    graph = helper.make_graph(
        g.nodes, "printivo_render",
        [vi("frame", T.UINT8, [H, W, 3]), vi("alpha", T.UINT8, [h, w]), *maps,
         vi("gain", T.FLOAT, [1, 3, 1, 1]), vi("p", T.FLOAT, [4])],
        [vi("out", T.UINT8, [H, W, 4 if alpha_output else 3])], g.inits)
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=9)
    onnx.checker.check_model(model)
    return model.SerializeToString()


def _drop_unused(g: _G, output: str) -> None:
    needed, kept = {output}, []
    for node in reversed(g.nodes):
        if set(node.output) & needed:
            kept.append(node)
            needed |= set(node.input)
    g.nodes = kept[::-1]
    g.inits = [i for i in g.inits if i.name in needed]
