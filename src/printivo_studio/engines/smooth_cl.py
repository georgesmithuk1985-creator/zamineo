"""The arithmetic of EdgeFusion (common.py) as an OpenCL program. The motion search itself stays on the processor.

Same formulas and the same interpolation rules as OpenCV (positions in 1/32 pixel, cubic with -0.75), so both ways give the
same matte within rounding; tests/test_smooth_cl.py compares them."""
from __future__ import annotations

import numpy as np

SOURCE = """
#define AT(p, y, x) p[clamp((y), 0, H - 1) * W + clamp((x), 0, W - 1)]
inline int mirror(int i, int n) { return i < 0 ? -i : i >= n ? 2 * n - 2 - i : i; }

/* linear sample, zero outside, position rounded to 1/32 pixel like cv2.remap */
#define SAMPLE(TYPE, NAME, READ, SRC) \\
TYPE NAME(__global const SRC *p, float2 at) { \\
    int2 q = convert_int2_rte(at * 32.0f), i = q >> 5; float2 t = convert_float2(q & 31) / 32.0f; TYPE s = 0; \\
    for (int j = 0; j < 2; j++) for (int k = 0; k < 2; k++) { int y = i.y + j, x = i.x + k; \\
        if (y >= 0 && y < SH && x >= 0 && x < SW) s += (j ? t.y : 1 - t.y) * (k ? t.x : 1 - t.x) * READ(p[y * SW + x]); } \\
    return s; }
SAMPLE(float2, sample_flow, , float2)
SAMPLE(float, sample_gray, convert_float, uchar)

__kernel void trust(__global const float2 *back, __global const float2 *fwd, __global const uchar *gray, __global const uchar *old, __global float *out, float speed_unit) {
    int x = get_global_id(0), y = get_global_id(1), k = y * SW + x;
    float2 b = back[k], there = (float2)(x, y) + b, loop = b + sample_flow(fwd, there);
    float photo = (convert_float(gray[k]) - rint(sample_gray(old, there))) / 14.0f, v = length(b) * speed_unit;
    out[k] = exp(-dot(loop, loop) - photo * photo - v * v);
}
__kernel void soft_h(__global const float *in, __global float *out, __constant float *g) {
    int x = get_global_id(0), y = get_global_id(1); float s = 0;
    for (int i = -6; i <= 6; i++) s += g[i + 6] * in[y * SW + mirror(x + i, SW)];
    out[y * SW + x] = s;
}
__kernel void soft_v(__global const float *in, __global float *out, __constant float *g) {
    int x = get_global_id(0), y = get_global_id(1); float s = 0;
    for (int i = -6; i <= 6; i++) s += g[i + 6] * in[mirror(y + i, SH) * SW + x];
    out[y * SW + x] = s;
}
#define PLACE(x, out, in, i0, i1, t) \\
    float t = ((float)(x) + 0.5f) * ((float)(in) / (float)(out)) - 0.5f; int i0 = (int)floor(t); t -= i0; \\
    if (i0 < 0) { i0 = 0; t = 0; } if (i0 >= (in) - 1) { i0 = (in) - 1; t = 0; } int i1 = min(i0 + 1, (in) - 1);
#define LERP4(p) mix(mix(p[y0 * SW + x0], p[y0 * SW + x1], tx), mix(p[y1 * SW + x0], p[y1 * SW + x1], tx), ty)

inline float4 cubic(float t) {
    const float A = -0.75f; float a = t + 1, b = 1 - t;
    float w0 = ((A * a - 5 * A) * a + 8 * A) * a - 4 * A, w1 = ((A + 2) * t - (A + 3)) * t * t + 1, w2 = ((A + 2) * b - (A + 3)) * b * b + 1;
    return (float4)(w0, w1, w2, 1 - w0 - w1 - w2);
}
/* the earlier matte moved to where the presenter is now, and how much it differs */
__kernel void move(__global const float *now, __global const float *before, __global const float2 *back, __global float *moved, __global float *diff, float unit) {
    int x = get_global_id(0), y = get_global_id(1);
    PLACE(x, W, SW, x0, x1, tx) PLACE(y, H, SH, y0, y1, ty)
    int2 q = convert_int2_rte(((float2)(x, y) + LERP4(back) * unit) * 32.0f), i = q >> 5; float2 t = convert_float2(q & 31) / 32.0f;
    float4 cx = cubic(t.x), cy = cubic(t.y), r;
    float rows[4];
    for (int j = 0; j < 4; j++) {
        r = (float4)(AT(before, i.y + j - 1, i.x - 1), AT(before, i.y + j - 1, i.x), AT(before, i.y + j - 1, i.x + 1), AT(before, i.y + j - 1, i.x + 2));
        rows[j] = dot(r, cx);
    }
    float m = clamp(dot((float4)(rows[0], rows[1], rows[2], rows[3]), cy), 0.0f, 1.0f);
    moved[y * W + x] = m;
    diff[y * W + x] = fabs(now[y * W + x] - m);
}
__kernel void blend(__global const float *now, __global const float *moved, __global const float *diff, __global const float *trust, __global float *out, float strength, float change) {
    int x = get_global_id(0), y = get_global_id(1), k = y * W + x;
    PLACE(x, W, SW, x0, x1, tx) PLACE(y, H, SH, y0, y1, ty)
    float d = 0;
    for (int j = -1; j <= 1; j++) for (int i = -1; i <= 1; i++) d += diff[mirror(y + j, H) * W + mirror(x + i, W)];
    d /= 9.0f * change;
    float w = strength * LERP4(trust) * exp(-d * d);
    out[k] = now[k] * (1 - w) + moved[k] * w;
}
"""


