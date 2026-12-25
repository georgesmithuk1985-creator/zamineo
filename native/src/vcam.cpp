// ZamineoVCam.dll: Media Foundation source behind the "Zamineo Camera" virtual camera.
//
// This code runs inside the Windows camera services (FrameServer as LOCAL SERVICE and
// FrameServerMonitor as SYSTEM). A crash or a hang here would also hit the real webcam, so:
// no exceptions, no STL, every pointer checked, bounded waits only.
//
// Locks. Source::lock_ > Stream::ctrl_ > Stream::produce_ > Stream::state_ (always taken in
// this order). References to foreign objects are dropped after the locks are released.
// The worker thread holds a reference to its Stream and one to this DLL, nothing else.
#include <initguid.h>
#include "mfextra.h"
#include "shared.h"
#include "shm.h"
#include "picture.h"
#include <new>
#include <olectl.h>

using namespace printivo;

static HMODULE g_module;
static void* volatile g_sensorDll;  // mfsensorgroup.dll, loaded once and kept (profile objects live in it)
static volatile LONG g_objects;     // live COM objects + server locks

#define RETURN_IF_FAILED(expr) do { HRESULT hr_ = (expr); if (FAILED(hr_)) return hr_; } while (0)

namespace {

class Lock {
    SRWLOCK& l_;
public:
    explicit Lock(SRWLOCK& l) : l_(l) { AcquireSRWLockExclusive(&l_); }
    ~Lock() { ReleaseSRWLockExclusive(&l_); }
    Lock(const Lock&) = delete;
    Lock& operator=(const Lock&) = delete;
};

const HRESULT kKsNotFound = HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND);

// --------------------------------------------------------------------- formats

struct Size { uint32_t w, h; };
const Size kSizes[] = {{1920, 1080}, {1280, 720}, {640, 360}, {1080, 1920}};
const uint32_t kRates[] = {30, 60};

struct Format {
    bool yuy2 = false;
    uint32_t w = 0, h = 0, fps = 30;
    LONGLONG interval = 333333;       // 100 ns
};

HRESULT MakeType(bool yuy2, uint32_t w, uint32_t h, uint32_t fps, IMFMediaType** out) {
    Com<IMFMediaType> t;
    const uint32_t bytes = yuy2 ? w * h * 2 : w * h * 3 / 2;
    RETURN_IF_FAILED(MFCreateMediaType(t.Put()));
    RETURN_IF_FAILED(t->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video));
    RETURN_IF_FAILED(t->SetGUID(MF_MT_SUBTYPE, yuy2 ? MFVideoFormat_YUY2 : MFVideoFormat_NV12));
    RETURN_IF_FAILED(t->SetUINT64(MF_MT_FRAME_SIZE, (UINT64(w) << 32) | h));
    RETURN_IF_FAILED(t->SetUINT64(MF_MT_FRAME_RATE, (UINT64(fps) << 32) | 1));
    RETURN_IF_FAILED(t->SetUINT64(MF_MT_PIXEL_ASPECT_RATIO, (UINT64(1) << 32) | 1));
    RETURN_IF_FAILED(t->SetUINT32(MF_MT_INTERLACE_MODE, MFVideoInterlace_Progressive));
    RETURN_IF_FAILED(t->SetUINT32(MF_MT_ALL_SAMPLES_INDEPENDENT, TRUE));
    RETURN_IF_FAILED(t->SetUINT32(MF_MT_FIXED_SIZE_SAMPLES, TRUE));
    RETURN_IF_FAILED(t->SetUINT32(MF_MT_SAMPLE_SIZE, bytes));
    RETURN_IF_FAILED(t->SetUINT32(MF_MT_DEFAULT_STRIDE, yuy2 ? w * 2 : w));
    RETURN_IF_FAILED(t->SetUINT32(MF_MT_AVG_BITRATE, bytes * 8 * fps));   // max 1.99e9, fits
    RETURN_IF_FAILED(t->SetUINT32(MF_MT_VIDEO_NOMINAL_RANGE, MFNominalRange_16_235));
    RETURN_IF_FAILED(t->SetUINT32(MF_MT_YUV_MATRIX, MFVideoTransferMatrix_BT709));
    RETURN_IF_FAILED(t->SetUINT32(MF_MT_VIDEO_PRIMARIES, MFVideoPrimaries_BT709));
    RETURN_IF_FAILED(t->SetUINT32(MF_MT_TRANSFER_FUNCTION, MFVideoTransFunc_709));
    *out = t.Detach();
    return S_OK;
}

HRESULT ParseType(IMFMediaType* t, Format* f) {
    GUID sub;
    UINT64 size = 0, rate = 0;
    if (!t) return E_POINTER;
    RETURN_IF_FAILED(t->GetGUID(MF_MT_SUBTYPE, &sub));
    RETURN_IF_FAILED(t->GetUINT64(MF_MT_FRAME_SIZE, &size));
    if (IsEqualGUID(sub, MFVideoFormat_YUY2)) f->yuy2 = true;
    else if (IsEqualGUID(sub, MFVideoFormat_NV12)) f->yuy2 = false;
    else return MF_E_INVALIDMEDIATYPE;
    f->w = uint32_t(size >> 32);
    f->h = uint32_t(size);
    bool known = false;
    for (const Size& s : kSizes) known |= s.w == f->w && s.h == f->h;
    if (!known) return MF_E_INVALIDMEDIATYPE;
    uint32_t num = 30, den = 1;
    if (SUCCEEDED(t->GetUINT64(MF_MT_FRAME_RATE, &rate)) && uint32_t(rate)) {
        num = uint32_t(rate >> 32);
        den = uint32_t(rate);
    }
    if (num / den < 1 || num / den > 120) { num = 30; den = 1; }
    f->fps = (num + den / 2) / den;
    f->interval = LONGLONG(10000000) * den / num;
    return S_OK;
}

// --------------------------------------------------------------------- stream

class Source;
bool TryAddRef(Source* s);                    // defined after Source
IMFMediaSource* AsMediaSource(Source* s);

class Stream final : public IMFMediaStream2, public ISimKsControl {
    static constexpr int kMaxTokens = 128;
    static constexpr DWORD kStreamId = 0;

    volatile LONG ref_ = 1;
    SRWLOCK ctrl_ = SRWLOCK_INIT, produce_ = SRWLOCK_INIT, state_ = SRWLOCK_INIT;

    // Set once in Init, closed in the destructor.
    HANDLE wake_ = nullptr;

    // ctrl_: start / stop / allocator changes, one at a time
    bool thread_ = false;
    Com<IMFMediaType> type_;

    // produce_: everything the frame production touches
    Com<IMFVideoSampleAllocator> alloc_;
    bool allocReady_ = false;
    Format fmt_;
    ShmReader shm_;
    bool localSection_ = false;
    ULONGLONG nextOpen_ = 0;
    Scaler scaler_;
    Scratch nv12_, idle_;
    bool idleReady_ = false;
    LONGLONG lastTime_ = 0;

