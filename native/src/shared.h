// Contract between ZamineoVCam.dll (reader, inside the Windows camera services)
// and ZamineoCamera.exe (writer, normal user): CLSID and shared-memory layout.
#pragma once
#include <windows.h>
#include <stdint.h>

// {D6BCD9B2-8F3C-47D0-B25B-FF4BAE5C606B}  Never change: it is in the registry of installed machines.
static const GUID CLSID_ZamineoVCam =
    {0xd6bcd9b2, 0x8f3c, 0x47d0, {0xb2, 0x5b, 0xff, 0x4b, 0xae, 0x5c, 0x60, 0x6b}};
#define PRINTIVO_CLSID_STRING L"{D6BCD9B2-8F3C-47D0-B25B-FF4BAE5C606B}"

// {CD9CDF36-5E4A-425B-A298-A98298B9CB66}  Activation attribute (UINT32). 1 = use the
// "Local\" section. Only the self test sets it, so a test never reaches the real camera.
static const GUID PRINTIVO_ATTR_LOCAL_SECTION =
    {0xcd9cdf36, 0x5e4a, 0x425b, {0xa2, 0x98, 0xa9, 0x82, 0x98, 0xb9, 0xcb, 0x66}};

#define PRINTIVO_SECTION_GLOBAL L"Global\\PrintivoStudioVCam"
#define PRINTIVO_SECTION_LOCAL  L"Local\\PrintivoStudioVCam"

namespace printivo {

constexpr uint32_t kShmMagic   = 0x4D435650;   // 'PVCM'
constexpr uint32_t kShmVersion = 1;
constexpr uint32_t kSlots      = 3;
constexpr uint32_t kMinDim     = 16;
constexpr uint32_t kMaxDim     = 4096;
constexpr uint32_t kSlotBytes  = 3840u * 2160u * 3u / 2u;                 // largest frame
constexpr uint32_t kSlotStride = (kSlotBytes + 65535u) & ~65535u;
constexpr uint32_t kHeaderSize = 65536;
constexpr SIZE_T   kShmSize    = kHeaderSize + SIZE_T(kSlots) * kSlotStride;
constexpr uint32_t kStaleMs    = 1500;         // older than this: placeholder picture

// Frame size rule used by both sides. NV12 needs even dimensions.
inline bool ValidFrame(uint32_t w, uint32_t h) {
    return w >= kMinDim && h >= kMinDim && w <= kMaxDim && h <= kMaxDim && !(w & 1) && !(h & 1) &&
           uint64_t(w) * h * 3 / 2 <= kSlotBytes;
}
inline uint32_t FrameBytes(uint32_t w, uint32_t h) { return w * h * 3 / 2; }

struct ShmSlot {
    volatile LONG64 seq;          // seqlock: odd while the writer is inside the slot
    volatile uint32_t width;
    volatile uint32_t height;
    volatile LONG64 frameNo;
    uint8_t pad[40];
};
static_assert(sizeof(ShmSlot) == 64, "slot layout");

// All-zero memory is a valid "no frame yet" state, so creation needs no locking.
struct ShmHeader {
    volatile LONG magic;          // written last by the DLL
    uint32_t version;
    uint32_t slots;
    uint32_t slotStride;
    uint8_t pad0[48];
    // --- written by the helper
    volatile LONG64 writerTick;   // GetTickCount64 of the last published frame, 0 = never
    volatile LONG64 frameNo;      // counts published frames
    volatile LONG latest;         // slot index + 1 of the newest complete frame, 0 = none
    uint8_t pad1[44];
    // --- written by the DLL
    volatile LONG64 consumerTick; // GetTickCount64 of the last frame delivered to an app
    volatile LONG consumerWidth;
    volatile LONG consumerHeight;
    volatile LONG consumerFps;
    uint8_t pad2[44];
    ShmSlot slot[kSlots];
};
static_assert(offsetof(ShmHeader, writerTick) == 64 && offsetof(ShmHeader, consumerTick) == 128 &&
              offsetof(ShmHeader, slot) == 192, "header layout");

inline uint8_t* SlotData(ShmHeader* h, uint32_t i) {
    return reinterpret_cast<uint8_t*>(h) + kHeaderSize + SIZE_T(i) * kSlotStride;
}

// Age in ms of a tick from the other process; garbage or "never" counts as very old.
inline bool TickFresh(LONG64 tick, uint32_t maxAgeMs) {
    if (tick == 0) return false;
    // Unsigned, so that no value can overflow; a tick slightly in the future is fine.
    return GetTickCount64() - ULONGLONG(tick) + maxAgeMs <= 2ull * maxAgeMs;
}

} // namespace printivo
