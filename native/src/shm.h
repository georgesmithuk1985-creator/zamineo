// Both ends of the shared frame memory.
#pragma once
#include "shared.h"
#include <sddl.h>
#include <stdlib.h>
#include <string.h>

namespace printivo {

inline ShmHeader* MapSection(HANDLE section) {
    // Asking for the full size makes this fail (instead of crashing later) on a smaller section.
    return static_cast<ShmHeader*>(MapViewOfFile(section, FILE_MAP_READ | FILE_MAP_WRITE, 0, 0, kShmSize));
}

// Reader side, used by the DLL. The memory is writable by the user's processes, so every
// value read from it is treated as hostile: copied once, range-checked, then used.
class ShmReader {
    HANDLE section_ = nullptr;
    ShmHeader* hdr_ = nullptr;
    uint8_t* buf_[2] = {};
    uint32_t cap_[2] = {};
    int cur_ = 0;
    uint32_t w_ = 0, h_ = 0;
    LONG64 seq_ = -1;
    LONG slot_ = 0;

public:
    ShmReader() = default;
    ShmReader(const ShmReader&) = delete;
    ShmReader& operator=(const ShmReader&) = delete;
    ~ShmReader() { Close(); }

    bool IsOpen() const { return hdr_ != nullptr; }
    ShmHeader* Header() const { return hdr_; }

    void Close() {
        if (hdr_) UnmapViewOfFile(hdr_);
        if (section_) CloseHandle(section_);
        hdr_ = nullptr;
        section_ = nullptr;
        for (int i = 0; i < 2; i++) { free(buf_[i]); buf_[i] = nullptr; cap_[i] = 0; }
        w_ = h_ = 0;
        seq_ = -1;
        slot_ = 0;
    }

    // Creates the section or opens the existing one. Failure is not fatal for the camera:
    // it then shows the placeholder.
    bool Open(bool local) {
        if (hdr_) return true;
        const wchar_t* name = local ? PRINTIVO_SECTION_LOCAL : PRINTIVO_SECTION_GLOBAL;
        // Full access: SYSTEM, LOCAL SERVICE (the two camera services), administrators.
        // Interactive users: query + map read/write only. Medium integrity label, so
        // sandboxed (low integrity) processes cannot write into the camera.
        SECURITY_ATTRIBUTES sa = {sizeof(sa), nullptr, FALSE};
        PSECURITY_DESCRIPTOR sd = nullptr;
        if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(
                L"D:P(A;;GA;;;SY)(A;;GA;;;LS)(A;;GA;;;BA)(A;;0x7;;;IU)S:(ML;;NW;;;ME)",
                SDDL_REVISION_1, &sd, nullptr))
            return false;
        sa.lpSecurityDescriptor = sd;
        HANDLE s = CreateFileMappingW(INVALID_HANDLE_VALUE, &sa, PAGE_READWRITE, 0, DWORD(kShmSize), name);
        if (!s) s = OpenFileMappingW(FILE_MAP_READ | FILE_MAP_WRITE, FALSE, name);
        LocalFree(sd);
        if (!s) return false;
        ShmHeader* h = MapSection(s);
        if (!h) { CloseHandle(s); return false; }
        if (h->magic != LONG(kShmMagic)) {
            h->version = kShmVersion;
            h->slots = kSlots;
            h->slotStride = kSlotStride;
            InterlockedExchange(&h->magic, LONG(kShmMagic));
        } else if (h->version != kShmVersion) {
            UnmapViewOfFile(h);
            CloseHandle(s);
            return false;
        }
        section_ = s;
        hdr_ = h;
        return true;
    }

    bool Live() const { return hdr_ && hdr_->latest != 0 && TickFresh(hdr_->writerTick, kStaleMs); }

    // True when a frame newer than the one returned last is waiting.
    bool HasNew() const {
        LONG l = hdr_ ? hdr_->latest : 0;
        if (l < 1 || l > LONG(kSlots)) return false;
        return l != slot_ || hdr_->slot[l - 1].seq != seq_;
    }