    // state_: short, never held across a call that can block
    Source* parent_ = nullptr;                // weak
    bool shutdown_ = false;
    bool hold_ = false;                       // format change in progress: keep requests, send nothing
    MF_STREAM_STATE st_ = MF_STREAM_STATE_STOPPED;
    uint32_t gen_ = 0;
    LONGLONG interval_ = 333333;
    IUnknown* tok_[kMaxTokens] = {};
    int tokHead_ = 0, tokCount_ = 0;
    Com<IMFMediaEventQueue> queue_;
    Com<IMFAttributes> attrs_;
    Com<IMFStreamDescriptor> desc_;

    struct TokenBag {                         // releases tokens when it goes out of scope
        IUnknown* t[kMaxTokens];
        int n = 0;
        ~TokenBag() { for (int i = 0; i < n; i++) if (t[i]) t[i]->Release(); }
    };

    ~Stream() {
        if (wake_) CloseHandle(wake_);
        InterlockedDecrement(&g_objects);
    }

    bool CanProduce() const { return !shutdown_ && !hold_ && st_ == MF_STREAM_STATE_RUNNING && tokCount_ > 0; }
    HRESULT CheckState() const { return shutdown_ ? MF_E_SHUTDOWN : queue_ ? S_OK : E_UNEXPECTED; }

    void TakeTokens(TokenBag* bag) {          // state_ held
        for (; tokCount_; tokCount_--) {
            bag->t[bag->n++] = tok_[tokHead_];
            tok_[tokHead_] = nullptr;
            tokHead_ = (tokHead_ + 1) % kMaxTokens;
        }
    }

    static HRESULT SetStreamAttributes(IMFAttributes* a) {
        RETURN_IF_FAILED(a->SetGUID(PV_DEVICESTREAM_STREAM_CATEGORY, PV_PINNAME_VIDEO_CAPTURE));
        RETURN_IF_FAILED(a->SetUINT32(PV_DEVICESTREAM_STREAM_ID, kStreamId));
        RETURN_IF_FAILED(a->SetUINT32(PV_DEVICESTREAM_FRAMESERVER_SHARED, 1));
        return a->SetUINT32(PV_DEVICESTREAM_FRAMESOURCE_TYPES, PV_FRAMESOURCE_COLOR);
    }

    // ----- frame production (produce_ held)

    const uint8_t* IdlePicture() {
        uint8_t* p = static_cast<uint8_t*>(idle_.Get(FrameBytes(fmt_.w, fmt_.h)));
        if (!p) return nullptr;
        if (!idleReady_) {
            DrawPlaceholder({p, ptrdiff_t(fmt_.w), p + size_t(fmt_.w) * fmt_.h, ptrdiff_t(fmt_.w), int(fmt_.w), int(fmt_.h)});
            idleReady_ = true;
        }
        return p;
    }

    HRESULT Paint(uint8_t* p, ptrdiff_t pitch) {
        const int w = int(fmt_.w), h = int(fmt_.h);
        uint32_t sw = 0, sh = 0;
        const uint8_t* src = shm_.Latest(&sw, &sh);
        if (!src) {
            src = IdlePicture();
            if (!src) return E_OUTOFMEMORY;
            sw = fmt_.w;
            sh = fmt_.h;
        }
        if (!fmt_.yuy2) {
            Nv12Target t = {p, pitch, p + pitch * h, pitch, w, h};
            return scaler_.Render(src, int(sw), int(sh), t) ? S_OK : E_OUTOFMEMORY;
        }
        if (sw != fmt_.w || sh != fmt_.h) {
            uint8_t* n = static_cast<uint8_t*>(nv12_.Get(FrameBytes(fmt_.w, fmt_.h)));
            if (!n) return E_OUTOFMEMORY;
            Nv12Target t = {n, w, n + size_t(w) * h, w, w, h};
            if (!scaler_.Render(src, int(sw), int(sh), t)) return E_OUTOFMEMORY;
            src = n;
        }
        PackYuy2(src, w, h, p, pitch);
        return S_OK;
    }

    HRESULT Fill(IMFSample* sample) {
        Com<IMFMediaBuffer> buf;
        Com<IMF2DBuffer2> b2;
        const LONGLONG row = fmt_.yuy2 ? fmt_.w * 2 : fmt_.w;
        const LONGLONG rows = fmt_.yuy2 ? fmt_.h : fmt_.h * 3 / 2;
        RETURN_IF_FAILED(sample->GetBufferByIndex(0, buf.Put()));
        if (SUCCEEDED(buf->QueryInterface(__uuidof(IMF2DBuffer2), b2.PutVoid()))) {
            BYTE *scan0 = nullptr, *start = nullptr;
            LONG pitch = 0;
            DWORD len = 0;
            RETURN_IF_FAILED(b2->Lock2DSize(MF2DBuffer_LockFlags_Write, &scan0, &pitch, &start, &len));
            HRESULT hr = E_UNEXPECTED;
            if (scan0 && start && scan0 >= start && pitch >= row &&
                LONGLONG(scan0 - start) + LONGLONG(pitch) * (rows - 1) + row <= LONGLONG(len))
                hr = Paint(scan0, pitch);
            HRESULT hu = b2->Unlock2D();
            RETURN_IF_FAILED(hr);
            RETURN_IF_FAILED(hu);
            DWORD cb = 0;
            if (SUCCEEDED(b2->GetContiguousLength(&cb))) buf->SetCurrentLength(cb);
            return S_OK;
        }
        BYTE* p = nullptr;
        DWORD max = 0;
        RETURN_IF_FAILED(buf->Lock(&p, &max, nullptr));
        HRESULT hr = p && LONGLONG(max) >= row * rows ? Paint(p, ptrdiff_t(row)) : E_UNEXPECTED;
        HRESULT hu = buf->Unlock();
        RETURN_IF_FAILED(hr);
        RETURN_IF_FAILED(hu);
        return buf->SetCurrentLength(DWORD(row * rows));
    }