class CLSmooth:
    """step() blends one matte with the earlier one. The earlier matte stays on the graphics card between pictures."""

    def __init__(self, width: int, height: int, small_width: int, small_height: int):
        from ..pipeline.render_cl import pick_device
        device = pick_device()
        if device is None:
            raise RuntimeError("no graphics card with OpenCL")
        import cv2
        import pyopencl as cl
        self.cl, self.full, self.small = cl, (width, height), (small_width, small_height)
        self.ctx = cl.Context([device])
        self.q = cl.CommandQueue(self.ctx)
        program = cl.Program(self.ctx, SOURCE).build([f"-D{k}={v}" for k, v in dict(W=width, H=height, SW=small_width, SH=small_height).items()])
        self.k = {n: cl.Kernel(program, n) for n in ("trust", "soft_h", "soft_v", "move", "blend")}
        rw, f, s = cl.mem_flags.READ_WRITE, width * height, small_width * small_height
        self.now, self.before, self.moved, self.diff = (cl.Buffer(self.ctx, rw, f * 4) for _ in range(4))
        self.back, self.fwd = (cl.Buffer(self.ctx, rw, s * 8) for _ in range(2))
        self.gray, self.old = (cl.Buffer(self.ctx, rw, s) for _ in range(2))
        self.t0, self.t1 = (cl.Buffer(self.ctx, rw, s * 4) for _ in range(2))
        self.g = cl.Buffer(self.ctx, cl.mem_flags.READ_ONLY | cl.mem_flags.COPY_HOST_PTR, hostbuf=cv2.getGaussianKernel(13, 1.5, cv2.CV_32F).ravel())
        self.held = None                                                 # the host copy of what `before` holds

    def step(self, alpha, earlier, gray, old, back, fwd, scale, speed, strength, change) -> np.ndarray:
        from .rvm import _GPU
        cl, q, f32 = self.cl, self.q, np.float32
        send = lambda b, a, t: cl.enqueue_copy(q, b, np.ascontiguousarray(a, t), is_blocking=True)
        with _GPU:                                                       # takes turns with the networks on the same card
            if self.held is not earlier:
                send(self.before, earlier, f32)
            for b, a, t in ((self.now, alpha, f32), (self.gray, gray, np.uint8), (self.old, old, np.uint8), (self.back, back, f32), (self.fwd, fwd, f32)):
                send(b, a, t)
            self.k["trust"](q, self.small, None, self.back, self.fwd, self.gray, self.old, self.t0, f32(1080 / self.full[1] / scale / speed))
            self.k["soft_h"](q, self.small, None, self.t0, self.t1, self.g)
            self.k["soft_v"](q, self.small, None, self.t1, self.t0, self.g)
            self.k["move"](q, self.full, None, self.now, self.before, self.back, self.moved, self.diff, f32(1 / scale))
            out = np.empty(alpha.shape, f32)
            self.k["blend"](q, self.full, None, self.now, self.moved, self.diff, self.t0, self.before, f32(strength), f32(change))
            cl.enqueue_copy(q, out, self.before, is_blocking=True)
        self.held = out
        return out
