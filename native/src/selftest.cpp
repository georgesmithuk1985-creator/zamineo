// ZamineoCamera.exe "selftest": runs ZamineoVCam.dll in this process, without registration,
// through the same calls the Windows frame server makes. Everything stays in "Local\".
#include "common.h"
#include "mfextra.h"
#include "picture.h"
#include "shared.h"
#include "shm.h"
#include <d3d11.h>
#include <mfreadwrite.h>
#include <psapi.h>
#include <stdio.h>
#include <stdlib.h>
#include <string>
#include <vector>

using namespace printivo;

namespace {

// ---------------------------------------------------------------- results

struct Report {
    std::string items;
    int failed = 0, passed = 0;
    void Add(bool ok, const char* name, const std::string& detail = {}) {
        (ok ? passed : failed)++;
        if (!items.empty()) items += ",";
        items += std::string("{\"name\":") + JsonString(name) + ",\"ok\":" + (ok ? "true" : "false");
        if (!detail.empty()) items += ",\"detail\":" + JsonString(detail);
        items += "}";
    }
} g;

template <class... A> std::string F(const char* f, A... a) {
    char b[400];
    snprintf(b, sizeof(b), f, a...);
    return b;
}
double Ms(LONGLONG t100ns) { return double(t100ns) / 10000.0; }

// ---------------------------------------------------------------- test picture

// Frame number as 16 black/white blocks along the top and the bottom edge, a moving bar in
// the middle, a horizontal luma ramp behind it and two flat chroma halves.
struct Pattern {
    static int BarX(int w, uint32_t id) { return int(id * 8 % uint32_t(w - w / 16)); }
    static void Draw(uint8_t* p, int w, int h, uint32_t id) {
        std::vector<uint8_t> ramp(static_cast<size_t>(w)), code(static_cast<size_t>(w));
        for (int x = 0; x < w; x++) {
            ramp[size_t(x)] = uint8_t(60 + 100 * x / w);
            code[size_t(x)] = (id >> (x * 16 / w)) & 1 ? 235 : 16;
        }
        memset(&ramp[size_t(BarX(w, id))], 235, size_t(w / 16));
        for (int y = 0; y < h; y++) memcpy(p + size_t(y) * w, y < h / 8 || y >= h - h / 8 ? code.data() : ramp.data(), size_t(w));
        uint8_t* c = p + size_t(w) * h;
        for (int x = 0; x < w / 2; x++) {
            c[2 * x] = x < w / 4 ? 90 : 200;
            c[2 * x + 1] = x < w / 4 ? 200 : 90;
        }
        for (int y = 1; y < h / 2; y++) memcpy(c + size_t(y) * w, c, size_t(w));
    }
};

struct Picture {                                         // one decoded sample, NV12 or YUY2
    std::vector<uint8_t> d;
    int w = 0, h = 0;
    bool yuy2 = false;
    int Y(int x, int y) const { return yuy2 ? d[(size_t(y) * w + x) * 2] : d[size_t(y) * w + x]; }
    int U(int x, int y) const { return yuy2 ? d[(size_t(y) * w + (x & ~1)) * 2 + 1] : d[size_t(w) * h + size_t(y / 2) * w + (x & ~1)]; }
    int V(int x, int y) const { return yuy2 ? d[(size_t(y) * w + (x & ~1)) * 2 + 3] : d[size_t(w) * h + size_t(y / 2) * w + (x & ~1) + 1]; }
};

// Returns the frame number, or -1 with a reason.
int Verify(const Picture& p, int sw, int sh, std::string* why) {
    FitRect r = Fit(sw, sh, p.w, p.h);
    auto X = [&](double fx) { return r.x + int(fx * r.w); };
    auto Yy = [&](double fy) { return r.y + int(fy * r.h); };
    int id[2] = {0, 0};
    for (int k = 0; k < 2; k++)
        for (int b = 0; b < 16; b++) {
            int v = p.Y(X((b + 0.5) / 16), Yy(k ? 0.97 : 0.03));
            if (v > 200) id[k] |= 1 << b;
            else if (v > 50) { *why = F("code block %d reads %d", b, v); return -1; }
        }
    if (id[0] != id[1]) { *why = F("torn frame: top %d, bottom %d", id[0], id[1]); return -1; }
    double bar = (Pattern::BarX(sw, uint32_t(id[0])) + sw / 32.0) / sw;
    for (double fy : {0.2, 0.5, 0.8}) {
        int v = p.Y(X(bar), Yy(fy));
        if (v < 225) { *why = F("bar missing in frame %d (%d)", id[0], v); return -1; }
        double other = bar < 0.5 ? bar + 0.4 : bar - 0.4;
        int e = 60 + int(100 * other);
        v = p.Y(X(other), Yy(fy));
        if (abs(v - e) > 3) { *why = F("ramp reads %d, expected %d", v, e); return -1; }
        for (int half = 0; half < 2; half++) {
            int u = p.U(X(half ? 0.75 : 0.25), Yy(fy)), w = p.V(X(half ? 0.75 : 0.25), Yy(fy));
            if (abs(u - (half ? 200 : 90)) > 2 || abs(w - (half ? 90 : 200)) > 2) { *why = F("chroma reads %d,%d", u, w); return -1; }
        }
    }
    if (r.x >= 4 || r.y >= 4) {
        const int ex = r.x >= 4 ? r.x / 2 : p.w / 2, ey = r.y >= 4 ? r.y / 2 : p.h / 2;
        const int ox = p.w - 1 - ex, oy = p.h - 1 - ey;
        if (p.Y(ex, ey) != 16 || p.U(ex, ey) != 128 || p.Y(ox, oy) != 16 || p.V(ox, oy) != 128) { *why = "letterbox is not black"; return -1; }
    }
    return id[0];
}

void SaveBmp(const std::wstring& path, const Picture& p) {
    FILE* f = _wfopen(path.c_str(), L"wb");
    if (!f) return;
    BITMAPFILEHEADER fh = {0x4D42, DWORD(54 + p.w * p.h * 4), 0, 0, 54};
    BITMAPINFOHEADER ih = {40, p.w, -p.h, 1, 32, BI_RGB, 0, 0, 0, 0, 0};
    fwrite(&fh, 14, 1, f);
    fwrite(&ih, 40, 1, f);
    auto c8 = [](double v) { return uint8_t(v < 0 ? 0 : v > 255 ? 255 : v + 0.5); };
    std::vector<uint8_t> row(size_t(p.w) * 4);
    for (int y = 0; y < p.h; y++) {
        for (int x = 0; x < p.w; x++) {
            double l = (p.Y(x, y) - 16) * 1.164384, u = p.U(x, y) - 128, v = p.V(x, y) - 128;
            row[size_t(x) * 4] = c8(l + 2.112402 * u);
            row[size_t(x) * 4 + 1] = c8(l - 0.213249 * u - 0.532909 * v);
            row[size_t(x) * 4 + 2] = c8(l + 1.792741 * v);
            row[size_t(x) * 4 + 3] = 255;
        }
        fwrite(row.data(), row.size(), 1, f);
    }
    fclose(f);
}

// ---------------------------------------------------------------- writer thread

void SleepUntil(HANDLE timer, LONGLONG t) {
    LONGLONG d = t - MFGetSystemTime();
    if (d <= 0) return;
    LARGE_INTEGER rel;
    rel.QuadPart = -d;
    SetWaitableTimer(timer, &rel, 0, nullptr, nullptr, FALSE);
    WaitForSingleObject(timer, 1000);
}

class Writer {
    HANDLE thread_ = nullptr;
    volatile LONG stop_ = 0;
    int w_, h_, fps_;
    static DWORD WINAPI Main(void* a) { static_cast<Writer*>(a)->Run(); return 0; }
    void Run() {
        HANDLE timer = CreateWaitableTimerExW(nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS);
        ShmWriter shm;
        LONGLONG next = MFGetSystemTime();
        for (uint32_t id = 1; !stop_; id++) {
            if (shm.Header() || shm.Open(PRINTIVO_SECTION_LOCAL)) {
                Pattern::Draw(shm.Begin(uint32_t(w_), uint32_t(h_)), w_, h_, id & 0xffff);
                shm.End();
                last = LONG(id & 0xffff);
            }
            next += 10000000 / fps_;
            if (next < MFGetSystemTime()) next = MFGetSystemTime();
            SleepUntil(timer, next);
        }
        CloseHandle(timer);
    }
public:
    volatile LONG last = 0;
    Writer(int w, int h, int fps) : w_(w), h_(h), fps_(fps) { thread_ = CreateThread(nullptr, 0, Main, this, 0, nullptr); }
    ~Writer() {
        InterlockedExchange(&stop_, 1);
        WaitForSingleObject(thread_, 5000);
        CloseHandle(thread_);
    }
};

// ---------------------------------------------------------------- the DLL, loaded like COM would

struct Dll {
    HMODULE mod = nullptr;
    LPFNGETCLASSOBJECT getClass = nullptr;
    LPFNCANUNLOADNOW canUnload = nullptr;
    Com<IClassFactory> factory;