    // Builds one sample and answers the oldest request with it.
    // S_FALSE: the stream changed state meanwhile, nothing was sent.
    HRESULT ProduceOne(uint32_t gen) {
        IUnknown* token = nullptr;
        Com<IMFSample> sample;
        HRESULT hr;
        {
            Lock p(produce_);
            {
                Lock s(state_);
                if (gen_ != gen || !CanProduce()) return S_FALSE;
            }
            if (!shm_.IsOpen() && GetTickCount64() >= nextOpen_) {
                shm_.Open(localSection_);
                nextOpen_ = GetTickCount64() + 1000;
            }
            hr = alloc_ && allocReady_ ? alloc_->AllocateSample(sample.Put()) : E_UNEXPECTED;
            if (SUCCEEDED(hr) && !sample) hr = E_UNEXPECTED;
            if (SUCCEEDED(hr)) hr = Fill(sample.Get());
            if (SUCCEEDED(hr)) {
                LONGLONG now = MFGetSystemTime();
                if (now <= lastTime_) now = lastTime_ + 1;
                lastTime_ = now;
                hr = sample->SetSampleTime(now);
                if (SUCCEEDED(hr)) hr = sample->SetSampleDuration(fmt_.interval);
            }
            if (SUCCEEDED(hr)) {
                Lock s(state_);
                if (gen_ != gen || !CanProduce()) {
                    hr = S_FALSE;
                } else {
                    token = tok_[tokHead_];
                    if (token) hr = sample->SetUnknown(PV_SAMPLE_TOKEN, token);
                    if (SUCCEEDED(hr)) hr = queue_->QueueEventParamUnk(MEMediaSample, PV_GUID_NULL, S_OK, sample.Get());
                    if (SUCCEEDED(hr)) {
                        tok_[tokHead_] = nullptr;
                        tokHead_ = (tokHead_ + 1) % kMaxTokens;
                        tokCount_--;
                        shm_.ReportConsumer(fmt_.w, fmt_.h, fmt_.fps);
                    } else {
                        token = nullptr;            // still owned by the ring
                    }
                }
            }
        }
        if (token) token->Release();
        return hr;
    }

    bool FreshFrameExpected() {               // a live writer that has not sent the next frame yet
        Lock p(produce_);
        return shm_.Live() && !shm_.HasNew();
    }

    // Persistent failure: tell the pipeline instead of retrying forever.
    void Fail(uint32_t gen, HRESULT error) {
        TokenBag bag;
        Lock s(state_);
        if (shutdown_ || gen_ != gen || !queue_) return;
        st_ = MF_STREAM_STATE_STOPPED;
        gen_++;
        TakeTokens(&bag);
        queue_->QueueEventParamVar(MEError, PV_GUID_NULL, error, nullptr);
    }

    // ----- worker thread: paces the answers to RequestSample

    void Run() {
        HANDLE timer = CreateWaitableTimerExW(nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION,
                                              TIMER_MODIFY_STATE | SYNCHRONIZE);
        if (!timer) timer = CreateWaitableTimerExW(nullptr, nullptr, 0, TIMER_MODIFY_STATE | SYNCHRONIZE);
        uint32_t gen = 0;
        LONGLONG due = 0;
        int failures = 0;
        bool waited = false;
        for (;;) {
            bool run;
            LONGLONG interval;
            {
                Lock s(state_);
                if (shutdown_) break;
                run = CanProduce();
                interval = interval_;
                if (gen != gen_) { gen = gen_; due = 0; failures = 0; waited = false; }
            }
            if (!run) {
                WaitForSingleObject(wake_, INFINITE);
                continue;
            }
            LONGLONG now = MFGetSystemTime();
            if (due == 0 || now - due > interval || due - now > 2 * interval) due = now;
            if (now < due) {
                Sleep100ns(timer, due - now);
                continue;
            }
            // Phase lock to the app: when its next frame is only a little late, take that one
            // instead of repeating the old one.
            if (now - due < interval / 2 && FreshFrameExpected()) {
                waited = true;
                Sleep100ns(timer, 20000);
                continue;
            }
            HRESULT hr = ProduceOne(gen);
            if (hr == S_OK) {
                failures = 0;
                if (waited && now - due < interval / 2) due = now;
                due += interval;
                waited = false;
            } else if (hr == S_FALSE) {
                continue;
            } else if (hr == MF_E_SAMPLEALLOCATOR_EMPTY) {
                Sleep100ns(timer, 30000);     // the app still holds all samples
            } else if (++failures >= 30) {
                Fail(gen, hr);
            } else {
                Sleep100ns(timer, interval);
            }
        }
        if (timer) CloseHandle(timer);
    }

    // Returns early when wake_ is signalled.
    void Sleep100ns(HANDLE timer, LONGLONG t) {
        LARGE_INTEGER rel;
        rel.QuadPart = -(t < 1 ? 1 : t);
        if (timer && SetWaitableTimer(timer, &rel, 0, nullptr, nullptr, FALSE)) {
            HANDLE h[2] = {wake_, timer};
            WaitForMultipleObjects(2, h, FALSE, 1000);
        } else {
            WaitForSingleObject(wake_, DWORD(t / 10000) + 1);
        }
    }

    static DWORD WINAPI ThreadProc(void* arg) {
        Stream* self = static_cast<Stream*>(arg);
        SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_ABOVE_NORMAL);
        self->Run();
        self->Release();
        FreeLibraryAndExitThread(g_module, 0);
    }

    HRESULT EnsureThread() {                  // ctrl_ held
        if (thread_) return S_OK;
        HMODULE self = nullptr;
        if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS,
                                reinterpret_cast<LPCWSTR>(&Stream::ThreadProc), &self))
            return HRESULT_FROM_WIN32(GetLastError());
        AddRef();
        HANDLE t = CreateThread(nullptr, 0, ThreadProc, this, 0, nullptr);
        if (!t) {
            HRESULT hr = HRESULT_FROM_WIN32(GetLastError());
            Release();
            FreeLibrary(self);
            return FAILED(hr) ? hr : E_FAIL;
        }
        CloseHandle(t);
        thread_ = true;
        return S_OK;
    }

    // ----- control (ctrl_ held)

    HRESULT PrepareLocked(IMFMediaType* type) {
        Format f;
        RETURN_IF_FAILED(ParseType(type, &f));
        bool running;
        {
            Lock s(state_);
            RETURN_IF_FAILED(CheckState());
            running = st_ == MF_STREAM_STATE_RUNNING;
        }
        RETURN_IF_FAILED(EnsureThread());
        BOOL same = FALSE;
        if (type_ && FAILED(type_->Compare(type, MF_ATTRIBUTES_MATCH_ALL_ITEMS, &same))) same = FALSE;
        if (running && !same) { Lock s(state_); hold_ = true; }
        {
            Lock p(produce_);
            if (!(running && same && allocReady_)) {
                if (!alloc_)
                    RETURN_IF_FAILED(MFCreateVideoSampleAllocatorEx(__uuidof(IMFVideoSampleAllocator), alloc_.PutVoid()));
                if (allocReady_) {
                    alloc_->UninitializeSampleAllocator();
                    allocReady_ = false;
                }
                RETURN_IF_FAILED(alloc_->InitializeSampleAllocator(10, type));
                allocReady_ = true;
                if (f.w != fmt_.w || f.h != fmt_.h) idleReady_ = false;
                fmt_ = f;
            }
            shm_.Open(localSection_);         // early, so the writer finds it before the first frame
            nextOpen_ = GetTickCount64() + 1000;
        }
        type_.Set(type);
        return S_OK;
    }

    HRESULT RunLocked(bool sendEvent) {
        Format f;
        { Lock p(produce_); f = fmt_; }
        {
            Lock s(state_);
            RETURN_IF_FAILED(CheckState());
            if (sendEvent) RETURN_IF_FAILED(queue_->QueueEventParamVar(MEStreamStarted, PV_GUID_NULL, S_OK, nullptr));
            if (st_ != MF_STREAM_STATE_RUNNING || hold_) gen_++;
            hold_ = false;
            interval_ = f.interval;
            st_ = MF_STREAM_STATE_RUNNING;
        }
        SetEvent(wake_);
        return S_OK;
    }

    HRESULT StopLocked(bool sendEvent, TokenBag* bag) {
        HRESULT hr = S_OK;
        {
            Lock s(state_);
            RETURN_IF_FAILED(CheckState());
            st_ = MF_STREAM_STATE_STOPPED;
            hold_ = false;
            gen_++;
            TakeTokens(bag);
            if (sendEvent) hr = queue_->QueueEventParamVar(MEStreamStopped, PV_GUID_NULL, S_OK, nullptr);
        }
        SetEvent(wake_);
        Lock p(produce_);                     // waits for the frame in progress, if any
        if (alloc_ && allocReady_) alloc_->UninitializeSampleAllocator();
        allocReady_ = false;
        return hr;
    }

