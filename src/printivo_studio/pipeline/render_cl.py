"""The same picture building as render_graph.py, written as one OpenCL program: every pixel is finished in one go instead of
about 150 separate steps, so the graphics card spends its time on the picture and not on memory traffic.

`CLRender` has the same inputs, outputs and `run` method as the ONNX session, so the renderer can use either.
Graphics cards without OpenCL keep using the ONNX graph; tests/test_render_cl.py compares both pictures."""
from __future__ import annotations

import logging
import os

import numpy as np

from .render_graph import MAP_H, MAP_W

# pyopencl reads this once, when it is loaded, so it stands here and not in a function. Its folder of built programs has a lock file; a helper
# that is ended while it builds leaves the lock behind, and every later job would wait a minute and then draw without the graphics card.
os.environ["PYOPENCL_NO_CACHE"] = "1"

log = logging.getLogger("printivo.render")

SOURCE = """
#define READ3(p, i) (convert_float3(vload3((i), (p))) * (1.0f / 255.0f))
#define LUMA (float3)(0.299f, 0.587f, 0.114f)

/* position of an output pixel in a smaller picture (linear, pixel centres), like ONNX Resize half_pixel */
#define PLACE(x, out, in, i0, i1, t) \\
    float t = clamp(((float)(x) + 0.5f) * ((float)(in) / (float)(out)) - 0.5f, 0.0f, (float)((in) - 1)); \\
    int i0 = (int)t; int i1 = min(i0 + 1, (in) - 1); t -= (float)i0;
#define LERP4(get) mix(mix(get(y0, x0), get(y0, x1), tx), mix(get(y1, x0), get(y1, x1), tx), ty)

/* 1. brightness of the camera picture and matte in matte size */
__kernel void start(__global const uchar *frame, __global const uchar *alpha, __global float2 *out) {
    int x = get_global_id(0), y = get_global_id(1);
    float l;
#if AH == H
    l = dot(READ3(frame, y * W + x), LUMA);
#elif H % AH == 0 && W % AW == 0
    float3 s = 0;
    for (int j = 0; j < H / AH; j++) for (int i = 0; i < H / AH; i++) s += READ3(frame, (y * (H / AH) + j) * W + x * (H / AH) + i);
    l = dot(s / (float)((H / AH) * (H / AH)), LUMA);
#else
    PLACE(x, AW, W, x0, x1, tx) PLACE(y, AH, H, y0, y1, ty)
#define G(j, i) READ3(frame, (j) * W + (i))
    l = dot(LERP4(G), LUMA);
#undef G
#endif
    out[y * AW + x] = (float2)(l, alpha[y * AW + x] * (1.0f / 255.0f));
}

/* box means count real pixels only at the border */
__kernel void guide_h(__global const float2 *in, __global float4 *out) {
    int x = get_global_id(0), y = get_global_id(1), a = max(x - GR, 0), b = min(x + GR, AW - 1);
    float4 s = 0;
    for (int i = a; i <= b; i++) { float2 v = in[y * AW + i]; s += (float4)(v.x, v.y, v.x * v.y, v.x * v.x); }
    out[y * AW + x] = s / (float)(b - a + 1);
}
__kernel void guide_v(__global const float4 *in, __global float2 *out) {
    int x = get_global_id(0), y = get_global_id(1), a = max(y - GR, 0), b = min(y + GR, AH - 1);
    float4 s = 0;
    for (int j = a; j <= b; j++) s += in[j * AW + x];
    s /= (float)(b - a + 1);
    float k = (s.z - s.x * s.y) / (s.w - s.x * s.x + 4e-4f);
    out[y * AW + x] = (float2)(k, s.y - k * s.x);
}
__kernel void guide_h2(__global const float2 *in, __global float2 *out) {
    int x = get_global_id(0), y = get_global_id(1), a = max(x - GR, 0), b = min(x + GR, AW - 1);
    float2 s = 0;
    for (int i = a; i <= b; i++) s += in[y * AW + i];
    out[y * AW + x] = s / (float)(b - a + 1);
}
__kernel void guide_v2(__global const float2 *in, __global const float2 *la, __global float4 *out) {
    int x = get_global_id(0), y = get_global_id(1), a = max(y - GR, 0), b = min(y + GR, AH - 1);
    float2 s = 0;
    for (int j = a; j <= b; j++) s += in[j * AW + x];
    out[y * AW + x] = (float4)(s / (float)(b - a + 1), la[y * AW + x].y, 0.0f);
}

/* 1b. matte in full size: only the soft band follows the picture */
__kernel void matte(__global const uchar *frame, __global const float4 *ab, __global float *out, float detail) {
    int x = get_global_id(0), y = get_global_id(1);
    PLACE(x, W, AW, x0, x1, tx) PLACE(y, H, AH, y0, y1, ty)
#define G(j, i) ab[(j) * AW + (i)]
    float4 v = LERP4(G);
#undef G
    float g = clamp(v.x * dot(READ3(frame, y * W + x), LUMA) + v.y, 0.0f, 1.0f), p = v.z;
    out[y * W + x] = p + (g - p) * clamp(p * (1.0f - p) * 12.0f, 0.0f, 1.0f) * detail;
}

/* 2. edge controls */
__kernel void soft_h(__global const float *in, __global float *out) {
    int x = get_global_id(0), y = get_global_id(1), a = max(x - SR, 0), b = min(x + SR, W - 1);
    float s = 0;
    for (int i = a; i <= b; i++) s += in[y * W + i];
    out[y * W + x] = s / (float)(b - a + 1);
}
__kernel void soft_v(__global const float *in, __global const float *plain, __global float *out, float lo, float hi, float soft) {
    int x = get_global_id(0), y = get_global_id(1), a = max(y - SR, 0), b = min(y + SR, H - 1);
    float s = 0;
    for (int j = a; j <= b; j++) s += in[j * W + x];
    float p = plain[y * W + x], v = p + (s / (float)(b - a + 1) - p) * soft;
    out[y * W + x] = clamp((v - lo) / (hi - lo), 0.0f, 1.0f);
}

/* 3. true colour of soft pixels, solved in a small size */
__kernel void shrink(__global const uchar *frame, __global const float *A, __global float4 *im) {
    int x = get_global_id(0), y = get_global_id(1);
    float4 s = 0;
    for (int j = 0; j < F; j++) for (int i = 0; i < F; i++) {
        int k = (y * F + j) * W + x * F + i;
        s += (float4)(READ3(frame, k), A[k]);
    }
    im[y * SW + x] = s / (float)(F * F);
}
__kernel void blur_h(__global const float4 *im, __global const float4 *fg, __global const float4 *bg, __global float4 *of, __global float4 *ob, int r) {
    int x = get_global_id(0), y = get_global_id(1), a = max(x - r, 0), b = min(x + r, SW - 1);
    float4 s = 0, t = 0;
    for (int i = a; i <= b; i++) {
        int k = y * SW + i;
        float al = im[k].w;
        s += (float4)(fg[k].xyz, 1.0f) * al;
        t += (float4)(bg[k].xyz, 1.0f) * (1.0f - al);
    }
    float n = 1.0f / (float)(b - a + 1);
    of[y * SW + x] = s * n;
    ob[y * SW + x] = t * n;
}
__kernel void blur_v(__global const float4 *hf, __global const float4 *hb, __global const float4 *im, __global float4 *of, __global float4 *ob, int r, int last) {
    int x = get_global_id(0), y = get_global_id(1), a = max(y - r, 0), b = min(y + r, SH - 1), k = y * SW + x;
    float4 s = 0, t = 0;
    for (int j = a; j <= b; j++) { s += hf[j * SW + x]; t += hb[j * SW + x]; }
    float n = 1.0f / (float)(b - a + 1);
    s *= n; t *= n;
    float3 lf = s.xyz / (s.w + 1e-4f), lb = t.xyz / (t.w + 1e-4f);
    if (!last) {
        float al = im[k].w;
        float3 rest = im[k].xyz - al * lf - (1.0f - al) * lb;
        lf = clamp(lf + al * rest, 0.0f, 1.0f);
    }
    of[k] = (float4)(lf, 0.0f);
    ob[k] = (float4)(lb, 0.0f);
}

/* 4. light and blend. map: 7 floats per point = light rgb, wrap rgb, shadow */
__kernel void blend(__global const uchar *frame, __global const uchar *studio, __global const float *alpha, __global const float4 *sf,
                    __global const float4 *sb, __global const float8 *map, __global uchar *out, float4 gain) {
    int x = get_global_id(0), y = get_global_id(1), at = y * W + x;
    float A = alpha[at];
    float8 m;
    { PLACE(x, W, MW, x0, x1, tx) PLACE(y, H, MH, y0, y1, ty)
#define G(j, i) map[(j) * MW + (i)]
      m = LERP4(G);
#undef G
    }
#if !CLEAR
    float3 back = READ3(studio, at) * (1.0f - m.s6);
    if (A <= 0.0f) { vstore3(convert_uchar3(floor(clamp(back, 0.0f, 1.0f) * 255.0f + 0.5f)), at, out); return; }
#endif
    float3 img = READ3(frame, at), fg = img;
    float keep = clamp((A - 0.97f) * (1.0f / 0.029f), 0.0f, 1.0f);
#if !CLEAR
    if (keep < 1.0f)
#endif
    {
        PLACE(x, W, SW, x0, x1, tx) PLACE(y, H, SH, y0, y1, ty)
#define G(j, i) sf[(j) * SW + (i)].xyz
        float3 lf = LERP4(G);
#undef G
#define G(j, i) sb[(j) * SW + (i)].xyz
        float3 lb = LERP4(G);
#undef G
        float3 rest = img - A * lf - (1.0f - A) * lb, solved = clamp(lf + A * rest, 0.0f, 1.0f);
        fg = solved + (img - solved) * keep;
    }
    fg = clamp(fg * gain.xyz * m.s012, 0.0f, 1.0f);
#if CLEAR
    vstore4(convert_uchar4(floor(clamp((float4)(fg, A), 0.0f, 1.0f) * 255.0f + 0.5f)), at, out);
#else
    fg = 1.0f - (1.0f - fg) * (1.0f - m.s345);
    vstore3(convert_uchar3(floor(clamp(fg * A + back * (1.0f - A), 0.0f, 1.0f) * 255.0f + 0.5f)), at, out);
#endif
}
"""


