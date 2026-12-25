#include "picture.h"
#include <emmintrin.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <tmmintrin.h>

namespace printivo {

void Scratch::Free() {
    _mm_free(p_);
    p_ = nullptr;
    cap_ = 0;
}
void* Scratch::Get(size_t bytes) {
    if (bytes > cap_) {
        Free();
        p_ = _mm_malloc(bytes, 64);
        if (p_) cap_ = bytes;
    }
    return p_;
}

void Scaler::Free() {
    tables_.Free();
    rows_.Free();
    half_[0].Free();
    half_[1].Free();
}

FitRect Fit(int sw, int sh, int dw, int dh) {
    FitRect r;
    if (int64_t(sw) * dh >= int64_t(sh) * dw) {
        r.w = dw;
        r.h = int((int64_t(sh) * dw + sw / 2) / sw) & ~1;
    } else {
        r.h = dh;
        r.w = int((int64_t(sw) * dh + sh / 2) / sh) & ~1;
    }
    if (r.w < 2) r.w = 2;
    if (r.h < 2) r.h = 2;
    if (r.w > dw) r.w = dw;
    if (r.h > dh) r.h = dh;
    r.x = ((dw - r.w) / 2) & ~1;
    r.y = ((dh - r.h) / 2) & ~1;
    return r;
}

// 2x2 box average. w and h are the source plane size in bytes / rows, both even
// (for ch == 2 the width is a multiple of 4).
static void Halve(const uint8_t* src, int w, int h, int pitch, int ch, uint8_t* dst, int dstPitch) {
    const __m128i ones = _mm_set1_epi8(1), two = _mm_set1_epi16(2);
    const __m128i pairUv = _mm_setr_epi8(0, 2, 1, 3, 4, 6, 5, 7, 8, 10, 9, 11, 12, 14, 13, 15);
    for (int y = 0; y < h / 2; y++) {
        const uint8_t* a = src + ptrdiff_t(2 * y) * pitch;
        const uint8_t* b = a + pitch;
        uint8_t* d = dst + ptrdiff_t(y) * dstPitch;
        int x = 0;
        for (; x + 16 <= w; x += 16) {
            __m128i va = _mm_loadu_si128(reinterpret_cast<const __m128i*>(a + x));
            __m128i vb = _mm_loadu_si128(reinterpret_cast<const __m128i*>(b + x));
            if (ch == 2) { va = _mm_shuffle_epi8(va, pairUv); vb = _mm_shuffle_epi8(vb, pairUv); }
            __m128i s = _mm_add_epi16(_mm_maddubs_epi16(va, ones), _mm_maddubs_epi16(vb, ones));
            s = _mm_srli_epi16(_mm_add_epi16(s, two), 2);
            _mm_storel_epi64(reinterpret_cast<__m128i*>(d + x / 2), _mm_packus_epi16(s, s));
        }
        for (; x < w; x += 2 * ch)
            for (int c = 0; c < ch; c++)
                d[x / 2 + c] = uint8_t((a[x + c] + a[x + ch + c] + b[x + c] + b[x + ch + c] + 2) >> 2);
    }
}

// Horizontal pass, 6-bit weights. A group makes 8 output bytes from one 16-byte load.
struct Group { int32_t base; uint8_t pick[16]; int8_t weight[16]; };

static void ScaleRow(const uint8_t* s, const Group* g, int groups, int16_t* out) {
    for (int i = 0; i < groups; i++, out += 8) {
        __m128i v = _mm_loadu_si128(reinterpret_cast<const __m128i*>(s + g[i].base));
        v = _mm_shuffle_epi8(v, _mm_loadu_si128(reinterpret_cast<const __m128i*>(g[i].pick)));
        v = _mm_maddubs_epi16(v, _mm_loadu_si128(reinterpret_cast<const __m128i*>(g[i].weight)));
        _mm_store_si128(reinterpret_cast<__m128i*>(out), v);
    }
}

// Fallback for sources whose size cannot be halved evenly and that shrink by more than 2.
static void ScaleRowSlow(const uint8_t* s, const int32_t* xofs, const int16_t* xf, int dw, int ch, int16_t* out) {
    for (int i = 0; i < dw; i++)
        for (int c = 0; c < ch; c++) {
            const uint8_t* p = s + xofs[i] * ch + c;
            out[i * ch + c] = int16_t(p[0] * (64 - xf[i]) + p[ch] * xf[i]);
        }
}

static void BlendRows(const int16_t* a, const int16_t* b, int f, int n, uint8_t* dst) {
    const __m128i w = _mm_set1_epi32((f << 16) | (128 - f)), half = _mm_set1_epi32(4096);
    int i = 0;
    for (; i + 8 <= n; i += 8) {
        __m128i va = _mm_loadu_si128(reinterpret_cast<const __m128i*>(a + i));
        __m128i vb = _mm_loadu_si128(reinterpret_cast<const __m128i*>(b + i));
        __m128i lo = _mm_madd_epi16(_mm_unpacklo_epi16(va, vb), w);
        __m128i hi = _mm_madd_epi16(_mm_unpackhi_epi16(va, vb), w);
        lo = _mm_srai_epi32(_mm_add_epi32(lo, half), 13);
        hi = _mm_srai_epi32(_mm_add_epi32(hi, half), 13);
        __m128i r = _mm_packs_epi32(lo, hi);
        _mm_storel_epi64(reinterpret_cast<__m128i*>(dst + i), _mm_packus_epi16(r, r));
    }
    for (; i < n; i++) dst[i] = uint8_t((a[i] * (128 - f) + b[i] * f + 4096) >> 13);
}

// Source position (and 7-bit fraction) of the centre of target sample i.
static void Position(int i, int srcN, int dstN, int* pos, int* frac) {
    int64_t p = ((int64_t(2 * i + 1) * srcN) << 15) / dstN - 32768;
    if (p < 0) p = 0;
    int x = int(p >> 16), f = int((p >> 9) & 127);
    if (x >= srcN - 1) { x = srcN - 2; f = 128; }
    *pos = x;
    *frac = f;
}

// Bilinear plane scaler, dimensions in samples, at least 2 in each direction.
bool Scaler::Plane(const uint8_t* src, int sw, int sh, int srcPitch, int ch,
                   uint8_t* dst, ptrdiff_t dstPitch, int dw, int dh) {
    const int per = 8 / ch, groups = (dw + per - 1) / per, rowBytes = sw * ch;
    Group* g = static_cast<Group*>(tables_.Get(size_t(groups) * sizeof(Group) + size_t(dw) * 6));
    size_t rowLen = (size_t(groups) * 8 + 31) & ~size_t(31);
    int16_t* rowMem = static_cast<int16_t*>(rows_.Get(rowLen * 2 * sizeof(int16_t)));
    if (!g || !rowMem || sw < 2 || sh < 2) return false;
    int32_t* xofs = reinterpret_cast<int32_t*>(g + groups);
    int16_t* xf = reinterpret_cast<int16_t*>(xofs + dw);
    for (int i = 0; i < dw; i++) {
        int f;
        Position(i, sw, dw, &xofs[i], &f);
        xf[i] = int16_t(f >> 1);
    }
    bool fast = rowBytes >= 16;
    for (int k = 0; k < groups && fast; k++) {
        int base = xofs[k * per] * ch;
        if (base > rowBytes - 16) base = rowBytes - 16;          // never read past the row
        g[k].base = base;
        for (int j = 0; j < 8; j++) {
            int i = k * per + j / ch;
            if (i >= dw) i = dw - 1;                             // padding after the last pixel
            int at = xofs[i] * ch + j % ch - base;
            if (at + ch > 15) { fast = false; break; }
            g[k].pick[2 * j] = uint8_t(at);
            g[k].pick[2 * j + 1] = uint8_t(at + ch);
            g[k].weight[2 * j] = int8_t(64 - xf[i]);
            g[k].weight[2 * j + 1] = int8_t(xf[i]);
        }
    }
    auto makeRow = [&](int y, int16_t* out) {
        const uint8_t* s = src + ptrdiff_t(y) * srcPitch;
        if (fast) ScaleRow(s, g, groups, out);
        else ScaleRowSlow(s, xofs, xf, dw, ch, out);
    };
    int16_t* row[2] = {rowMem, rowMem + rowLen};
    int have[2] = {-1, -1};
    for (int y = 0; y < dh; y++) {
        int y0, f;
        Position(y, sh, dh, &y0, &f);
        // Consecutive target rows share source rows: keep the last two scaled ones.
        if (have[1] == y0) {
            int16_t* r = row[0]; row[0] = row[1]; row[1] = r;
            have[0] = have[1];
            have[1] = -1;
        }
        if (have[0] != y0) { makeRow(y0, row[0]); have[0] = y0; }
        if (have[1] != y0 + 1) { makeRow(y0 + 1, row[1]); have[1] = y0 + 1; }
        BlendRows(row[0], row[1], f, dw * ch, dst + ptrdiff_t(y) * dstPitch);
    }
    return true;
}

static void FillRect(uint8_t* p, ptrdiff_t pitch, int w, int h, uint8_t v) {
    if (w <= 0) return;
    for (int y = 0; y < h; y++) memset(p + ptrdiff_t(y) * pitch, v, size_t(w));
}

bool Scaler::Render(const uint8_t* src, int sw, int sh, const Nv12Target& t) {
    FitRect r = Fit(sw, sh, t.w, t.h);
    // Black bars (only the area the picture does not cover).
    FillRect(t.y, t.yPitch, t.w, r.y, 16);
    FillRect(t.y + ptrdiff_t(r.y + r.h) * t.yPitch, t.yPitch, t.w, t.h - r.y - r.h, 16);
    FillRect(t.y + ptrdiff_t(r.y) * t.yPitch, t.yPitch, r.x, r.h, 16);
    FillRect(t.y + ptrdiff_t(r.y) * t.yPitch + r.x + r.w, t.yPitch, t.w - r.x - r.w, r.h, 16);
    int cy = r.y / 2, ch = r.h / 2;
    FillRect(t.uv, t.uvPitch, t.w, cy, 128);
    FillRect(t.uv + ptrdiff_t(cy + ch) * t.uvPitch, t.uvPitch, t.w, t.h / 2 - cy - ch, 128);
    FillRect(t.uv + ptrdiff_t(cy) * t.uvPitch, t.uvPitch, r.x, ch, 128);
    FillRect(t.uv + ptrdiff_t(cy) * t.uvPitch + r.x + r.w, t.uvPitch, t.w - r.x - r.w, ch, 128);

    uint8_t* dy = t.y + ptrdiff_t(r.y) * t.yPitch + r.x;
    uint8_t* duv = t.uv + ptrdiff_t(cy) * t.uvPitch + r.x;

    // Halve first while shrinking by 2x or more, so bilinear never skips source pixels.
    for (int pass = 0; sw >= 2 * r.w && sh >= 2 * r.h && !(sw & 3) && !(sh & 3) && sw >= 32 && sh >= 32; pass++) {
        uint8_t* d = static_cast<uint8_t*>(half_[pass & 1].Get(size_t(sw / 2) * (sh / 2) * 3 / 2));
        if (!d) return false;
        Halve(src, sw, sh, sw, 1, d, sw / 2);
        Halve(src + size_t(sw) * sh, sw, sh / 2, sw, 2, d + size_t(sw / 2) * (sh / 2), sw / 2);
        src = d;
        sw /= 2;
        sh /= 2;
    }
    const uint8_t* suv = src + size_t(sw) * sh;
    if (sw == r.w && sh == r.h) {
        for (int y = 0; y < sh; y++) memcpy(dy + ptrdiff_t(y) * t.yPitch, src + size_t(y) * sw, size_t(sw));
        for (int y = 0; y < sh / 2; y++) memcpy(duv + ptrdiff_t(y) * t.uvPitch, suv + size_t(y) * sw, size_t(sw));
        return true;
    }
    return Plane(src, sw, sh, sw, 1, dy, t.yPitch, r.w, r.h) &&
           Plane(suv, sw / 2, sh / 2, sw, 2, duv, t.uvPitch, r.w / 2, r.h / 2);
}

void PackYuy2(const uint8_t* nv12, int w, int h, uint8_t* dst, ptrdiff_t dstPitch) {
    const uint8_t* uvBase = nv12 + size_t(w) * h;
    for (int y = 0; y < h; y++) {
        const uint8_t* s = nv12 + size_t(y) * w;
        const uint8_t* c = uvBase + size_t(y / 2) * w;
        uint8_t* d = dst + ptrdiff_t(y) * dstPitch;
        int x = 0;
        for (; x + 16 <= w; x += 16) {
            __m128i l = _mm_loadu_si128(reinterpret_cast<const __m128i*>(s + x));
            __m128i u = _mm_loadu_si128(reinterpret_cast<const __m128i*>(c + x));
            _mm_storeu_si128(reinterpret_cast<__m128i*>(d + 2 * x), _mm_unpacklo_epi8(l, u));
            _mm_storeu_si128(reinterpret_cast<__m128i*>(d + 2 * x + 16), _mm_unpackhi_epi8(l, u));
        }
        for (; x < w; x++) { d[2 * x] = s[x]; d[2 * x + 1] = c[x]; }
    }
}

namespace {
struct Rgb { float r, g, b; };

inline float Clamp01(float v) { return v < 0 ? 0 : v > 1 ? 1 : v; }

float SegmentDistance(float px, float py, const float* s) {
    float dx = s[2] - s[0], dy = s[3] - s[1];
    float t = Clamp01(((px - s[0]) * dx + (py - s[1]) * dy) / (dx * dx + dy * dy));
    float ex = px - (s[0] + t * dx), ey = py - (s[1] + t * dy);
    return sqrtf(ex * ex + ey * ey);
}

struct Scene {
    float w, h, cx, cy, radius, ring, blade;
    float seg[6][4];
    Scene(int iw, int ih) {
        w = float(iw);
        h = float(ih);
        cx = w / 2;
        cy = h / 2;
        float m = w < h ? w : h;
        radius = m * 0.13f;
        ring = m * 0.0065f;      // half line widths
        blade = m * 0.0032f;
        // Aperture: each hexagon edge is extended until it meets the ring.
        float hex = radius * 0.5f;
        for (int i = 0; i < 6; i++) {
            static const float c[7] = {1, 0.5f, -0.5f, -1, -0.5f, 0.5f, 1};
            static const float s[7] = {0, 0.8660254f, 0.8660254f, 0, -0.8660254f, -0.8660254f, 0};
            float ax = c[i] * hex, ay = s[i] * hex, bx = c[i + 1] * hex, by = s[i + 1] * hex;
            float dx = (bx - ax) / hex, dy = (by - ay) / hex;       // unit: edge length == hex
            float b = ax * dx + ay * dy;
            float t = -b + sqrtf(b * b - (hex * hex - radius * radius));
            seg[i][0] = cx + ax;
            seg[i][1] = cy + ay;
            seg[i][2] = cx + ax + t * dx;
            seg[i][3] = cy + ay + t * dy;
        }
    }
    Rgb At(float x, float y) const {
        // #0f1220 at the top left to #1b2036 at the bottom right
        float t = Clamp01(0.75f * y / h + 0.25f * x / w);
        Rgb c = {15 + 12 * t, 18 + 14 * t, 32 + 22 * t};
        float dx = x - cx, dy = y - cy, limit = radius + ring + 2;
        if (dx < -limit || dx > limit || dy < -limit || dy > limit) return c;
        float r = sqrtf(dx * dx + dy * dy);
        float a = Clamp01(ring + 0.5f - fabsf(r - radius)) * 0.85f;
        if (r < radius) {
            float d = 1e9f;
            for (int i = 0; i < 6; i++) {
                float e = SegmentDistance(x, y, seg[i]);
                if (e < d) d = e;
            }
            float b = Clamp01(blade + 0.5f - d) * 0.6f;
            if (b > a) a = b;
        }
        c.r += (86 - c.r) * a;   // ring colour #56649c
        c.g += (100 - c.g) * a;
        c.b += (156 - c.b) * a;
        return c;
    }
};
} // namespace

void DrawPlaceholder(const Nv12Target& t) {
    Scene scene(t.w, t.h);
    // The gradient spans only about ten luma steps: ordered dither keeps it free of bands.
    static const uint8_t bayer[4][4] = {{0, 8, 2, 10}, {12, 4, 14, 6}, {3, 11, 1, 9}, {15, 7, 13, 5}};
    for (int y = 0; y < t.h; y++) {
        uint8_t* d = t.y + ptrdiff_t(y) * t.yPitch;
        for (int x = 0; x < t.w; x++) {
            Rgb c = scene.At(x + 0.5f, y + 0.5f);
            float l = 16 + (0.2126f * c.r + 0.7152f * c.g + 0.0722f * c.b) * (219.0f / 255);
            d[x] = uint8_t(int(l + (bayer[y & 3][x & 3] + 0.5f) / 16));
        }
    }
    for (int y = 0; y < t.h / 2; y++) {
        uint8_t* d = t.uv + ptrdiff_t(y) * t.uvPitch;
        for (int x = 0; x < t.w / 2; x++) {
            Rgb c = scene.At(2 * x + 1.0f, 2 * y + 1.0f);
            float l = 0.2126f * c.r + 0.7152f * c.g + 0.0722f * c.b, e = (bayer[y & 3][x & 3] + 0.5f) / 16;
            d[2 * x] = uint8_t(int(128 + (c.b - l) / 1.8556f * (224.0f / 255) + e));
            d[2 * x + 1] = uint8_t(int(128 + (c.r - l) / 1.5748f * (224.0f / 255) + e));
        }
    }
}

} // namespace printivo