public:
    Stream() { InterlockedIncrement(&g_objects); }

    HRESULT Init(Source* parent, bool localSection) {
        constexpr int kTypes = 2 * ARRAYSIZE(kSizes) * ARRAYSIZE(kRates);
        parent_ = parent;
        localSection_ = localSection;
        wake_ = CreateEventW(nullptr, FALSE, FALSE, nullptr);
        if (!wake_) return E_OUTOFMEMORY;
        Com<IMFMediaType> own[kTypes];
        IMFMediaType* list[kTypes];
        int n = 0;
        for (int yuy2 = 0; yuy2 < 2; yuy2++)
            for (const Size& s : kSizes)
                for (uint32_t fps : kRates) {
                    RETURN_IF_FAILED(MakeType(yuy2 != 0, s.w, s.h, fps, own[n].Put()));
                    list[n] = own[n].Get();
                    n++;
                }
        RETURN_IF_FAILED(MFCreateAttributes(attrs_.Put(), 8));
        RETURN_IF_FAILED(SetStreamAttributes(attrs_.Get()));
        RETURN_IF_FAILED(MFCreateStreamDescriptor(kStreamId, DWORD(n), list, desc_.Put()));
        Com<IMFMediaTypeHandler> handler;
        RETURN_IF_FAILED(desc_->GetMediaTypeHandler(handler.Put()));
        RETURN_IF_FAILED(handler->SetCurrentMediaType(list[0]));
        RETURN_IF_FAILED(SetStreamAttributes(desc_.Get()));
        return MFCreateEventQueue(queue_.Put());
    }

    DWORD Id() const { return kStreamId; }

    HRESULT Prepare(IMFMediaType* type) { Lock c(ctrl_); return PrepareLocked(type); }
    HRESULT RunNow() { Lock c(ctrl_); return RunLocked(true); }
    HRESULT StopNow(bool sendEvent) {
        TokenBag bag;
        Lock c(ctrl_);
        return StopLocked(sendEvent, &bag);
    }

    HRESULT SetAllocator(IMFVideoSampleAllocator* a) {
        Com<IMFVideoSampleAllocator> old;
        Lock c(ctrl_);
        {
            Lock s(state_);
            RETURN_IF_FAILED(CheckState());
            if (st_ == MF_STREAM_STATE_RUNNING) return MF_E_INVALIDREQUEST;
        }
        Lock p(produce_);
        if (alloc_ && allocReady_) alloc_->UninitializeSampleAllocator();
        allocReady_ = false;
        old.Swap(alloc_);
        alloc_.Set(a);
        return S_OK;
    }

    HRESULT GetAttributes(IMFAttributes** out) {
        Lock s(state_);
        RETURN_IF_FAILED(CheckState());
        *out = attrs_.Get();
        (*out)->AddRef();
        return S_OK;
    }

    // After this returns the worker makes no further Media Foundation call.
    void Shutdown() {
        TokenBag bag;
        Com<IMFMediaEventQueue> queue;
        Com<IMFAttributes> attrs;
        Com<IMFStreamDescriptor> desc;
        Com<IMFVideoSampleAllocator> alloc;
        Com<IMFMediaType> type;
        {
            Lock c(ctrl_);
            {
                Lock s(state_);
                if (shutdown_) return;
                shutdown_ = true;
                parent_ = nullptr;
                st_ = MF_STREAM_STATE_STOPPED;
                gen_++;
                TakeTokens(&bag);
                queue.Swap(queue_);
                attrs.Swap(attrs_);
                desc.Swap(desc_);
            }
            SetEvent(wake_);
            type.Swap(type_);
            Lock p(produce_);
            if (alloc_ && allocReady_) alloc_->UninitializeSampleAllocator();
            allocReady_ = false;
            alloc.Swap(alloc_);
            shm_.Close();
            scaler_.Free();
            nv12_.Free();
            idle_.Free();
            idleReady_ = false;
        }
        if (queue) queue->Shutdown();
    }

    // IUnknown
    STDMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == __uuidof(IUnknown) || riid == __uuidof(IMFMediaEventGenerator) ||
            riid == __uuidof(IMFMediaStream) || riid == __uuidof(IMFMediaStream2))
            *ppv = static_cast<IMFMediaStream2*>(this);
        else if (riid == __uuidof(ISimKsControl))
            *ppv = static_cast<ISimKsControl*>(this);
        else {
            *ppv = nullptr;
            return E_NOINTERFACE;
        }
        AddRef();
        return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ULONG(InterlockedIncrement(&ref_)); }
    STDMETHODIMP_(ULONG) Release() override {
        LONG n = InterlockedDecrement(&ref_);
        if (n == 0) delete this;
        return ULONG(n);
    }

    // IMFMediaEventGenerator
    STDMETHODIMP GetEvent(DWORD flags, IMFMediaEvent** ev) override {
        Com<IMFMediaEventQueue> q;            // may block, so not under the lock
        {
            Lock s(state_);
            RETURN_IF_FAILED(CheckState());
            q.Set(queue_.Get());
        }
        return q->GetEvent(flags, ev);
    }
    STDMETHODIMP BeginGetEvent(IMFAsyncCallback* cb, IUnknown* st) override {
        Lock s(state_);
        RETURN_IF_FAILED(CheckState());
        return queue_->BeginGetEvent(cb, st);
    }
    STDMETHODIMP EndGetEvent(IMFAsyncResult* r, IMFMediaEvent** ev) override {
        Lock s(state_);
        RETURN_IF_FAILED(CheckState());
        return queue_->EndGetEvent(r, ev);
    }
    STDMETHODIMP QueueEvent(MediaEventType met, REFGUID ext, HRESULT status, const PROPVARIANT* v) override {
        Lock s(state_);
        RETURN_IF_FAILED(CheckState());
        return queue_->QueueEventParamVar(met, ext, status, v);
    }

    // IMFMediaStream
    STDMETHODIMP GetMediaSource(IMFMediaSource** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        Lock s(state_);
        RETURN_IF_FAILED(CheckState());
        if (!parent_ || !TryAddRef(parent_)) return MF_E_SHUTDOWN;
        *out = AsMediaSource(parent_);
        return S_OK;
    }
    STDMETHODIMP GetStreamDescriptor(IMFStreamDescriptor** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        Lock s(state_);
        RETURN_IF_FAILED(CheckState());
        *out = desc_.Get();
        (*out)->AddRef();
        return S_OK;
    }
    STDMETHODIMP RequestSample(IUnknown* token) override {
        {
            Lock s(state_);
            RETURN_IF_FAILED(CheckState());
            if (st_ != MF_STREAM_STATE_RUNNING) return MF_E_INVALIDREQUEST;
            if (tokCount_ == kMaxTokens) return MF_E_NOTACCEPTING;
            if (token) token->AddRef();
            tok_[(tokHead_ + tokCount_) % kMaxTokens] = token;
            tokCount_++;
        }
        SetEvent(wake_);
        return S_OK;
    }

    // IMFMediaStream2
    STDMETHODIMP SetStreamState(MF_STREAM_STATE value) override {
        TokenBag bag;
        Lock c(ctrl_);
        MF_STREAM_STATE now;
        {
            Lock s(state_);
            RETURN_IF_FAILED(CheckState());
            now = st_;
            if (now == value) return S_OK;
            if (value == MF_STREAM_STATE_PAUSED) {
                if (now != MF_STREAM_STATE_RUNNING) return MF_E_INVALID_STATE_TRANSITION;
                st_ = value;
                return S_OK;
            }
        }
        if (value == MF_STREAM_STATE_STOPPED) return StopLocked(false, &bag);
        if (value != MF_STREAM_STATE_RUNNING) return MF_E_INVALID_STATE_TRANSITION;
        if (now == MF_STREAM_STATE_STOPPED) {
            Com<IMFMediaType> type;
            type.Set(type_.Get());
            if (!type) return MF_E_INVALID_STATE_TRANSITION;   // never started, no format yet
            RETURN_IF_FAILED(PrepareLocked(type.Get()));
        }
        return RunLocked(false);
    }
    STDMETHODIMP GetStreamState(MF_STREAM_STATE* value) override {
        if (!value) return E_POINTER;
        Lock s(state_);
        RETURN_IF_FAILED(CheckState());
        *value = st_;
        return S_OK;
    }

    // IKsControl: no camera controls
    STDMETHODIMP KsProperty(SimKsIdentifier*, ULONG, void*, ULONG, ULONG* n) override { if (n) *n = 0; return kKsNotFound; }
    STDMETHODIMP KsMethod(SimKsIdentifier*, ULONG, void*, ULONG, ULONG* n) override { if (n) *n = 0; return kKsNotFound; }
    STDMETHODIMP KsEvent(SimKsIdentifier*, ULONG, void*, ULONG, ULONG* n) override { if (n) *n = 0; return kKsNotFound; }
};