    // Returns the newest complete frame in private memory, or nullptr when there is none.
    const uint8_t* Latest(uint32_t* w, uint32_t* h) {
        if (!Live()) return nullptr;
        for (int attempt = 0; attempt < 4; attempt++) {
            LONG l = ReadAcquire(&hdr_->latest);
            if (l < 1 || l > LONG(kSlots)) break;
            const ShmSlot& s = hdr_->slot[l - 1];
            LONG64 q = ReadAcquire64(&s.seq);
            if (q & 1) { YieldProcessor(); continue; }
            if (l == slot_ && q == seq_) break;                 // already have it
            uint32_t fw = s.width, fh = s.height;
            if (!ValidFrame(fw, fh)) break;
            uint32_t need = FrameBytes(fw, fh);
            int back = cur_ ^ 1;
            if (cap_[back] < need) {
                uint8_t* p = static_cast<uint8_t*>(realloc(buf_[back], need));
                if (!p) break;
                buf_[back] = p;
                cap_[back] = need;
            }
            memcpy(buf_[back], SlotData(hdr_, l - 1), need);
            MemoryBarrier();
            if (ReadAcquire64(&s.seq) != q) continue;            // overwritten meanwhile
            cur_ = back;
            w_ = fw;
            h_ = fh;
            slot_ = l;
            seq_ = q;
            break;
        }
        if (!w_) return nullptr;
        *w = w_;
        *h = h_;
        return buf_[cur_];
    }

    void ReportConsumer(uint32_t w, uint32_t h, uint32_t fps) {
        if (!hdr_) return;
        hdr_->consumerWidth = LONG(w);
        hdr_->consumerHeight = LONG(h);
        hdr_->consumerFps = LONG(fps);
        InterlockedExchange64(&hdr_->consumerTick, LONG64(GetTickCount64()));
    }
};

// Writer side, used by the helper. Never creates the section.
class ShmWriter {
    HANDLE section_ = nullptr;
    ShmHeader* hdr_ = nullptr;
    uint32_t slot_ = 0;

public:
    ShmWriter() = default;
    ShmWriter(const ShmWriter&) = delete;
    ShmWriter& operator=(const ShmWriter&) = delete;
    ~ShmWriter() { Close(); }

    ShmHeader* Header() const { return hdr_; }
    void Close() {
        if (hdr_) UnmapViewOfFile(hdr_);
        if (section_) CloseHandle(section_);
        hdr_ = nullptr;
        section_ = nullptr;
    }
    bool Open(const wchar_t* name) {
        if (hdr_) return true;
        HANDLE s = OpenFileMappingW(FILE_MAP_READ | FILE_MAP_WRITE, FALSE, name);
        if (!s) return false;
        ShmHeader* h = MapSection(s);
        if (!h || ReadAcquire(&h->magic) != LONG(kShmMagic) || h->version != kShmVersion ||
            h->slots != kSlots || h->slotStride != kSlotStride) {
            if (h) UnmapViewOfFile(h);
            CloseHandle(s);
            return false;
        }
        section_ = s;
        hdr_ = h;
        return true;
    }
    // Reserves the slot after the newest one (= the oldest) and returns its memory. Leaving
    // it unfinished (pipe closed mid-frame) is harmless: readers never look at an odd slot.
    uint8_t* Begin(uint32_t w, uint32_t h) {
        if (!hdr_ || !ValidFrame(w, h)) return nullptr;
        LONG l = hdr_->latest;
        slot_ = (l < 1 || l > LONG(kSlots)) ? 0 : uint32_t(l) % kSlots;
        ShmSlot& s = hdr_->slot[slot_];
        InterlockedExchange64(&s.seq, (s.seq | 1) + 2);        // odd, and different from before
        s.width = w;
        s.height = h;
        return SlotData(hdr_, slot_);
    }
    void End() {
        ShmSlot& s = hdr_->slot[slot_];
        s.frameNo = hdr_->frameNo + 1;
        InterlockedExchange64(&s.seq, s.seq + 1);              // even = complete
        InterlockedExchange64(&hdr_->writerTick, LONG64(GetTickCount64()));
        InterlockedExchange(&hdr_->latest, LONG(slot_ + 1));
        InterlockedIncrement64(&hdr_->frameNo);
    }
};

} // namespace printivo
