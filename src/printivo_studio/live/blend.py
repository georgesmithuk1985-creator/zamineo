"""Presenter + studio in one pass on the graphics card. Camera pictures and results are NV12, the format that cameras, video
encoders, the preview and the virtual camera share, so nothing is converted twice.

The formulas are the ones of render_cl.py (true colour of soft pixels, light wrap, shadow, gain). Left out for speed: the guided
edge in full size and the relighting."""
from __future__ import annotations

import cv2
import numpy as np

from ..pipeline.render_cl import pick_device
from ..pipeline.render_graph import MAP_H, MAP_W
from ..pipeline.renderer import Look, Studio, presenter_gain, soft_shadow

SW, SH = 256, 144                       # size in which the colours of presenter and room are separated
SOURCE = """
__constant sampler_t LIN = CLK_NORMALIZED_COORDS_TRUE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_LINEAR;
__constant sampler_t DOT = CLK_NORMALIZED_COORDS_FALSE | CLK_ADDRESS_CLAMP_TO_EDGE | CLK_FILTER_NEAREST;

/* cam: scale y, offset y, scale uv, unused.  mat: rv, gu, gv, bu */
float3 camera(read_only image2d_t Y, read_only image2d_t UV, float2 at, float4 cam, float4 mat) {
    float y = read_imagef(Y, LIN, at).x * cam.x - cam.y;
    float2 c = (read_imagef(UV, LIN, at).xy - 128.0f / 255.0f) * cam.z;
    return clamp((float3)(y + mat.x * c.y, y - mat.y * c.x - mat.z * c.y, y + mat.w * c.x), 0.0f, 1.0f);
}

/* the picture for the network. crop: x, y, width, height of the used part of the camera picture (may reach outside: black) */
__kernel void small(read_only image2d_t Y, read_only image2d_t UV, __global uchar *out, float4 crop, float4 cam, float4 mat, int flip) {
    int x = get_global_id(0), y = get_global_id(1), w = get_global_size(0), h = get_global_size(1);
    float2 u = (float2)((x + 0.5f) / w, (y + 0.5f) / h);
    if (flip) u.x = 1.0f - u.x;
    u = crop.xy + u * crop.zw;
    float3 c = (u.x < 0 || u.x > 1 || u.y < 0 || u.y > 1) ? (float3)(0) : camera(Y, UV, u, cam, mat);
    vstore3(convert_uchar3_sat_rte(c * 255.0f), y * w + x, out);
}

/* colour (rgb) and matte (w) in a small size, every point is the mean of a block of the network picture */
__kernel void shrink(__global const uchar *rgb, read_only image2d_t matte, __global float4 *im) {
    int x = get_global_id(0), y = get_global_id(1), bx = NW / SW, by = NH / SH, x0 = x * NW / SW, y0 = y * NH / SH;
    float4 s = 0;
    for (int j = 0; j < by; j++) for (int i = 0; i < bx; i++)
        s += (float4)(convert_float3(vload3((y0 + j) * NW + x0 + i, rgb)) * (1.0f / 255.0f), clamp(read_imagef(matte, DOT, (int2)(x0 + i, y0 + j)).x, 0.0f, 1.0f));
    im[y * SW + x] = s / (float)(bx * by);
}
/* smooth colour fields of the presenter (f) and of the room (b): multi-scale blur fusion as in render_cl.py */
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
    if (!last) lf = clamp(lf + im[k].w * (im[k].xyz - im[k].w * lf - (1.0f - im[k].w) * lb), 0.0f, 1.0f);
    of[k] = (float4)(lf, 1.0f);
    ob[k] = (float4)(lb, 1.0f);
}

/* place: scale and offset of the presenter.  edge: lower and upper limit of the matte */
float3 finished(int x, int y, read_only image2d_t Y, read_only image2d_t UV, read_only image2d_t matte, read_only image2d_t studio,
                read_only image2d_t F, read_only image2d_t B, read_only image2d_t M, float4 crop, float4 cam, float4 mat, float4 place, float4 gain, int flip) {
    float2 p = (float2)((x + 0.5f) / W, (y + 0.5f) / H), q = (p - place.yz) / place.x;
    float4 m = read_imagef(M, LIN, p);
    float3 back = read_imagef(studio, DOT, (int2)(x, y)).xyz * (1.0f - m.w);
    if (q.x <= 0 || q.x >= 1 || q.y <= 0 || q.y >= 1) return back;
    float2 u = q;
    if (flip) u.x = 1.0f - u.x;
    u = crop.xy + u * crop.zw;
    if (u.x < 0 || u.x > 1 || u.y < 0 || u.y > 1) return back;
    float A = clamp(read_imagef(matte, LIN, q).x * place.w + gain.w, 0.0f, 1.0f);
    if (A <= 0.004f) return back;
    float3 img = camera(Y, UV, u, cam, mat), fg = img;
    if (A < 0.999f) {
        float3 lf = read_imagef(F, LIN, q).xyz, lb = read_imagef(B, LIN, q).xyz;
        float3 solved = clamp(lf + A * (img - A * lf - (1.0f - A) * lb), 0.0f, 1.0f);
        fg = mix(solved, img, clamp((A - 0.97f) * (1.0f / 0.029f), 0.0f, 1.0f));
    }
    fg = clamp(fg * gain.xyz, 0.0f, 1.0f);
    fg = 1.0f - (1.0f - fg) * (1.0f - m.xyz);
    return fg * A + back * (1.0f - A);
}

__kernel void blend(read_only image2d_t Y, read_only image2d_t UV, read_only image2d_t matte, read_only image2d_t studio, read_only image2d_t F,
                    read_only image2d_t B, read_only image2d_t M, __global uchar *out, float4 crop, float4 cam, float4 mat, float4 place, float4 gain, int flip) {
    int x = get_global_id(0) * 2, y = get_global_id(1) * 2;
    float3 s = 0;
    for (int j = 0; j < 2; j++) for (int i = 0; i < 2; i++) {
        float3 c = finished(x + i, y + j, Y, UV, matte, studio, F, B, M, crop, cam, mat, place, gain, flip);
        s += c;
        out[(y + j) * W + x + i] = convert_uchar_sat_rte(16.0f + 219.0f * dot(c, (float3)(0.2126f, 0.7152f, 0.0722f)));
    }
    s *= 0.25f;
    float l = dot(s, (float3)(0.2126f, 0.7152f, 0.0722f));
    int at = W * H + (y / 2) * W + x;
    out[at] = convert_uchar_sat_rte(128.0f + 224.0f * (s.z - l) / 1.8556f);
    out[at + 1] = convert_uchar_sat_rte(128.0f + 224.0f * (s.x - l) / 1.5748f);
}
"""