// --------------------------------------------------------------------- source

class Source final : public IMFMediaSourceEx, public IMFGetService, public ISimKsControl,
                     public IMFSampleAllocatorControl {
    volatile LONG ref_ = 1;
    SRWLOCK lock_ = SRWLOCK_INIT;
    enum { kStopped, kStarted, kShutdown } st_ = kStopped;
    Com<IMFMediaEventQueue> queue_;
    Com<IMFPresentationDescriptor> pd_;
    Com<IMFAttributes> attrs_;
    Stream* stream_ = nullptr;

    ~Source() {
        Shutdown();                           // in case the owner forgot it
        if (stream_) stream_->Release();
        InterlockedDecrement(&g_objects);
    }

    HRESULT Check() const { return st_ == kShutdown ? MF_E_SHUTDOWN : queue_ && stream_ && pd_ ? S_OK : E_UNEXPECTED; }

    // Without profiles the frame server makes its own, so a failure here is not fatal.
    static HRESULT AddProfiles(IMFAttributes* attrs) {
        if (!g_sensorDll) {
            HMODULE n = LoadLibraryExW(L"mfsensorgroup.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
            if (!n) return HRESULT_FROM_WIN32(GetLastError());
            if (InterlockedCompareExchangePointer(&g_sensorDll, n, nullptr)) FreeLibrary(n);
        }
        HMODULE m = static_cast<HMODULE>(g_sensorDll);
        auto makeList = reinterpret_cast<PFN_MFCreateSensorProfileCollection>(
            reinterpret_cast<void*>(GetProcAddress(m, "MFCreateSensorProfileCollection")));
        auto make = reinterpret_cast<PFN_MFCreateSensorProfile>(
            reinterpret_cast<void*>(GetProcAddress(m, "MFCreateSensorProfile")));
        if (!makeList || !make) return E_NOTIMPL;
        Com<IMFSensorProfileCollection> list;
        RETURN_IF_FAILED(makeList(list.Put()));
        // Legacy = what every ordinary app sees. "FRT==" keeps the 60 fps types visible there;
        // Microsoft's sample caps this profile at 30.
        const struct { const GUID* id; const wchar_t* filter; } defs[] = {
            {&PV_PROFILE_LEGACY, L"((RES==;FRT==;SUT==))"},
            {&PV_PROFILE_HIGHFRAMERATE, L"((RES==;FRT>=60,1;SUT==))"},
        };
        for (const auto& d : defs) {
            Com<IMFSensorProfile> p;
            RETURN_IF_FAILED(make(*d.id, 0, nullptr, p.Put()));
            RETURN_IF_FAILED(p->AddProfileFilter(0, d.filter));
            RETURN_IF_FAILED(list->AddProfile(p.Get()));
        }
        return attrs->SetUnknown(PV_DEVICEMFT_SENSORPROFILE_COLLECTION, list.Get());
    }

public:
    Source() { InterlockedIncrement(&g_objects); }

    HRESULT Init(IMFAttributes* activation) {
        UINT32 local = 0;
        RETURN_IF_FAILED(MFCreateAttributes(attrs_.Put(), 8));
        if (activation) {
            RETURN_IF_FAILED(activation->CopyAllItems(attrs_.Get()));
            activation->GetUINT32(PRINTIVO_ATTR_LOCAL_SECTION, &local);
        }
        AddProfiles(attrs_.Get());
        RETURN_IF_FAILED(MFCreateEventQueue(queue_.Put()));
        stream_ = new (std::nothrow) Stream();
        if (!stream_) return E_OUTOFMEMORY;
        RETURN_IF_FAILED(stream_->Init(this, local == 1));
        Com<IMFStreamDescriptor> sd;
        RETURN_IF_FAILED(stream_->GetStreamDescriptor(sd.Put()));
        IMFStreamDescriptor* list[1] = {sd.Get()};
        return MFCreatePresentationDescriptor(1, list, pd_.Put());
    }

    bool IsShutdown() { Lock l(lock_); return st_ == kShutdown; }

    bool TryAddRefSelf() {
        for (LONG n = ref_; n > 0;) {
            LONG seen = InterlockedCompareExchange(&ref_, n + 1, n);
            if (seen == n) return true;
            n = seen;
        }
        return false;
    }

    // IUnknown
    STDMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == __uuidof(IUnknown) || riid == __uuidof(IMFMediaEventGenerator) ||
            riid == __uuidof(IMFMediaSource) || riid == __uuidof(IMFMediaSourceEx))
            *ppv = static_cast<IMFMediaSourceEx*>(this);
        else if (riid == __uuidof(IMFGetService))
            *ppv = static_cast<IMFGetService*>(this);
        else if (riid == __uuidof(ISimKsControl))
            *ppv = static_cast<ISimKsControl*>(this);
        else if (riid == __uuidof(IMFSampleAllocatorControl))
            *ppv = static_cast<IMFSampleAllocatorControl*>(this);
        else {
            *ppv = nullptr;
            return E_NOINTERFACE;
        }
        AddRef();
        return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ULONG(InterlockedIncrement(&ref_)); }
    STDMETHODIMP_(ULONG) Release() override {
        LONG n = InterlockedDecrement(&ref_);
        if (n == 0) delete this;
        return ULONG(n);
    }

    // IMFMediaEventGenerator
    STDMETHODIMP GetEvent(DWORD flags, IMFMediaEvent** ev) override {
        Com<IMFMediaEventQueue> q;
        {
            Lock l(lock_);
            RETURN_IF_FAILED(Check());
            q.Set(queue_.Get());
        }
        return q->GetEvent(flags, ev);
    }
    STDMETHODIMP BeginGetEvent(IMFAsyncCallback* cb, IUnknown* st) override {
        Lock l(lock_);
        RETURN_IF_FAILED(Check());
        return queue_->BeginGetEvent(cb, st);
    }
    STDMETHODIMP EndGetEvent(IMFAsyncResult* r, IMFMediaEvent** ev) override {
        Lock l(lock_);
        RETURN_IF_FAILED(Check());
        return queue_->EndGetEvent(r, ev);
    }
    STDMETHODIMP QueueEvent(MediaEventType met, REFGUID ext, HRESULT status, const PROPVARIANT* v) override {
        Lock l(lock_);
        RETURN_IF_FAILED(Check());
        return queue_->QueueEventParamVar(met, ext, status, v);
    }

    // IMFMediaSource
    STDMETHODIMP GetCharacteristics(DWORD* out) override {
        if (!out) return E_POINTER;
        *out = 0;
        Lock l(lock_);
        RETURN_IF_FAILED(Check());
        *out = MFMEDIASOURCE_IS_LIVE;
        return S_OK;
    }
    STDMETHODIMP CreatePresentationDescriptor(IMFPresentationDescriptor** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        Lock l(lock_);
        RETURN_IF_FAILED(Check());
        return pd_->Clone(out);
    }
    STDMETHODIMP Start(IMFPresentationDescriptor* pd, const GUID* format, const PROPVARIANT* pos) override {
        if (!pd || !pos) return E_INVALIDARG;
        if (format && !IsEqualGUID(*format, PV_GUID_NULL)) return MF_E_UNSUPPORTED_TIME_FORMAT;
        Lock l(lock_);
        RETURN_IF_FAILED(Check());

        DWORD count = 0, id = 0;
        BOOL selected = FALSE, was = FALSE;
        Com<IMFStreamDescriptor> sd, own;
        RETURN_IF_FAILED(pd->GetStreamDescriptorCount(&count));
        if (count != 1) return E_INVALIDARG;
        RETURN_IF_FAILED(pd->GetStreamDescriptorByIndex(0, &selected, sd.Put()));
        RETURN_IF_FAILED(sd->GetStreamIdentifier(&id));
        if (id != stream_->Id()) return MF_E_NOT_FOUND;
        RETURN_IF_FAILED(pd_->GetStreamDescriptorByIndex(0, &was, own.Put()));

        PROPVARIANT start;
        PropVariantInit(&start);
        start.vt = VT_I8;
        start.hVal.QuadPart = MFGetSystemTime();
        if (selected) {
            Com<IMFMediaTypeHandler> handler;
            Com<IMFMediaType> type;
            RETURN_IF_FAILED(sd->GetMediaTypeHandler(handler.Put()));
            RETURN_IF_FAILED(handler->GetCurrentMediaType(type.Put()));
            RETURN_IF_FAILED(stream_->Prepare(type.Get()));      // everything that can go wrong
            RETURN_IF_FAILED(pd_->SelectStream(0));
            RETURN_IF_FAILED(queue_->QueueEventParamUnk(was ? MEUpdatedStream : MENewStream, PV_GUID_NULL, S_OK,
                                                        static_cast<IMFMediaStream2*>(stream_)));
            RETURN_IF_FAILED(stream_->RunNow());
        } else if (was) {
            RETURN_IF_FAILED(pd_->DeselectStream(0));
            RETURN_IF_FAILED(stream_->StopNow(false));
        }
        RETURN_IF_FAILED(queue_->QueueEventParamVar(MESourceStarted, PV_GUID_NULL, S_OK, &start));
        st_ = kStarted;
        return S_OK;
    }
    STDMETHODIMP Stop() override {
        Lock l(lock_);
        RETURN_IF_FAILED(Check());
        if (st_ != kStarted) return MF_E_INVALID_STATE_TRANSITION;
        st_ = kStopped;
        HRESULT hs = stream_->StopNow(true);
        pd_->DeselectStream(0);
        RETURN_IF_FAILED(hs);
        PROPVARIANT stop;
        PropVariantInit(&stop);
        stop.vt = VT_I8;
        stop.hVal.QuadPart = MFGetSystemTime();
        return queue_->QueueEventParamVar(MESourceStopped, PV_GUID_NULL, S_OK, &stop);
    }
    STDMETHODIMP Pause() override {
        Lock l(lock_);
        return st_ == kShutdown ? MF_E_SHUTDOWN : MF_E_INVALID_STATE_TRANSITION;
    }
    STDMETHODIMP Shutdown() override {
        Com<IMFMediaEventQueue> queue;
        Com<IMFPresentationDescriptor> pd;
        Com<IMFAttributes> attrs;
        {
            Lock l(lock_);
            if (st_ == kShutdown) return S_OK;
            st_ = kShutdown;
            queue.Swap(queue_);
            pd.Swap(pd_);
            attrs.Swap(attrs_);
            if (stream_) stream_->Shutdown();
        }
        if (queue) queue->Shutdown();
        return S_OK;
    }

    // IMFMediaSourceEx
    STDMETHODIMP GetSourceAttributes(IMFAttributes** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        Lock l(lock_);
        RETURN_IF_FAILED(Check());
        *out = attrs_.Get();                  // the live store, not a copy (required for capture sources)
        (*out)->AddRef();
        return S_OK;
    }
    STDMETHODIMP GetStreamAttributes(DWORD id, IMFAttributes** out) override {
        if (!out) return E_POINTER;
        *out = nullptr;
        Lock l(lock_);
        RETURN_IF_FAILED(Check());
        return id == stream_->Id() ? stream_->GetAttributes(out) : MF_E_NOT_FOUND;
    }
    STDMETHODIMP SetD3DManager(IUnknown*) override { return E_NOTIMPL; }   // system memory only

    // IMFGetService
    STDMETHODIMP GetService(REFGUID, REFIID, void** ppv) override {
        if (!ppv) return E_POINTER;
        *ppv = nullptr;
        Lock l(lock_);
        RETURN_IF_FAILED(Check());
        return MF_E_UNSUPPORTED_SERVICE;
    }

    // IKsControl
    STDMETHODIMP KsProperty(SimKsIdentifier*, ULONG, void*, ULONG, ULONG* n) override { if (n) *n = 0; return kKsNotFound; }
    STDMETHODIMP KsMethod(SimKsIdentifier*, ULONG, void*, ULONG, ULONG* n) override { if (n) *n = 0; return kKsNotFound; }
    STDMETHODIMP KsEvent(SimKsIdentifier*, ULONG, void*, ULONG, ULONG* n) override { if (n) *n = 0; return kKsNotFound; }

    // IMFSampleAllocatorControl
    STDMETHODIMP SetDefaultAllocator(DWORD id, IUnknown* allocator) override {
        if (!allocator) return E_POINTER;
        Com<IMFVideoSampleAllocator> a;
        RETURN_IF_FAILED(allocator->QueryInterface(__uuidof(IMFVideoSampleAllocator), a.PutVoid()));
        Lock l(lock_);
        RETURN_IF_FAILED(Check());
        return id == stream_->Id() ? stream_->SetAllocator(a.Get()) : MF_E_NOT_FOUND;
    }
    STDMETHODIMP GetAllocatorUsage(DWORD id, DWORD* inputId, MFSampleAllocatorUsage* usage) override {
        if (!inputId || !usage) return E_POINTER;
        Lock l(lock_);
        RETURN_IF_FAILED(Check());
        if (id != stream_->Id()) return MF_E_NOT_FOUND;
        *inputId = id;
        *usage = MFSampleAllocatorUsage_UsesProvidedAllocator;
        return S_OK;
    }
};