def pick_device():
    """The strongest real graphics card, or None. PRINTIVO_NO_OPENCL=1 switches this way of drawing off."""
    if os.environ.get("PRINTIVO_NO_OPENCL"):
        return None
    try:
        import pyopencl as cl
        found = [d for p in cl.get_platforms() for d in p.get_devices(cl.device_type.GPU)]
    except Exception as exc:                                             # no driver with OpenCL, or no package
        log.info("OpenCL is not available: %s", exc)
        return None
    return max(found, key=lambda d: (not d.host_unified_memory, d.max_compute_units * d.max_clock_frequency), default=None)


class CLRender:
    def __init__(self, width: int, height: int, alpha_width: int, alpha_height: int, alpha_output: bool = False, device=None):
        import pyopencl as cl
        self.cl, self.device = cl, device or pick_device()
        if self.device is None:
            raise RuntimeError("no graphics card with OpenCL")
        self.W, self.H, self.w, self.h, self.clear = width, height, alpha_width, alpha_height, alpha_output
        f = max(1, height // 540)
        if height % f or width % f:
            f = 1
        self.sw, self.sh = width // f, height // f
        self.radii = [(max(3, int(self.sh * k)) | 1) // 2 for k in (0.083, 0.0056)]
        flags = dict(W=width, H=height, AW=alpha_width, AH=alpha_height, SW=self.sw, SH=self.sh, F=f, MW=MAP_W, MH=MAP_H, CLEAR=int(alpha_output),
                     GR=(max(3, round(alpha_height * 0.0065)) | 1) // 2, SR=(max(3, round(height * 0.0028)) | 1) // 2)
        self.ctx = cl.Context([self.device])
        self.q = cl.CommandQueue(self.ctx)
        program = cl.Program(self.ctx, SOURCE).build([f"-D{k}={v}" for k, v in flags.items()])
        self.k = {n: cl.Kernel(program, n) for n in ("start", "guide_h", "guide_v", "guide_h2", "guide_v2", "matte", "soft_h", "soft_v", "shrink", "blur_h", "blur_v", "blend")}
        full, small, tiny = width * height, alpha_width * alpha_height, self.sw * self.sh
        rw, ro, wo = cl.mem_flags.READ_WRITE, cl.mem_flags.READ_ONLY, cl.mem_flags.WRITE_ONLY
        buf = lambda flag, size: cl.Buffer(self.ctx, flag, size)
        self.frame, self.bg, self.alpha, self.map = buf(ro, full * 3), buf(ro, 4 if alpha_output else full * 3), buf(ro, small), buf(ro, MAP_W * MAP_H * 32)
        self.la, self.g4, self.ab, self.ab2, self.abp = buf(rw, small * 8), buf(rw, small * 16), buf(rw, small * 8), buf(rw, small * 8), buf(rw, small * 16)
        self.m0, self.m1, self.A = buf(rw, full * 4), buf(rw, full * 4), buf(rw, full * 4)
        self.im, self.hf, self.hb, self.vf, self.vb = (buf(rw, tiny * 16) for _ in range(5))
        self.out = buf(wo, full * (4 if alpha_output else 3))
        self._bg = None
        blank = lambda c: np.zeros((1, c, MAP_H, MAP_W), np.float32)     # one empty picture: a driver that fails, fails here and not in a long job
        self.run(None, dict(frame=np.zeros((height, width, 3), np.uint8), alpha=np.zeros((alpha_height, alpha_width), np.uint8), bg=np.zeros((height, width, 3), np.uint8),
                            light=blank(3), wrap=blank(3), shadow=blank(1), gain=np.ones(3, np.float32), p=np.float32([0, 1, 0, 0])))
        self._bg = None

    def get_providers(self) -> list[str]:
        return ["OpenCL"]

    def _go(self, name: str, size: tuple[int, int], *args) -> None:
        self.k[name](self.q, size, None, *args)

    def run(self, _outputs, feed: dict) -> list[np.ndarray]:
        from ..engines.rvm import _GPU
        with _GPU:                                                       # takes turns with the networks on the same card
            return self._run(feed)

    def _run(self, feed: dict) -> list[np.ndarray]:
        cl, f32 = self.cl, np.float32
        send = lambda b, a: cl.enqueue_copy(self.q, b, np.ascontiguousarray(a), is_blocking=True)
        lo, hi, soft, detail = (f32(v) for v in feed["p"])
        full, small, tiny = (self.W, self.H), (self.w, self.h), (self.sw, self.sh)
        maps = np.zeros((MAP_H, MAP_W, 8), f32)
        maps[..., :3] = feed["light"][0].transpose(1, 2, 0)
        if not self.clear:
            maps[..., 3:6], maps[..., 6] = feed["wrap"][0].transpose(1, 2, 0), feed["shadow"][0, 0]
            if feed["bg"] is not self._bg:                               # a still studio is sent to the card only once
                send(self.bg, feed["bg"])
                self._bg = feed["bg"]
        send(self.frame, feed["frame"])
        send(self.alpha, feed["alpha"])
        send(self.map, maps)
        self._go("start", small, self.frame, self.alpha, self.la)
        self._go("guide_h", small, self.la, self.g4)
        self._go("guide_v", small, self.g4, self.ab)
        self._go("guide_h2", small, self.ab, self.ab2)
        self._go("guide_v2", small, self.ab2, self.la, self.abp)
        self._go("matte", full, self.frame, self.abp, self.m0, detail)
        self._go("soft_h", full, self.m0, self.m1)
        self._go("soft_v", full, self.m1, self.m0, self.A, lo, hi, soft)
        self._go("shrink", tiny, self.frame, self.A, self.im)
        r1, r2 = self.radii
        self._go("blur_h", tiny, self.im, self.im, self.im, self.hf, self.hb, np.int32(r1))
        self._go("blur_v", tiny, self.hf, self.hb, self.im, self.vf, self.vb, np.int32(r1), np.int32(0))
        self._go("blur_h", tiny, self.im, self.vf, self.vb, self.hf, self.hb, np.int32(r2))
        self._go("blur_v", tiny, self.hf, self.hb, self.im, self.vf, self.vb, np.int32(r2), np.int32(1))
        gain = np.zeros(4, f32)
        gain[:3] = np.asarray(feed["gain"], f32).ravel()
        self._go("blend", full, self.frame, self.bg, self.A, self.vf, self.vb, self.map, self.out, gain)
        out = np.empty((self.H, self.W, 4 if self.clear else 3), np.uint8)
        cl.enqueue_copy(self.q, out, self.out, is_blocking=True)
        return [out]