class NoGraphics(RuntimeError):
    """The computer has no graphics card that can do this in time."""


def cover(width: int, height: int) -> tuple[float, float, float, float]:
    """The part of the camera picture that fills a 16:9 canvas. An upright phone picture is shown whole, standing on the lower edge."""
    k = (width / height) / (16 / 9)
    if width / height < 1.2:
        return (0.5 - 0.5 / k, 0.0, 1 / k, 1.0)
    return ((1 - 1 / k) / 2, 0.0, 1 / k, 1.0) if k > 1 else (0.0, (1 - k) / 2, 1.0, k)


class Shot:
    """One camera picture on the graphics card."""
    size = y = uv = None


class LiveBlend:
    """`camera` and `finish` may run in two threads: while one picture is put together, the matte of the next one is made."""

    def __init__(self, width: int, height: int, net: tuple[int, int], device=None):
        import pyopencl as cl
        device = device or pick_device()
        if device is None or not device.image_support:
            raise NoGraphics("no graphics card with OpenCL")
        self.cl, self.W, self.H, self.net = cl, width, height, net
        self.ctx = cl.Context([device])
        self.q, self.q_camera = cl.CommandQueue(self.ctx), cl.CommandQueue(self.ctx)
        program = cl.Program(self.ctx, SOURCE).build([f"-D{k}={v}" for k, v in dict(W=width, H=height, NW=net[0], NH=net[1], SW=SW, SH=SH).items()] + ["-cl-fast-relaxed-math"])
        self.k = {n: cl.Kernel(program, n) for n in ("small", "shrink", "blur_h", "blur_v", "blend")}
        o, t = cl.channel_order, cl.channel_type
        self._types = {"y": (o.R, t.UNORM_INT8), "uv": (o.RG, t.UNORM_INT8), "matte": (o.R, t.HALF_FLOAT), "studio": (o.RGBA, t.UNORM_INT8), "field": (o.RGBA, t.FLOAT)}
        self.matte, self.studio = self._image("matte", *net), self._image("studio", width, height)
        self.f, self.b, self.maps = self._image("field", SW, SH), self._image("field", SW, SH), self._image("field", MAP_W, MAP_H)
        self.shots, self.turn = [Shot() for _ in range(4)], 0
        for shot in self.shots:
            shot.rgb = cl.Buffer(self.ctx, cl.mem_flags.READ_WRITE | cl.mem_flags.ALLOC_HOST_PTR, net[0] * net[1] * 3)
        self.im, self.hf, self.hb, self.vf, self.vb = (cl.Buffer(self.ctx, cl.mem_flags.READ_WRITE | cl.mem_flags.ALLOC_HOST_PTR, SW * SH * 16) for _ in range(5))
        self.out = cl.Buffer(self.ctx, cl.mem_flags.WRITE_ONLY | cl.mem_flags.ALLOC_HOST_PTR, width * height * 3 // 2)
        self.presenter: np.ndarray | None = None                       # colour of the presenter, follows slowly
        self.flip, self.count = False, 0

    def _image(self, kind: str, w: int, h: int):
        cl = self.cl
        return cl.create_image(self.ctx, cl.mem_flags.READ_ONLY, cl.ImageFormat(*self._types[kind]), shape=(w, h))

    def _send(self, image, data: np.ndarray, w: int, h: int, q=None) -> None:
        self.cl.enqueue_copy(q or self.q, image, np.ascontiguousarray(data), origin=(0, 0), region=(w, h), is_blocking=True)

    def set_studio(self, rgb: np.ndarray) -> None:
        self._send(self.studio, cv2.cvtColor(rgb, cv2.COLOR_RGB2RGBA), self.W, self.H)

    def camera(self, nv12: np.ndarray, full_range: bool = False, bt709: bool = False) -> tuple[Shot, np.ndarray]:
        """Takes the next camera picture. Returns it for `finish`, and as RGB in the size of the network."""
        cl, q, w, h = self.cl, self.q_camera, nv12.shape[1], nv12.shape[0] * 2 // 3
        shot = self.shots[self.turn]
        self.turn = (self.turn + 1) % len(self.shots)
        if shot.size != (w, h):
            shot.size, shot.y, shot.uv = (w, h), self._image("y", w, h), self._image("uv", w // 2, h // 2)
        self._send(shot.y, nv12[:h], w, h, q)
        self._send(shot.uv, nv12[h:], w // 2, h // 2, q)
        kr, kb = (0.2126, 0.0722) if bt709 else (0.299, 0.114)
        kg = 1 - kr - kb
        cam = np.float32([1, 0, 1, 0]) if full_range else np.float32([255 / 219, 16 / 219, 255 / 224, 0])
        mat = np.float32([2 * (1 - kr), 2 * (1 - kb) * kb / kg, 2 * (1 - kr) * kr / kg, 2 * (1 - kb)])
        shot.how = (np.float32(cover(w, h)), cam, mat)
        shot.flip = np.int32(self.flip)
        self.k["small"](q, self.net, None, shot.y, shot.uv, shot.rgb, *shot.how, shot.flip)
        out = np.empty((self.net[1], self.net[0], 3), np.uint8)
        cl.enqueue_copy(q, out, shot.rgb, is_blocking=True)
        return shot, out

    def _follow(self, small: np.ndarray) -> None:
        w = small[..., 3] > 0.95
        if w.sum() > 300:
            now = np.median(small[..., :3][w], axis=0)
            self.presenter = now if self.presenter is None else self.presenter + 0.06 * (now - self.presenter)

    def _separate(self, shot: Shot) -> np.ndarray:
        """Colour fields of presenter and room, on the graphics card. Returns the small picture (rgb) with its matte (w)."""
        go = lambda name, *args: self.k[name](self.q, (SW, SH), None, *args)
        wide, near = np.int32((max(3, int(SH * 0.083)) | 1) // 2), np.int32(1)
        go("shrink", shot.rgb, self.matte, self.im)
        go("blur_h", self.im, self.im, self.im, self.hf, self.hb, wide)
        go("blur_v", self.hf, self.hb, self.im, self.vf, self.vb, wide, np.int32(0))
        go("blur_h", self.im, self.vf, self.vb, self.hf, self.hb, near)
        go("blur_v", self.hf, self.hb, self.im, self.vf, self.vb, near, np.int32(1))
        for image, data in ((self.f, self.vf), (self.b, self.vb)):
            self.cl.enqueue_copy(self.q, image, data, offset=0, origin=(0, 0), region=(SW, SH))
        out = np.empty((SH, SW, 4), np.float32)
        self.cl.enqueue_copy(self.q, out, self.im, is_blocking=True)
        return out

    def finish(self, shot: Shot, matte: np.ndarray, look: Look, studio: Studio) -> np.ndarray:
        """The finished picture as NV12 (BT.709, limited range)."""
        self._send(self.matte, matte if matte.dtype == np.float16 else matte.astype(np.float16), *self.net)
        both = self._separate(shot)
        small = cv2.resize(both[..., 3], (MAP_W, MAP_H), interpolation=cv2.INTER_LINEAR)
        self.count += 1
        if self.count % 15 == 1 or self.presenter is None:
            self._follow(both)
        s, ox, oy = look.fg_scale, 0.5 - look.fg_scale / 2 + look.fg_x, 1 - look.fg_scale + look.fg_y
        if s != 1 or look.fg_x or look.fg_y:
            small = cv2.warpAffine(small, np.float32([[s, 0, MAP_W * ox], [0, s, MAP_H * oy]]), (MAP_W, MAP_H))
        maps = np.zeros((MAP_H, MAP_W, 4), np.float32)
        if look.light_wrap > 0:
            maps[..., :3] = studio.wrap * (np.clip(cv2.GaussianBlur(1 - small, (0, 0), 1.1), 0, 1)[..., None] * look.light_wrap)
        if look.shadow > 0:
            maps[..., 3] = soft_shadow(small, look)
        shift = look.edge_shift * 0.6
        lo, hi = max(0.0, -shift), 1 - max(0.0, shift)
        place = np.float32([s, ox, oy, 1 / (hi - lo)])
        gain = np.float32([*presenter_gain(look, self.presenter, studio), -lo / (hi - lo)])
        self._send(self.maps, maps, MAP_W, MAP_H)
        self.k["blend"](self.q, (self.W // 2, self.H // 2), None, shot.y, shot.uv, self.matte, self.studio, self.f, self.b, self.maps, self.out,
                     *shot.how, place, gain, shot.flip)
        out = np.empty((self.H * 3 // 2, self.W), np.uint8)
        self.cl.enqueue_copy(self.q, out, self.out, is_blocking=True)
        return out