bool TryAddRef(Source* s) { return s->TryAddRefSelf(); }
IMFMediaSource* AsMediaSource(Source* s) { return static_cast<IMFMediaSourceEx*>(s); }

// --------------------------------------------------------------------- activation object

class Activate final : public IMFActivate {
    volatile LONG ref_ = 1;
    SRWLOCK lock_ = SRWLOCK_INIT;
    Com<IMFAttributes> a_;                    // set once in Init
    Source* source_ = nullptr;

    ~Activate() {
        if (source_) source_->Release();
        InterlockedDecrement(&g_objects);
    }

public:
    Activate() { InterlockedIncrement(&g_objects); }
    HRESULT Init() { return MFCreateAttributes(a_.Put(), 4); }

    STDMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == __uuidof(IUnknown) || riid == __uuidof(IMFAttributes) || riid == __uuidof(IMFActivate)) {
            *ppv = static_cast<IMFActivate*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ULONG(InterlockedIncrement(&ref_)); }
    STDMETHODIMP_(ULONG) Release() override {
        LONG n = InterlockedDecrement(&ref_);
        if (n == 0) delete this;
        return ULONG(n);
    }

    STDMETHODIMP ActivateObject(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        *ppv = nullptr;
        Source* old = nullptr;
        HRESULT hr = S_OK;
        {
            Lock l(lock_);
            if (source_ && source_->IsShutdown()) {   // used up: make a new one
                old = source_;
                source_ = nullptr;
            }
            if (!source_) {
                Source* s = new (std::nothrow) Source();
                hr = s ? s->Init(a_.Get()) : E_OUTOFMEMORY;
                if (SUCCEEDED(hr)) source_ = s;
                else if (s) s->Release();
            }
            if (SUCCEEDED(hr)) hr = source_->QueryInterface(riid, ppv);
        }
        if (old) old->Release();
        return hr;
    }
    // Microsoft's frame server guide requires E_NOTIMPL for both.
    STDMETHODIMP ShutdownObject() override { return E_NOTIMPL; }
    STDMETHODIMP DetachObject() override { return E_NOTIMPL; }

    // IMFAttributes: forwarded to a standard store
    STDMETHODIMP GetItem(REFGUID k, PROPVARIANT* v) override { return a_->GetItem(k, v); }
    STDMETHODIMP GetItemType(REFGUID k, MF_ATTRIBUTE_TYPE* t) override { return a_->GetItemType(k, t); }
    STDMETHODIMP CompareItem(REFGUID k, REFPROPVARIANT v, BOOL* r) override { return a_->CompareItem(k, v, r); }
    STDMETHODIMP Compare(IMFAttributes* t, MF_ATTRIBUTES_MATCH_TYPE m, BOOL* r) override { return a_->Compare(t, m, r); }
    STDMETHODIMP GetUINT32(REFGUID k, UINT32* v) override { return a_->GetUINT32(k, v); }
    STDMETHODIMP GetUINT64(REFGUID k, UINT64* v) override { return a_->GetUINT64(k, v); }
    STDMETHODIMP GetDouble(REFGUID k, double* v) override { return a_->GetDouble(k, v); }
    STDMETHODIMP GetGUID(REFGUID k, GUID* v) override { return a_->GetGUID(k, v); }
    STDMETHODIMP GetStringLength(REFGUID k, UINT32* n) override { return a_->GetStringLength(k, n); }
    STDMETHODIMP GetString(REFGUID k, LPWSTR s, UINT32 c, UINT32* n) override { return a_->GetString(k, s, c, n); }
    STDMETHODIMP GetAllocatedString(REFGUID k, LPWSTR* s, UINT32* n) override { return a_->GetAllocatedString(k, s, n); }
    STDMETHODIMP GetBlobSize(REFGUID k, UINT32* n) override { return a_->GetBlobSize(k, n); }
    STDMETHODIMP GetBlob(REFGUID k, UINT8* b, UINT32 c, UINT32* n) override { return a_->GetBlob(k, b, c, n); }
    STDMETHODIMP GetAllocatedBlob(REFGUID k, UINT8** b, UINT32* n) override { return a_->GetAllocatedBlob(k, b, n); }
    STDMETHODIMP GetUnknown(REFGUID k, REFIID r, LPVOID* p) override { return a_->GetUnknown(k, r, p); }
    STDMETHODIMP SetItem(REFGUID k, REFPROPVARIANT v) override { return a_->SetItem(k, v); }
    STDMETHODIMP DeleteItem(REFGUID k) override { return a_->DeleteItem(k); }
    STDMETHODIMP DeleteAllItems() override { return a_->DeleteAllItems(); }
    STDMETHODIMP SetUINT32(REFGUID k, UINT32 v) override { return a_->SetUINT32(k, v); }
    STDMETHODIMP SetUINT64(REFGUID k, UINT64 v) override { return a_->SetUINT64(k, v); }
    STDMETHODIMP SetDouble(REFGUID k, double v) override { return a_->SetDouble(k, v); }
    STDMETHODIMP SetGUID(REFGUID k, REFGUID v) override { return a_->SetGUID(k, v); }
    STDMETHODIMP SetString(REFGUID k, LPCWSTR v) override { return a_->SetString(k, v); }
    STDMETHODIMP SetBlob(REFGUID k, const UINT8* b, UINT32 n) override { return a_->SetBlob(k, b, n); }
    STDMETHODIMP SetUnknown(REFGUID k, IUnknown* p) override { return a_->SetUnknown(k, p); }
    STDMETHODIMP LockStore() override { return a_->LockStore(); }
    STDMETHODIMP UnlockStore() override { return a_->UnlockStore(); }
    STDMETHODIMP GetCount(UINT32* n) override { return a_->GetCount(n); }
    STDMETHODIMP GetItemByIndex(UINT32 i, GUID* k, PROPVARIANT* v) override { return a_->GetItemByIndex(i, k, v); }
    STDMETHODIMP CopyAllItems(IMFAttributes* d) override { return a_->CopyAllItems(d); }
};

