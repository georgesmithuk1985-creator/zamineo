// NV12 letterbox scaling, NV12 -> YUY2 packing and the idle picture.
#pragma once
#include <stdint.h>
#include <stddef.h>

namespace printivo {

struct Nv12Target {
    uint8_t* y;  ptrdiff_t yPitch;
    uint8_t* uv; ptrdiff_t uvPitch;
    int w, h;
};

// Growable scratch memory; contents are lost on growth.
class Scratch {
    void* p_ = nullptr;
    size_t cap_ = 0;
public:
    Scratch() = default;
    Scratch(const Scratch&) = delete;
    Scratch& operator=(const Scratch&) = delete;
    ~Scratch() { Free(); }
    void Free();
    void* Get(size_t bytes);      // nullptr when out of memory
};

class Scaler {
    Scratch tables_, rows_, half_[2];
    bool Plane(const uint8_t* src, int sw, int sh, int srcPitch, int ch,
               uint8_t* dst, ptrdiff_t dstPitch, int dw, int dh);
public:
    void Free();
    // Fits the source (tight NV12) into the target, centred, black bars around it.
    bool Render(const uint8_t* src, int sw, int sh, const Nv12Target& t);
};

// Where a picture of sw x sh lands inside dw x dh (all values even).
struct FitRect { int x, y, w, h; };
FitRect Fit(int sw, int sh, int dw, int dh);

void PackYuy2(const uint8_t* nv12, int w, int h, uint8_t* dst, ptrdiff_t dstPitch);

// Dark navy gradient with a centred ring and aperture blades.
void DrawPlaceholder(const Nv12Target& t);

} // namespace printivo