    HRESULT Load() {
        wchar_t path[1024];
        DWORD n = GetModuleFileNameW(nullptr, path, ARRAYSIZE(path));
        while (n && path[n - 1] != L'\\') n--;
        std::wstring p(path, n);
        mod = LoadLibraryW((p + L"ZamineoVCam.dll").c_str());
        if (!mod) return HRESULT_FROM_WIN32(GetLastError());
        getClass = reinterpret_cast<LPFNGETCLASSOBJECT>(reinterpret_cast<void*>(GetProcAddress(mod, "DllGetClassObject")));
        canUnload = reinterpret_cast<LPFNCANUNLOADNOW>(reinterpret_cast<void*>(GetProcAddress(mod, "DllCanUnloadNow")));
        if (!getClass || !canUnload || !GetProcAddress(mod, "DllRegisterServer") || !GetProcAddress(mod, "DllUnregisterServer"))
            return E_NOINTERFACE;
        return getClass(CLSID_ZamineoVCam, __uuidof(IClassFactory), factory.PutVoid());
    }
    HRESULT Activate(IMFActivate** a) {
        HRESULT hr = factory->CreateInstance(nullptr, __uuidof(IMFActivate), reinterpret_cast<void**>(a));
        if (SUCCEEDED(hr)) hr = (*a)->SetUINT32(PRINTIVO_ATTR_LOCAL_SECTION, 1);
        return hr;
    }
    bool WaitIdle() {                                   // all objects and worker threads gone
        factory.Reset();                                // it counts as an object too
        bool idle = false;
        for (int i = 0; i < 200 && !idle; i++) {
            idle = canUnload() == S_OK;
            if (!idle) Sleep(10);
        }
        return SUCCEEDED(getClass(CLSID_ZamineoVCam, __uuidof(IClassFactory), factory.PutVoid())) && idle;
    }
} dll;

HRESULT NewSource(Com<IMFMediaSource>* src) {
    Com<IMFActivate> a;
    HRESULT hr = dll.Activate(a.Put());
    return SUCCEEDED(hr) ? a->ActivateObject(__uuidof(IMFMediaSource), src->PutVoid()) : hr;
}

struct Mode { bool yuy2; int w, h, fps; };

bool SameMode(IMFMediaType* t, const Mode& m) {
    GUID sub = {};
    UINT32 w = 0, h = 0, n = 0, d = 0;
    t->GetGUID(MF_MT_SUBTYPE, &sub);
    MFGetAttributeSize(t, MF_MT_FRAME_SIZE, &w, &h);
    MFGetAttributeRatio(t, MF_MT_FRAME_RATE, &n, &d);
    return sub == (m.yuy2 ? MFVideoFormat_YUY2 : MFVideoFormat_NV12) && int(w) == m.w && int(h) == m.h && d == 1 && int(n) == m.fps;
}

HRESULT ReadPicture(IMFSample* s, const Mode& m, Picture* p) {
    Com<IMFMediaBuffer> b;
    HRESULT hr = s->ConvertToContiguousBuffer(b.Put());
    BYTE* d = nullptr;
    DWORD n = 0;
    if (SUCCEEDED(hr)) hr = b->Lock(&d, nullptr, &n);
    if (FAILED(hr)) return hr;
    p->w = m.w;
    p->h = m.h;
    p->yuy2 = m.yuy2;
    size_t need = size_t(m.w) * m.h * (m.yuy2 ? 4 : 3) / 2;
    if (n == need) p->d.assign(d, d + n);
    else hr = MF_E_BUFFERTOOSMALL;
    b->Unlock();
    return hr;
}

// Reads frames through IMFSourceReader like an ordinary app.
void ReaderTest(const char* name, const Mode& m, int frames, int sw, int sh, int writerFps, const std::wstring& dump) {
    std::string why = "ok";
    Com<IMFMediaSource> src;
    Com<IMFSourceReader> rd;
    Com<IMFAttributes> at;
    Com<IMFMediaType> type;
    HRESULT hr = NewSource(&src);
    if (SUCCEEDED(hr)) hr = MFCreateAttributes(at.Put(), 1);
    if (SUCCEEDED(hr)) hr = at->SetUINT32(MF_READWRITE_DISABLE_CONVERTERS, TRUE);
    if (SUCCEEDED(hr)) hr = MFCreateSourceReaderFromMediaSource(src.Get(), at.Get(), rd.Put());
    if (FAILED(hr)) { g.Add(false, name, "open " + HrText(hr)); return; }
    const DWORD vs = DWORD(MF_SOURCE_READER_FIRST_VIDEO_STREAM);
    for (DWORD i = 0;; i++) {
        hr = rd->GetNativeMediaType(vs, i, type.Put());
        if (FAILED(hr) || SameMode(type.Get(), m)) break;
    }
    if (SUCCEEDED(hr)) hr = rd->SetStreamSelection(vs, TRUE);
    if (SUCCEEDED(hr)) hr = rd->SetCurrentMediaType(vs, nullptr, type.Get());
    if (FAILED(hr)) { g.Add(false, name, "type " + HrText(hr)); return; }

    Writer writer(sw, sh, writerFps);
    std::vector<LONGLONG> ts, at100;
    int warm = 0, last = -1, distinct = 0, maxLag = 0;
    Picture pic;
    bool ok = true;
    while (int(ts.size()) < frames && ok) {
        DWORD flags = 0;
        LONGLONG t = 0, dur = 0;
        Com<IMFSample> s;
        hr = rd->ReadSample(vs, 0, nullptr, &flags, &t, s.Put());
        LONGLONG now = MFGetSystemTime();
        if (FAILED(hr) || (flags & (MF_SOURCE_READERF_ERROR | MF_SOURCE_READERF_ENDOFSTREAM))) { ok = false; why = "ReadSample " + HrText(hr); break; }
        if (!s) continue;
        hr = ReadPicture(s.Get(), m, &pic);
        if (FAILED(hr)) { ok = false; why = "buffer " + HrText(hr); break; }
        std::string e;
        int lag = writer.last;
        int id = Verify(pic, sw, sh, &e);
        // Until the writer has found the new section the idle picture is correct.
        if (ts.empty() && id < 0 && warm < 60) { warm++; continue; }
        if (id < 0) { ok = false; why = e + F(" at sample %d", int(ts.size())); break; }
        if (id < last) { ok = false; why = F("frame %d after %d", id, last); break; }
        distinct += id != last;
        last = id;
        if (lag - id > maxLag) maxLag = lag - id;
        if (!ts.empty() && t <= ts.back()) { ok = false; why = "timestamps not increasing"; break; }
        if (FAILED(s->GetSampleDuration(&dur)) || llabs(dur - 10000000 / m.fps) > 2) { ok = false; why = "sample duration"; break; }
        if (llabs(now - t) > 1000000) { ok = false; why = F("timestamp is %.1f ms off the clock", Ms(now - t)); break; }
        ts.push_back(t);
        at100.push_back(now);
    }
    if (!dump.empty() && !pic.d.empty()) SaveBmp(dump, pic);
    if (ok) {
        double fps = 1e7 * double(ts.size() - 1) / double(ts.back() - ts.front()), longest = 0;
        for (size_t i = 1; i < ts.size(); i++) longest = longest > Ms(ts[i] - ts[i - 1]) ? longest : Ms(ts[i] - ts[i - 1]);
        why = F("%d samples, %.2f fps, longest gap %.1f ms, %d distinct frames, max lag %d", int(ts.size()), fps, longest, distinct, maxLag);
        // A writer slower than the camera sets the pace itself, that is wanted.
        double want = writerFps < m.fps && writerFps * 2 > m.fps ? writerFps : m.fps;
        if (fps < want * 0.96 || fps > want * 1.04 || longest > 2500.0 / m.fps) { ok = false; why += " (pacing)"; }
        if (writerFps >= m.fps && distinct < frames * 9 / 10) { ok = false; why += " (repeated frames)"; }
    }
    g.Add(ok, name, why);
}

// Idle picture: gradient corners and the ring.
void IdleTest(const std::wstring& dump) {
    Com<IMFMediaSource> src;
    Com<IMFSourceReader> rd;
    HRESULT hr = NewSource(&src);
    if (SUCCEEDED(hr)) hr = MFCreateSourceReaderFromMediaSource(src.Get(), nullptr, rd.Put());
    const DWORD vs = DWORD(MF_SOURCE_READER_FIRST_VIDEO_STREAM);
    if (SUCCEEDED(hr)) hr = rd->SetStreamSelection(vs, TRUE);
    Mode m = {false, 1920, 1080, 30};
    Picture p;
    for (int i = 0; SUCCEEDED(hr) && i < 5;) {
        DWORD flags = 0;
        Com<IMFSample> s;
        hr = rd->ReadSample(vs, 0, nullptr, &flags, nullptr, s.Put());
        if (SUCCEEDED(hr) && s) { hr = ReadPicture(s.Get(), m, &p); i++; }
    }
    if (FAILED(hr)) { g.Add(false, "idle picture", HrText(hr)); return; }
    if (!dump.empty()) SaveBmp(dump, p);
    int ringX = 960 + int(1080 * 0.13);
    int a = p.Y(5, 5), b = p.Y(1914, 1074), ring = p.Y(ringX, 540);
    bool ok = a >= 30 && a <= 33 && b >= 42 && b <= 47 && ring > 80 && p.U(5, 5) > 128;
    g.Add(ok, "idle picture", F("corner luma %d and %d, ring %d", a, b, ring));
}

// ---------------------------------------------------------------- frame server style use

class Token final : public IUnknown {                   // counts itself, to find lost tokens
    volatile LONG ref_ = 1;
public:
    static volatile LONG alive;
    int serial;
    explicit Token(int s) : serial(s) { InterlockedIncrement(&alive); }
    ~Token() { InterlockedDecrement(&alive); }
    STDMETHODIMP QueryInterface(REFIID r, void** p) override {
        if (r != __uuidof(IUnknown)) { *p = nullptr; return E_NOINTERFACE; }
        *p = this;
        AddRef();
        return S_OK;
    }
    STDMETHODIMP_(ULONG) AddRef() override { return ULONG(InterlockedIncrement(&ref_)); }
    STDMETHODIMP_(ULONG) Release() override { LONG n = InterlockedDecrement(&ref_); if (!n) delete this; return ULONG(n); }
};
volatile LONG Token::alive = 0;

HRESULT NextEvent(IMFMediaEventGenerator* from, DWORD timeoutMs, MediaEventType* met, Com<IMFMediaEvent>* ev) {
    ULONGLONG end = GetTickCount64() + timeoutMs;
    for (;;) {
        HRESULT hr = from->GetEvent(MF_EVENT_FLAG_NO_WAIT, ev->Put());
        if (SUCCEEDED(hr)) return (*ev)->GetType(met);
        if (hr != MF_E_NO_EVENTS_AVAILABLE || GetTickCount64() > end) return hr;
        Sleep(1);
    }
}

HRESULT SelectMode(IMFMediaSource* src, const Mode& m, Com<IMFPresentationDescriptor>* pd) {
    BOOL sel;
    Com<IMFStreamDescriptor> sd;
    Com<IMFMediaTypeHandler> h;
    HRESULT hr = src->CreatePresentationDescriptor(pd->Put());
    if (SUCCEEDED(hr)) hr = (*pd)->GetStreamDescriptorByIndex(0, &sel, sd.Put());
    if (SUCCEEDED(hr)) hr = sd->GetMediaTypeHandler(h.Put());
    DWORD n = 0;
    if (SUCCEEDED(hr)) hr = h->GetMediaTypeCount(&n);
    for (DWORD i = 0; SUCCEEDED(hr) && i < n; i++) {
        Com<IMFMediaType> t;
        hr = h->GetMediaTypeByIndex(i, t.Put());
        if (SUCCEEDED(hr) && SameMode(t.Get(), m)) {
            hr = h->SetCurrentMediaType(t.Get());
            return SUCCEEDED(hr) ? (*pd)->SelectStream(0) : hr;
        }
    }
    return FAILED(hr) ? hr : MF_E_INVALIDMEDIATYPE;
}

HRESULT StartSource(IMFMediaSource* src, const Mode& m, Com<IMFMediaStream2>* stream, MediaEventType expect) {
    Com<IMFPresentationDescriptor> pd;
    PROPVARIANT pos;
    PropVariantInit(&pos);
    HRESULT hr = SelectMode(src, m, &pd);
    if (SUCCEEDED(hr)) hr = src->Start(pd.Get(), nullptr, &pos);
    if (FAILED(hr)) return hr;
    MediaEventType met = MEUnknown;
    Com<IMFMediaEvent> ev;
    hr = NextEvent(src, 2000, &met, &ev);
    if (FAILED(hr) || met != expect) return FAILED(hr) ? hr : E_UNEXPECTED;
    PROPVARIANT v;
    PropVariantInit(&v);
    hr = ev->GetValue(&v);
    if (SUCCEEDED(hr) && v.vt == VT_UNKNOWN) hr = v.punkVal->QueryInterface(__uuidof(IMFMediaStream2), stream->PutVoid());
    PropVariantClear(&v);
    if (SUCCEEDED(hr)) hr = NextEvent(src, 2000, &met, &ev);
    if (SUCCEEDED(hr) && met != MESourceStarted) hr = E_UNEXPECTED;
    if (SUCCEEDED(hr)) hr = NextEvent(stream->Get(), 2000, &met, &ev);
    return SUCCEEDED(hr) && met != MEStreamStarted ? E_UNEXPECTED : hr;
}

void InterfaceTest() {
    Com<IMFActivate> act;
    Com<IMFMediaSource> src, again;
    HRESULT hr = dll.Activate(act.Put());
    if (SUCCEEDED(hr)) hr = act->ActivateObject(__uuidof(IMFMediaSource), src.PutVoid());
    if (FAILED(hr)) { g.Add(false, "interfaces", HrText(hr)); return; }
    std::string bad;
    auto need = [&](bool ok, const char* what) { if (!ok) { bad += bad.empty() ? "" : ", "; bad += what; } };
    Com<IMFMediaSourceEx> ex;
    Com<IMFGetService> gs;
    Com<ISimKsControl> ks;
    Com<IMFSampleAllocatorControl> ac;
    need(SUCCEEDED(src->QueryInterface(__uuidof(IMFMediaSourceEx), ex.PutVoid())), "IMFMediaSourceEx");
    need(SUCCEEDED(src->QueryInterface(__uuidof(IMFGetService), gs.PutVoid())), "IMFGetService");
    need(SUCCEEDED(src->QueryInterface(__uuidof(ISimKsControl), ks.PutVoid())), "IKsControl");
    need(SUCCEEDED(src->QueryInterface(__uuidof(IMFSampleAllocatorControl), ac.PutVoid())), "IMFSampleAllocatorControl");
    if (!bad.empty()) { g.Add(false, "interfaces", bad); return; }
    need(SUCCEEDED(act->ActivateObject(__uuidof(IMFMediaSource), again.PutVoid())) && again.Get() == src.Get(), "same source twice");
    need(act->ShutdownObject() == E_NOTIMPL && act->DetachObject() == E_NOTIMPL, "activate shutdown/detach");

    Com<IMFAttributes> sa, sa2, st;
    UINT32 v = 0;
    GUID cat = {};
    need(SUCCEEDED(ex->GetSourceAttributes(sa.Put())) && SUCCEEDED(ex->GetSourceAttributes(sa2.Put())) && sa.Get() == sa2.Get(), "source attributes by reference");
    need(sa && SUCCEEDED(sa->GetUINT32(PRINTIVO_ATTR_LOCAL_SECTION, &v)) && v == 1, "activation attributes copied");
    need(SUCCEEDED(ex->GetStreamAttributes(0, st.Put())), "stream attributes");
    if (st) {
        need(SUCCEEDED(st->GetGUID(PV_DEVICESTREAM_STREAM_CATEGORY, &cat)) && cat == PV_PINNAME_VIDEO_CAPTURE, "category");
        need(SUCCEEDED(st->GetUINT32(PV_DEVICESTREAM_STREAM_ID, &v)) && v == 0, "stream id");
        need(SUCCEEDED(st->GetUINT32(PV_DEVICESTREAM_FRAMESERVER_SHARED, &v)) && v == 1, "shared");
        need(SUCCEEDED(st->GetUINT32(PV_DEVICESTREAM_FRAMESOURCE_TYPES, &v)) && v == 1, "color");
        st.Reset();
    }
    need(ex->GetStreamAttributes(7, st.Put()) == MF_E_NOT_FOUND, "unknown stream id");
    // Each profile must accept what it promises (60 fps stays visible to ordinary apps).
    Com<IMFSensorProfileCollection> pc;
    Com<IMFPresentationDescriptor> pd;
    if (sa && SUCCEEDED(sa->GetUnknown(PV_DEVICEMFT_SENSORPROFILE_COLLECTION, __uuidof(IMFSensorProfileCollection), pc.PutVoid()))) {
        need(pc->GetProfileCount() == 2, "two profiles");
        for (int fps : {30, 60}) {
            Com<IMFStreamDescriptor> sd;
            Com<IMFMediaTypeHandler> h;
            Com<IMFMediaType> t;
            BOOL sel = FALSE;
            if (SUCCEEDED(SelectMode(src.Get(), {false, 1920, 1080, fps}, &pd)) && SUCCEEDED(pd->GetStreamDescriptorByIndex(0, &sel, sd.Put())) &&
                SUCCEEDED(sd->GetMediaTypeHandler(h.Put())) && SUCCEEDED(h->GetCurrentMediaType(t.Put())))
                for (DWORD i = 0; i < 2; i++) {
                    Com<IMFSensorProfile> p;
                    BOOL yes = FALSE;
                    SENSORPROFILEID id = {};
                    if (FAILED(pc->GetProfile(i, p.Put())) || FAILED(p->GetProfileId(&id)) || FAILED(p->IsMediaTypeSupported(0, t.Get(), &yes))) { need(false, "profile query"); continue; }
                    bool legacy = id.Type == PV_PROFILE_LEGACY;
                    need(!!yes == (legacy || fps >= 60), legacy ? "legacy profile" : "high frame rate profile");
                }
            else need(false, "media type list");
        }
    } else need(false, "sensor profiles");
    DWORD n = 0;
    MFSampleAllocatorUsage use = MFSampleAllocatorUsage_DoesNotAllocate;
    void* svc = nullptr;
    ULONG got = 9;
    SimKsIdentifier prop = {{0xC6E13370, 0x30AC, 0x11d0, {0xA1, 0x8C, 0x00, 0xA0, 0xC9, 0x11, 0x89, 0x56}}, 0, 1};
    need(SUCCEEDED(src->GetCharacteristics(&n)) && n == MFMEDIASOURCE_IS_LIVE, "live");
    need(SUCCEEDED(ac->GetAllocatorUsage(0, &n, &use)) && use == MFSampleAllocatorUsage_UsesProvidedAllocator, "allocator usage");
    need(gs->GetService(__uuidof(IUnknown), __uuidof(IUnknown), &svc) == MF_E_UNSUPPORTED_SERVICE, "service");
    need(ks->KsProperty(&prop, sizeof(prop), nullptr, 0, &got) == HRESULT_FROM_WIN32(ERROR_SET_NOT_FOUND), "ks property");
    need(src->Pause() == MF_E_INVALID_STATE_TRANSITION && src->Stop() == MF_E_INVALID_STATE_TRANSITION, "pause/stop when idle");
    need(SUCCEEDED(src->Shutdown()) && SUCCEEDED(src->Shutdown()), "shutdown twice");
    need(src->Pause() == MF_E_SHUTDOWN && src->GetCharacteristics(&n) == MF_E_SHUTDOWN && ex->GetSourceAttributes(sa2.Put()) == MF_E_SHUTDOWN, "calls after shutdown");
    need(SUCCEEDED(act->ActivateObject(__uuidof(IMFMediaSource), again.PutVoid())) && again.Get() != src.Get(), "new source after shutdown");
    if (again) again->Shutdown();
    g.Add(bad.empty(), "interfaces", bad.empty() ? "all present, attributes and profiles as required" : "wrong: " + bad);
}

// Repeated Start / Stop with a provided allocator, request tokens and changing formats.
void CycleTest(int cycles) {
    const Mode modes[] = {{false, 1920, 1080, 60}, {false, 1280, 720, 60}, {true, 640, 360, 60}, {false, 1080, 1920, 30}, {true, 1280, 720, 60}};
    Writer writer(1280, 720, 60);
    Com<IMFMediaSource> src;
    Com<IMFSampleAllocatorControl> ac;
    Com<IUnknown> alloc;
    Com<IMFMediaStream2> stream;
    HRESULT hr = NewSource(&src);
    if (SUCCEEDED(hr)) hr = src->QueryInterface(__uuidof(IMFSampleAllocatorControl), ac.PutVoid());
    if (SUCCEEDED(hr)) hr = MFCreateVideoSampleAllocatorEx(__uuidof(IUnknown), alloc.PutVoid());
    if (SUCCEEDED(hr)) hr = ac->SetDefaultAllocator(0, alloc.Get());
    std::string why;
    int samples = 0;
    LONGLONG last = 0;
    for (int c = 0; c < cycles && SUCCEEDED(hr) && why.empty(); c++) {
        const Mode& m = modes[c % 5];
        hr = StartSource(src.Get(), m, &stream, MENewStream);
        if (FAILED(hr)) { why = F("start %d: ", c) + HrText(hr); break; }
        for (int i = 0; i < 8 && SUCCEEDED(hr); i++) {
            Token* t = new Token(i);
            hr = stream->RequestSample(t);
            t->Release();
        }
        for (int i = 0; i < 4 && SUCCEEDED(hr) && why.empty(); i++) {
            MediaEventType met = MEUnknown;
            Com<IMFMediaEvent> ev;
            hr = NextEvent(stream.Get(), 2000, &met, &ev);
            if (FAILED(hr) || met != MEMediaSample) { why = F("cycle %d: event %d ", c, int(met)) + HrText(hr); break; }
            PROPVARIANT v;
            PropVariantInit(&v);
            ev->GetValue(&v);
            Com<IMFSample> s;
            Com<IUnknown> tok;
            if (v.vt != VT_UNKNOWN || FAILED(v.punkVal->QueryInterface(__uuidof(IMFSample), s.PutVoid())) ||
                FAILED(s->GetUnknown(PV_SAMPLE_TOKEN, __uuidof(IUnknown), tok.PutVoid())))
                why = "sample without token";
            else if (static_cast<Token*>(tok.Get())->serial != i) why = "tokens out of order";
            LONGLONG t = 0;
            Picture p;
            if (s && SUCCEEDED(s->GetSampleTime(&t)) && t <= last) why = "timestamps not increasing across restarts";
            last = t;
            if (s && FAILED(ReadPicture(s.Get(), m, &p))) why = "buffer size does not match the format";
            PropVariantClear(&v);
            samples++;
        }
        if (!why.empty() || FAILED(hr)) break;
        hr = src->Stop();
        MediaEventType met = MEUnknown;
        Com<IMFMediaEvent> ev;
        // Samples sent before Stop may still be queued, then exactly one MEStreamStopped.
        do hr = SUCCEEDED(hr) ? NextEvent(stream.Get(), 2000, &met, &ev) : hr; while (SUCCEEDED(hr) && met == MEMediaSample);
        if (FAILED(hr) || met != MEStreamStopped) { why = F("cycle %d: no MEStreamStopped ", c) + HrText(hr); break; }
        if (FAILED(NextEvent(src.Get(), 2000, &met, &ev)) || met != MESourceStopped) { why = "no MESourceStopped"; break; }
        if (stream->RequestSample(nullptr) != MF_E_INVALIDREQUEST) { why = "request accepted while stopped"; break; }
        ev.Reset();
        Sleep(20);
        if (stream->GetEvent(MF_EVENT_FLAG_NO_WAIT, ev.Put()) != MF_E_NO_EVENTS_AVAILABLE) { why = "event after stop"; break; }
        if (Token::alive) { why = F("%ld request tokens leaked", Token::alive); break; }
    }
    if (why.empty() && SUCCEEDED(hr)) {
        // Format change without Stop, then pause/resume through IMFMediaStream2.
        MF_STREAM_STATE st = MF_STREAM_STATE_STOPPED;
        hr = StartSource(src.Get(), modes[0], &stream, MENewStream);
        if (SUCCEEDED(hr)) hr = StartSource(src.Get(), modes[1], &stream, MEUpdatedStream);
        if (SUCCEEDED(hr)) hr = stream->SetStreamState(MF_STREAM_STATE_PAUSED);
        if (SUCCEEDED(hr) && stream->RequestSample(nullptr) != MF_E_INVALIDREQUEST) why = "request accepted while paused";
        if (SUCCEEDED(hr)) hr = stream->SetStreamState(MF_STREAM_STATE_RUNNING);
        if (SUCCEEDED(hr)) hr = stream->GetStreamState(&st);
        if (st != MF_STREAM_STATE_RUNNING) why = "stream state";
        if (SUCCEEDED(hr)) hr = stream->SetStreamState(MF_STREAM_STATE_STOPPED);
        if (SUCCEEDED(hr)) hr = stream->SetStreamState(MF_STREAM_STATE_RUNNING);
        if (SUCCEEDED(hr)) hr = stream->RequestSample(nullptr);
        MediaEventType met = MEUnknown;
        Com<IMFMediaEvent> ev;
        if (SUCCEEDED(hr)) hr = NextEvent(stream.Get(), 2000, &met, &ev);
        if (SUCCEEDED(hr) && met != MEMediaSample) why = "no sample after resume";
    }
    if (FAILED(hr) && why.empty()) why = HrText(hr);
    if (src) src->Shutdown();
    if (stream && stream->RequestSample(nullptr) != MF_E_SHUTDOWN) why = "stream alive after shutdown";
    g.Add(why.empty(), "start/stop cycles", why.empty() ? F("%d cycles, %d samples, 5 formats", cycles, samples) : why);
}

// The frame server may hand over an allocator that makes GPU textures.
void GpuAllocatorTest() {
    HMODULE lib = LoadLibraryExW(L"d3d11.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
    auto make = lib ? reinterpret_cast<PFN_D3D11_CREATE_DEVICE>(reinterpret_cast<void*>(GetProcAddress(lib, "D3D11CreateDevice"))) : nullptr;
    Com<ID3D11Device> dev;
    Com<ID3D10Multithread> mt;
    Com<IMFDXGIDeviceManager> mgr;
    Com<IMFVideoSampleAllocator> alloc;
    UINT reset = 0;
    HRESULT hr = make ? make(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr, D3D11_CREATE_DEVICE_VIDEO_SUPPORT, nullptr, 0, D3D11_SDK_VERSION, dev.Put(), nullptr, nullptr) : E_FAIL;
    if (FAILED(hr)) { g.Add(true, "GPU sample buffers", "skipped, no video-capable GPU device"); return; }
    if (SUCCEEDED(dev->QueryInterface(__uuidof(ID3D10Multithread), mt.PutVoid()))) mt->SetMultithreadProtected(TRUE);
    hr = MFCreateDXGIDeviceManager(&reset, mgr.Put());
    if (SUCCEEDED(hr)) hr = mgr->ResetDevice(dev.Get(), reset);
    if (SUCCEEDED(hr)) hr = MFCreateVideoSampleAllocatorEx(__uuidof(IMFVideoSampleAllocator), alloc.PutVoid());
    if (SUCCEEDED(hr)) hr = alloc->SetDirectXManager(mgr.Get());
    Writer writer(1920, 1080, 60);
    Com<IMFMediaSource> src;
    Com<IMFSampleAllocatorControl> ac;
    Com<IMFMediaStream2> stream;
    if (SUCCEEDED(hr)) hr = NewSource(&src);
    if (SUCCEEDED(hr)) hr = src->QueryInterface(__uuidof(IMFSampleAllocatorControl), ac.PutVoid());
    if (SUCCEEDED(hr)) hr = ac->SetDefaultAllocator(0, alloc.Get());
    std::string why;
    int good = 0;
    bool gpu = false;
    for (const Mode& m : {Mode{false, 1920, 1080, 60}, Mode{false, 1280, 720, 60}, Mode{true, 1920, 1080, 60}}) {
        if (SUCCEEDED(hr)) hr = StartSource(src.Get(), m, &stream, MENewStream);
        for (int i = 0; SUCCEEDED(hr) && why.empty() && i < 40; i++) {
            MediaEventType met = MEUnknown;
            Com<IMFMediaEvent> ev;
            Com<IMFSample> s;
            Com<IMFMediaBuffer> b;
            Com<IMFDXGIBuffer> dx;
            PROPVARIANT v;
            Picture p;
            hr = stream->RequestSample(nullptr);
            if (SUCCEEDED(hr)) hr = NextEvent(stream.Get(), 2000, &met, &ev);
            if (FAILED(hr) || met != MEMediaSample) { why = F("event %d ", int(met)) + HrText(hr); break; }
            ev->GetValue(&v);
            hr = v.punkVal->QueryInterface(__uuidof(IMFSample), s.PutVoid());
            PropVariantClear(&v);
            if (SUCCEEDED(hr)) hr = s->GetBufferByIndex(0, b.Put());
            if (SUCCEEDED(hr)) gpu |= SUCCEEDED(b->QueryInterface(__uuidof(IMFDXGIBuffer), dx.PutVoid()));
            if (SUCCEEDED(hr)) hr = ReadPicture(s.Get(), m, &p);
            if (FAILED(hr)) break;
            std::string e;
            if (Verify(p, 1920, 1080, &e) >= 0) good++;
            else if (i > 30) why = e;                       // the first ones may be the idle picture
        }
        if (SUCCEEDED(hr)) hr = src->Stop();
        MediaEventType met = MEUnknown;
        Com<IMFMediaEvent> ev;
        if (SUCCEEDED(hr)) hr = NextEvent(src.Get(), 2000, &met, &ev);              // MESourceStopped
        while (SUCCEEDED(hr) && met != MEStreamStopped) hr = NextEvent(stream.Get(), 2000, &met, &ev);
    }
    if (FAILED(hr) && why.empty()) why = HrText(hr);
    if (src) src->Shutdown();
    g.Add(why.empty(), "GPU sample buffers", why.empty() ? F("%d correct pictures, DXGI buffers: %s", good, gpu ? "yes" : "no") : why);
}

// Shutdown, stop, requests and event reads racing each other.
struct Race {
    Com<IMFMediaSource> src;
    Com<IMFMediaStream2> stream;
    volatile LONG stop = 0;
    static DWORD WINAPI Request(void* a) {
        Race& r = *static_cast<Race*>(a);
        while (!r.stop) {
            Token* t = new Token(0);
            r.stream->RequestSample(t);
            t->Release();
            if (rand() % 4 == 0) Sleep(0);
        }
        return 0;
    }
    static DWORD WINAPI Drain(void* a) {
        Race& r = *static_cast<Race*>(a);
        while (!r.stop) {
            Com<IMFMediaEvent> ev;
            if (FAILED(r.stream->GetEvent(MF_EVENT_FLAG_NO_WAIT, ev.Put()))) Sleep(0);
            Com<IMFMediaSource> parent;
            r.stream->GetMediaSource(parent.Put());
        }
        return 0;
    }
    static DWORD WINAPI Toggle(void* a) {
        Race& r = *static_cast<Race*>(a);
        for (int i = 0; !r.stop; i++) {
            r.stream->SetStreamState(i & 1 ? MF_STREAM_STATE_RUNNING : MF_STREAM_STATE_STOPPED);
            if (i % 3 == 0) Sleep(1);
        }
        return 0;
    }
};

void RaceTest(int rounds) {
    Writer writer(640, 360, 60);
    std::string why;
    int i = 0;
    for (; i < rounds && why.empty(); i++) {
        Race r;
        HRESULT hr = NewSource(&r.src);
        if (SUCCEEDED(hr)) hr = StartSource(r.src.Get(), {false, 640, 360, 60}, &r.stream, MENewStream);
        if (FAILED(hr)) { why = HrText(hr); break; }
        HANDLE t[4] = {CreateThread(nullptr, 0, Race::Request, &r, 0, nullptr), CreateThread(nullptr, 0, Race::Request, &r, 0, nullptr),
                       CreateThread(nullptr, 0, Race::Drain, &r, 0, nullptr), CreateThread(nullptr, 0, Race::Toggle, &r, 0, nullptr)};
        Sleep(DWORD(rand() % 25));
        // Odd rounds drop the source without Shutdown, which the DLL must survive as well.
        if (i & 1) r.src.Reset();
        else r.src->Shutdown();
        Sleep(1);
        InterlockedExchange(&r.stop, 1);
        if (WaitForMultipleObjects(4, t, TRUE, 10000) == WAIT_TIMEOUT) {      // deadlock: do not try to clean up
            g.Add(false, "shutdown races", F("hang in round %d", i));
            return;
        }
        for (HANDLE h : t) CloseHandle(h);
    }
    if (why.empty() && Token::alive) { Sleep(100); if (Token::alive) why = F("%ld request tokens leaked", Token::alive); }
    g.Add(why.empty(), "shutdown races", why.empty() ? F("%d rounds, 4 threads", rounds) : why);
}

// The shared memory is writable by user processes: garbage must never crash the service.
void HostileTest() {
    Com<IMFMediaSource> src;
    Com<IMFMediaStream2> stream;
    HRESULT hr = NewSource(&src);
    if (SUCCEEDED(hr)) hr = StartSource(src.Get(), {false, 1280, 720, 60}, &stream, MENewStream);
    ShmWriter shm;
    if (FAILED(hr) || !shm.Open(PRINTIVO_SECTION_LOCAL)) { g.Add(false, "hostile memory", HrText(hr)); return; }
    ShmHeader* h = shm.Header();
    const uint32_t dims[] = {0, 1, 15, 17, 1281, 4096, 4098, 0x7fffffff, 0x80000000u, 0xffffffffu};
    int got = 0;
    std::string why;
    for (int i = 0; i < 60 && why.empty(); i++) {
        ShmSlot& s = h->slot[i % 3];
        s.width = dims[i % 10];
        s.height = dims[(i / 3) % 10];
        s.seq = i % 4 == 0 ? 2 * i + 1 : 2 * i;
        h->latest = i % 5 == 0 ? 0x7fffffff : i % 7 == 0 ? -3 : i % 3 + 1;
        h->writerTick = i % 6 == 0 ? LONG64(0x8000000000000000ull) : LONG64(GetTickCount64());
        stream->RequestSample(nullptr);
        MediaEventType met = MEUnknown;
        Com<IMFMediaEvent> ev;
        hr = NextEvent(stream.Get(), 2000, &met, &ev);
        if (FAILED(hr) || met != MEMediaSample) why = F("no sample at step %d ", i) + HrText(hr);
        else got++;
    }
    memset(static_cast<void*>(h->slot), 0, sizeof(h->slot));
    h->latest = 0;
    h->writerTick = 0;
    src->Shutdown();
    g.Add(why.empty(), "hostile memory", why.empty() ? F("%d samples delivered from garbage headers", got) : why);
}

// The SIMD scaler must match plain floating point bilinear, for awkward sizes too.
void ScalerExact() {
    const struct { int sw, sh, dw, dh; } t[] = {{1280, 720, 1920, 1080}, {16, 16, 1920, 1080}, {18, 4096, 640, 360}, {1922, 1082, 640, 360},
                                                {854, 480, 1280, 720}, {1080, 1920, 1280, 720}, {4096, 18, 1080, 1920}, {1910, 1070, 1920, 1080}};
    std::string bad;
    for (const auto& c : t) {
        std::vector<uint8_t> a(FrameBytes(uint32_t(c.sw), uint32_t(c.sh)));
        for (size_t i = 0; i < a.size(); i++) a[i] = uint8_t(rand());
        // Heap blocks of the exact size: with SAN=address any overrun is caught.
        std::vector<uint8_t> b(FrameBytes(uint32_t(c.dw), uint32_t(c.dh)), 1);
        Scaler sc;
        Nv12Target o = {b.data(), c.dw, b.data() + size_t(c.dw) * c.dh, c.dw, c.dw, c.dh};
        FitRect r = Fit(c.sw, c.sh, c.dw, c.dh);
        if (!sc.Render(a.data(), c.sw, c.sh, o)) { bad += F("%dx%d failed; ", c.sw, c.sh); continue; }
        if (c.sw >= 2 * r.w && c.sh >= 2 * r.h && !(c.sw & 3) && !(c.sh & 3)) continue;   // goes through the box filter
        int worst = 0;
        for (int plane = 0; plane < 3; plane++) {
            const int ch = plane ? 2 : 1, div = ch, off = plane == 2;
            const int sw = c.sw / div, sh = c.sh / div, rw = r.w / div, rh = r.h / div;
            const uint8_t* s = a.data() + (plane ? size_t(c.sw) * c.sh : 0) + off;
            const uint8_t* d = b.data() + (plane ? size_t(c.dw) * c.dh : 0) + off + size_t(r.y / div) * c.dw + r.x;
            for (int y = 0; y < rh; y++)
                for (int x = 0; x < rw; x += 1 + (x > 40 && x < rw - 40 ? 6 : 0)) {
                    auto pos = [](int i, int sn, int dn, int* p) {
                        double q = (i + 0.5) * sn / dn - 0.5;
                        q = q < 0 ? 0 : q > sn - 1 ? sn - 1 : q;
                        *p = int(q) >= sn - 1 ? sn - 2 : int(q);
                        return q - *p;
                    };
                    int x0, y0;
                    double fx = pos(x, sw, rw, &x0), fy = pos(y, sh, rh, &y0);
                    auto at = [&](int xx, int yy) { return double(s[size_t(yy) * c.sw + size_t(xx) * ch]); };
                    double v = (at(x0, y0) * (1 - fx) + at(x0 + 1, y0) * fx) * (1 - fy) + (at(x0, y0 + 1) * (1 - fx) + at(x0 + 1, y0 + 1) * fx) * fy;
                    int e = abs(int(v + 0.5) - d[size_t(y) * c.dw + size_t(x) * ch]);
                    if (e > worst) worst = e;
                }
        }
        if (worst > 7) bad += F("%dx%d to %dx%d off by %d; ", c.sw, c.sh, c.dw, c.dh, worst);   // random noise: 6-bit weights
    }
    g.Add(bad.empty(), "scaler matches reference", bad.empty() ? "8 size pairs, noise input" : bad);
}

void ScalerSpeed() {
    const struct { int sw, sh, dw, dh; } t[] = {{1920, 1080, 1920, 1080}, {1280, 720, 1920, 1080}, {3840, 2160, 1280, 720}, {1920, 1080, 1080, 1920}};
    std::string s;
    double worst = 0;
    for (const auto& c : t) {
        std::vector<uint8_t> a(FrameBytes(uint32_t(c.sw), uint32_t(c.sh)), 100), b(FrameBytes(uint32_t(c.dw), uint32_t(c.dh)));
        Scaler sc;
        Nv12Target o = {b.data(), c.dw, b.data() + size_t(c.dw) * c.dh, c.dw, c.dw, c.dh};
        sc.Render(a.data(), c.sw, c.sh, o);
        LONGLONG t0 = MFGetSystemTime();
        for (int i = 0; i < 20; i++) sc.Render(a.data(), c.sw, c.sh, o);
        double ms = Ms(MFGetSystemTime() - t0) / 20;
        worst = ms > worst ? ms : worst;
        s += F("%s%dx%d to %dx%d %.2f ms", s.empty() ? "" : ", ", c.sw, c.sh, c.dw, c.dh, ms);
    }
#ifndef PRINTIVO_SAN
    g.Add(worst < 12, "scaler speed", s);
#endif
}

// "--read N": reads frames that another process writes (vcam --dry-run).
int ReadOnly(int frames) {
    Com<IMFMediaSource> src;
    Com<IMFSourceReader> rd;
    HRESULT hr = NewSource(&src);
    if (SUCCEEDED(hr)) hr = MFCreateSourceReaderFromMediaSource(src.Get(), nullptr, rd.Put());
    const DWORD vs = DWORD(MF_SOURCE_READER_FIRST_VIDEO_STREAM);
    if (SUCCEEDED(hr)) hr = rd->SetStreamSelection(vs, TRUE);
    Mode m = {false, 1920, 1080, 30};
    int n = 0, distinct = 0;
    LONGLONG first = 0, t = 0;
    uint64_t prev = 0;
    double luma = 0;
    while (SUCCEEDED(hr) && n < frames) {
        DWORD flags = 0;
        Com<IMFSample> s;
        Picture p;
        hr = rd->ReadSample(vs, 0, nullptr, &flags, &t, s.Put());
        if (FAILED(hr) || !s) continue;
        hr = ReadPicture(s.Get(), m, &p);
        if (FAILED(hr)) break;
        uint64_t hash = 1469598103934665603ull, sum = 0;
        for (size_t i = 0; i < p.d.size(); i += 101) { hash = (hash ^ p.d[i]) * 1099511628211ull; if (i < size_t(p.w) * p.h) sum += p.d[i]; }
        distinct += hash != prev;
        prev = hash;
        luma = double(sum) / (double(p.w) * p.h / 101);
        if (!n++) first = t;
    }
    PrintLine(F("{\"event\":\"read\",\"ok\":%s,\"frames\":%d,\"fps\":%.2f,\"distinct\":%d,\"lastLuma\":%.1f}", SUCCEEDED(hr) ? "true" : "false", n,
                n > 1 ? 1e7 * (n - 1) / double(t - first) : 0.0, distinct, luma));
    return SUCCEEDED(hr) ? 0 : 1;
}

} // namespace

int CmdSelfTest(int argc, wchar_t** argv) {
    std::wstring dump;
    int readOnly = 0;
    for (int i = 0; i + 1 < argc; i += 2) {
        if (!wcscmp(argv[i], L"--dump")) dump = std::wstring(argv[i + 1]) + L"\\";
        if (!wcscmp(argv[i], L"--read")) readOnly = _wtoi(argv[i + 1]);
    }
    HRESULT hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    if (SUCCEEDED(hr)) hr = MFStartup(MF_VERSION, MFSTARTUP_FULL);
    if (SUCCEEDED(hr)) hr = dll.Load();
    if (FAILED(hr)) { PrintError("selftest", hr, "ZamineoVCam.dll next to this exe did not load"); return 1; }
    if (readOnly > 0) return ReadOnly(readOnly);

    auto file = [&](const wchar_t* n) { return dump.empty() ? std::wstring() : dump + n; };
    InterfaceTest();
    IdleTest(file(L"idle.bmp"));
    ReaderTest("NV12 1920x1080@30, same size", {false, 1920, 1080, 30}, 90, 1920, 1080, 60, file(L"nv12_1080p.bmp"));
    ReaderTest("NV12 1280x720@30, scaled down", {false, 1280, 720, 30}, 90, 1920, 1080, 60, L"");
    ReaderTest("NV12 1920x1080@60", {false, 1920, 1080, 60}, 120, 1920, 1080, 60, L"");
    ReaderTest("NV12 1920x1080@30, writer 24 fps", {false, 1920, 1080, 30}, 60, 1280, 720, 24, L"");
    ReaderTest("NV12 1080x1920@30, letterbox", {false, 1080, 1920, 30}, 30, 1920, 1080, 60, file(L"nv12_vertical.bmp"));
    ReaderTest("NV12 640x360@30, pillarbox", {false, 640, 360, 30}, 30, 1080, 1920, 60, L"");
    ReaderTest("YUY2 1920x1080@30, scaled up", {true, 1920, 1080, 30}, 30, 1280, 720, 60, file(L"yuy2_1080p.bmp"));
    CycleTest(25);
    GpuAllocatorTest();
    HostileTest();
    g.Add(dll.WaitIdle(), "all objects released");
    DWORD h0 = 0, h1 = 0;
    auto privateKb = [] {
        PROCESS_MEMORY_COUNTERS_EX m = {};
        GetProcessMemoryInfo(GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&m), sizeof(m));
        return long(m.PrivateUsage / 1024);
    };
    RaceTest(20);                                       // warm-up, so caches do not count as leaks
    dll.WaitIdle();
    Sleep(200);
    GetProcessHandleCount(GetCurrentProcess(), &h0);
    long m0 = privateKb();
    RaceTest(100);
    bool idle = dll.WaitIdle();
    Sleep(200);
    GetProcessHandleCount(GetCurrentProcess(), &h1);
    long m1 = privateKb();
#ifdef PRINTIVO_SAN
    m1 = m0;                                            // the checker keeps freed memory on purpose
#endif
    g.Add(idle && h1 <= h0 + 5 && m1 - m0 < 8192, "no leaks after 100 activations", F("handles %lu to %lu, private memory %ld to %ld KB", h0, h1, m0, m1));
    ScalerExact();
    ScalerSpeed();
    bool unload = dll.WaitIdle();
    dll.factory.Reset();
    unload = unload && dll.canUnload() == S_OK && FreeLibrary(dll.mod);
    Sleep(50);
    g.Add(unload && !GetModuleHandleW(L"ZamineoVCam.dll"), "DLL unloads");

    PrintLine(std::string("{\"event\":\"selftest\",\"ok\":") + (g.failed ? "false" : "true") + ",\"passed\":" + std::to_string(g.passed) +
              ",\"failed\":" + std::to_string(g.failed) + ",\"results\":[" + g.items + "]}");
    return g.failed ? 1 : 0;
}