// --------------------------------------------------------------------- class factory

class Factory final : public IClassFactory {
    volatile LONG ref_ = 1;
    ~Factory() { InterlockedDecrement(&g_objects); }
public:
    Factory() { InterlockedIncrement(&g_objects); }
    STDMETHODIMP QueryInterface(REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        if (riid == __uuidof(IUnknown) || riid == __uuidof(IClassFactory)) {
            *ppv = static_cast<IClassFactory*>(this);
            AddRef();
            return S_OK;
        }
        *ppv = nullptr;
        return E_NOINTERFACE;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ULONG(InterlockedIncrement(&ref_)); }
    STDMETHODIMP_(ULONG) Release() override {
        LONG n = InterlockedDecrement(&ref_);
        if (n == 0) delete this;
        return ULONG(n);
    }
    STDMETHODIMP CreateInstance(IUnknown* outer, REFIID riid, void** ppv) override {
        if (!ppv) return E_POINTER;
        *ppv = nullptr;
        if (outer) return CLASS_E_NOAGGREGATION;
        Activate* a = new (std::nothrow) Activate();
        if (!a) return E_OUTOFMEMORY;
        HRESULT hr = a->Init();
        if (SUCCEEDED(hr)) hr = a->QueryInterface(riid, ppv);
        a->Release();
        return hr;
    }
    STDMETHODIMP LockServer(BOOL lock) override {
        if (lock) InterlockedIncrement(&g_objects);
        else InterlockedDecrement(&g_objects);
        return S_OK;
    }
};

HRESULT SetKey(HKEY root, const wchar_t* path, const wchar_t* name, const wchar_t* value) {
    HKEY k = nullptr;
    LSTATUS e = RegCreateKeyExW(root, path, 0, nullptr, 0, KEY_SET_VALUE | KEY_WOW64_64KEY, nullptr, &k, nullptr);
    if (e == ERROR_SUCCESS) {
        e = RegSetValueExW(k, name, 0, REG_SZ, reinterpret_cast<const BYTE*>(value),
                           DWORD((wcslen(value) + 1) * sizeof(wchar_t)));
        RegCloseKey(k);
    }
    return HRESULT_FROM_WIN32(e);
}

} // namespace

#define CLSID_KEY L"Software\\Classes\\CLSID\\" PRINTIVO_CLSID_STRING

STDAPI DllGetClassObject(REFCLSID clsid, REFIID riid, void** ppv) {
    if (!ppv) return E_POINTER;
    *ppv = nullptr;
    if (!IsEqualCLSID(clsid, CLSID_ZamineoVCam)) return CLASS_E_CLASSNOTAVAILABLE;
    Factory* f = new (std::nothrow) Factory();
    if (!f) return E_OUTOFMEMORY;
    HRESULT hr = f->QueryInterface(riid, ppv);
    f->Release();
    return hr;
}

STDAPI DllCanUnloadNow() { return g_objects == 0 ? S_OK : S_FALSE; }

STDAPI DllRegisterServer() {
    wchar_t path[1024];
    DWORD n = GetModuleFileNameW(g_module, path, ARRAYSIZE(path));
    if (n == 0 || n >= ARRAYSIZE(path)) return E_FAIL;
    // HKLM, not HKCR: the services never see per-user classes.
    RETURN_IF_FAILED(SetKey(HKEY_LOCAL_MACHINE, CLSID_KEY, nullptr, L"Zamineo Virtual Camera"));
    RETURN_IF_FAILED(SetKey(HKEY_LOCAL_MACHINE, CLSID_KEY L"\\InprocServer32", nullptr, path));
    return SetKey(HKEY_LOCAL_MACHINE, CLSID_KEY L"\\InprocServer32", L"ThreadingModel", L"Both");
}

STDAPI DllUnregisterServer() {
    LSTATUS e = RegDeleteKeyExW(HKEY_LOCAL_MACHINE, CLSID_KEY L"\\InprocServer32", KEY_WOW64_64KEY, 0);
    if (e != ERROR_SUCCESS && e != ERROR_FILE_NOT_FOUND) return HRESULT_FROM_WIN32(e);
    e = RegDeleteKeyExW(HKEY_LOCAL_MACHINE, CLSID_KEY, KEY_WOW64_64KEY, 0);
    return e == ERROR_FILE_NOT_FOUND ? S_OK : HRESULT_FROM_WIN32(e);
}

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) g_module = inst;
    return TRUE;
}
