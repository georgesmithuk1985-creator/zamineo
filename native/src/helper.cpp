// ZamineoCamera.exe: entry point and the "vcam" subcommand.
#include <initguid.h>
#include "common.h"
#include "mfextra.h"
#include "shared.h"
#include "shm.h"
#include <shlobj.h>
#include <knownfolders.h>
#include <stdio.h>
#include <wchar.h>

using namespace printivo;

std::string Utf8(const wchar_t* s) {
    if (!s || !*s) return {};
    int n = WideCharToMultiByte(CP_UTF8, 0, s, -1, nullptr, 0, nullptr, nullptr);
    if (n <= 1) return {};
    std::string r(size_t(n), '\0');
    WideCharToMultiByte(CP_UTF8, 0, s, -1, &r[0], n, nullptr, nullptr);
    r.resize(size_t(n) - 1);
    return r;
}

std::string JsonString(const std::string& s) {
    std::string r = "\"";
    for (char ch : s) {
        unsigned char c = static_cast<unsigned char>(ch);
        if (c == '"' || c == '\\') { r += '\\'; r += ch; }
        else if (c < 0x20 || c == 0x7f) { char b[8]; snprintf(b, sizeof(b), "\\u%04x", c); r += b; }
        else r += ch;
    }
    return r + "\"";
}

std::string HrText(HRESULT hr) {
    char b[16];
    snprintf(b, sizeof(b), "0x%08lx", static_cast<unsigned long>(hr));
    return b;
}

static void WriteAll(HANDLE h, const std::string& s) {
    static SRWLOCK lock = SRWLOCK_INIT;
    AcquireSRWLockExclusive(&lock);
    for (size_t at = 0; at < s.size();) {
        DWORD n = 0;
        if (!WriteFile(h, s.data() + at, DWORD(s.size() - at), &n, nullptr) || !n) break;
        at += n;
    }
    ReleaseSRWLockExclusive(&lock);
}

void PrintLine(const std::string& json) { WriteAll(GetStdHandle(STD_OUTPUT_HANDLE), json + "\n"); }

void PrintError(const char* stage, HRESULT hr, const char* message, HANDLE to) {
    WriteAll(to ? to : GetStdHandle(STD_OUTPUT_HANDLE),
             std::string("{\"event\":\"error\",\"stage\":") + JsonString(stage) + ",\"hr\":\"" + HrText(hr) +
                 "\",\"message\":" + JsonString(message) + "}\n");
}

// ---------------------------------------------------------------- vcam

namespace {

#pragma pack(push, 1)
struct PipeHeader { char magic[4]; uint32_t width, height, byteLength; };
#pragma pack(pop)
static_assert(sizeof(PipeHeader) == 16, "pipe header");

bool IsRegistered() {
    wchar_t path[1024] = L"";
    DWORD bytes = sizeof(path);
    LSTATUS e = RegGetValueW(HKEY_LOCAL_MACHINE, L"Software\\Classes\\CLSID\\" PRINTIVO_CLSID_STRING L"\\InprocServer32",
                             nullptr, RRF_RT_REG_SZ | RRF_SUBKEY_WOW6464KEY, nullptr, path, &bytes);
    return e == ERROR_SUCCESS && GetFileAttributesW(path) != INVALID_FILE_ATTRIBUTES;
}

struct Feed {
    const wchar_t* section = PRINTIVO_SECTION_GLOBAL;
    ShmWriter shm;                       // used by the pipe thread
    const char* error = nullptr;         // protocol error text, set before the thread ends
    uint64_t frames = 0, published = 0;
};

enum class ReadResult { kOk, kEof, kPartial };

ReadResult ReadExact(HANDLE in, void* to, uint32_t bytes) {
    uint8_t* p = static_cast<uint8_t*>(to);
    uint32_t got = 0;
    while (got < bytes) {
        DWORD n = 0;
        if (!ReadFile(in, p + got, bytes - got, &n, nullptr) || !n) return got ? ReadResult::kPartial : ReadResult::kEof;
        got += n;
    }
    return ReadResult::kOk;
}

DWORD WINAPI PipeThread(void* arg) {
    Feed& f = *static_cast<Feed*>(arg);
    HANDLE in = GetStdHandle(STD_INPUT_HANDLE);
    uint8_t* spare = nullptr;            // frames are drained here until the section exists
    ULONGLONG nextTry = 0;
    for (;;) {
        PipeHeader h;
        ReadResult r = ReadExact(in, &h, sizeof(h));
        if (r != ReadResult::kOk) break;
        if (memcmp(h.magic, "PVF1", 4) != 0) { f.error = "bad magic, expected PVF1"; break; }
        if (!ValidFrame(h.width, h.height)) { f.error = "frame size not supported (even, 16..4096, max 3840x2160 pixels)"; break; }
        if (h.byteLength != FrameBytes(h.width, h.height)) { f.error = "byteLength must be width*height*3/2 (NV12)"; break; }
        if (!f.shm.Header() && GetTickCount64() >= nextTry) {
            // A failed open costs microseconds; four tries a second keep the first picture quick.
            f.shm.Open(f.section);
            nextTry = GetTickCount64() + 250;
        }
        // The frame goes from the pipe straight into the free slot, without an extra copy.
        uint8_t* slot = f.shm.Begin(h.width, h.height);
        uint8_t* to = slot;
        if (!to) {
            if (!spare) spare = static_cast<uint8_t*>(malloc(kSlotBytes));
            if (!spare) { f.error = "out of memory"; break; }
            to = spare;
        }
        if (ReadExact(in, to, h.byteLength) != ReadResult::kOk) break;
        f.frames++;
        if (slot) { f.shm.End(); f.published++; }
    }
    free(spare);
    return 0;
}

struct Monitor {
    const wchar_t* section;
    HANDLE stop;
    // Reports whether an app is taking frames, from the timestamp the DLL leaves.
    static DWORD WINAPI Run(void* arg) {
        Monitor& m = *static_cast<Monitor*>(arg);
        ShmWriter shm;                   // own mapping, only read here
        bool inUse = false;
        while (WaitForSingleObject(m.stop, 200) == WAIT_TIMEOUT) {
            if (!shm.Header() && !shm.Open(m.section)) continue;
            const ShmHeader* h = shm.Header();
            bool now = TickFresh(h->consumerTick, 1000);
            if (now == inUse) continue;
            inUse = now;
            if (now) {
                char b[128];
                snprintf(b, sizeof(b), "{\"event\":\"in-use\",\"value\":true,\"width\":%ld,\"height\":%ld,\"fps\":%ld}",
                         h->consumerWidth, h->consumerHeight, h->consumerFps);
                PrintLine(b);
            } else {
                PrintLine("{\"event\":\"in-use\",\"value\":false}");
            }
        }
        if (inUse) PrintLine("{\"event\":\"in-use\",\"value\":false}");
        return 0;
    }
};

HRESULT CreateCamera(const wchar_t* name, IMFVirtualCamera** out) {
    HMODULE m = LoadLibraryExW(L"mfsensorgroup.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!m) return HRESULT_FROM_WIN32(GetLastError());
    auto create = reinterpret_cast<PFN_MFCreateVirtualCamera>(
        reinterpret_cast<void*>(GetProcAddress(m, "MFCreateVirtualCamera")));
    if (!create) return HRESULT_FROM_WIN32(ERROR_OLD_WIN_VERSION);     // Windows 10
    // software source, session lifetime, current user
    return create(0, 0, 0, name, PRINTIVO_CLSID_STRING, nullptr, 0, out);
}

} // namespace

int CmdVcam(int argc, wchar_t** argv) {
    const wchar_t* name = L"Zamineo Camera";
    bool dry = false;
    for (int i = 0; i < argc; i++) {
        if (!wcscmp(argv[i], L"--name") && i + 1 < argc) name = argv[++i];
        else if (!wcscmp(argv[i], L"--dry-run")) dry = true;           // no camera, "Local\" section, for tests
        else { PrintError("args", E_INVALIDARG, "usage: vcam [--name \"Zamineo Camera\"]"); return 2; }
    }
    if (!*name) name = L"Zamineo Camera";
    if (!dry && !IsRegistered()) {
        PrintLine("{\"event\":\"not-registered\"}");
        return 3;
    }

    HRESULT hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    if (SUCCEEDED(hr)) hr = MFStartup(MF_VERSION, MFSTARTUP_LITE);
    if (FAILED(hr)) { PrintError("startup", hr, "Media Foundation did not start"); return 4; }

    static Feed feed;
    feed.section = dry ? PRINTIVO_SECTION_LOCAL : PRINTIVO_SECTION_GLOBAL;
    // Start draining stdin now, so the app is not blocked while the camera is created.
    HANDLE pipe = CreateThread(nullptr, 0, PipeThread, &feed, 0, nullptr);
    if (!pipe) { PrintError("startup", HRESULT_FROM_WIN32(GetLastError()), "no thread"); return 4; }

    Com<IMFVirtualCamera> cam;
    if (!dry) {
        hr = CreateCamera(name, cam.Put());
        if (FAILED(hr)) {
            PrintError("create", hr, hr == E_ACCESSDENIED ? "camera access is turned off in Windows privacy settings"
                                                          : "MFCreateVirtualCamera failed");
            return 4;
        }
        hr = cam->Start(nullptr);
        if (FAILED(hr)) {
            PrintError("start", hr, "the virtual camera did not start (can the camera service read ZamineoVCam.dll?)");
            cam->Remove();
            cam->Shutdown();
            return 4;
        }
    }
    PrintLine("{\"event\":\"ready\"}");

    Monitor mon = {feed.section, CreateEventW(nullptr, TRUE, FALSE, nullptr)};
    HANDLE monThread = mon.stop ? CreateThread(nullptr, 0, Monitor::Run, &mon, 0, nullptr) : nullptr;

    WaitForSingleObject(pipe, INFINITE);     // until stdin closes
    CloseHandle(pipe);
    if (cam) {
        cam->Stop();
        cam->Remove();
        cam->Shutdown();
        cam.Reset();
    }
    if (monThread) {
        SetEvent(mon.stop);
        WaitForSingleObject(monThread, 2000);
        CloseHandle(monThread);
    }
    int code = 0;
    if (feed.error) {
        PrintError("stdin", E_INVALIDARG, feed.error);
        code = 5;
    }
    if (dry)
        PrintLine("{\"event\":\"stats\",\"frames\":" + std::to_string(feed.frames) +
                  ",\"published\":" + std::to_string(feed.published) + "}");
    MFShutdown();
    CoUninitialize();
    return code;
}

// Runs with administrator rights: puts the camera where the Windows camera services may read it, or takes it away again.
static int CmdInstall(bool on) {
    wchar_t own[1024], folder[600], file[700], old[700];
    DWORD n = GetModuleFileNameW(nullptr, own, ARRAYSIZE(own));
    if (!n || n >= ARRAYSIZE(own)) return 1;
    wchar_t* cut = wcsrchr(own, L'\\');
    if (!cut || cut - own > 900) return 1;
    wcscpy(cut + 1, L"ZamineoVCam.dll");
    PWSTR base = nullptr;                                  // from Windows, never from the environment of the caller
    HRESULT hr = SHGetKnownFolderPath(FOLDERID_ProgramFiles, 0, nullptr, &base);
    if (FAILED(hr) || wcslen(base) > 500) { PrintError("folder", hr, "no program folder"); return 1; }
    swprintf(folder, ARRAYSIZE(folder), L"%ls\\Zamineo Camera", base);
    CoTaskMemFree(base);
    swprintf(file, ARRAYSIZE(file), L"%ls\\ZamineoVCam.dll", folder);
    swprintf(old, ARRAYSIZE(old), L"%ls.old", file);
    if (on) {
        if (!CreateDirectoryW(folder, nullptr) && GetLastError() != ERROR_ALREADY_EXISTS) { PrintError("folder", HRESULT_FROM_WIN32(GetLastError()), "could not create the folder"); return 1; }
        MoveFileExW(file, old, MOVEFILE_REPLACE_EXISTING);   // a file in use can be renamed, not overwritten
        if (!CopyFileW(own, file, FALSE)) {
            PrintError("copy", HRESULT_FROM_WIN32(GetLastError()), "could not copy the camera file");
            MoveFileExW(old, file, MOVEFILE_REPLACE_EXISTING);
            return 1;
        }
    }
    hr = E_FAIL;
    if (HMODULE m = LoadLibraryExW(file, nullptr, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32)) {
        auto call = reinterpret_cast<HRESULT(STDAPICALLTYPE*)()>(reinterpret_cast<void*>(GetProcAddress(m, on ? "DllRegisterServer" : "DllUnregisterServer")));
        if (call) hr = call();
        FreeLibrary(m);
    }
    if (FAILED(hr)) { PrintError("register", hr, "Windows did not accept the camera"); return 1; }
    if (!on && !DeleteFileW(file)) MoveFileExW(file, nullptr, MOVEFILE_DELAY_UNTIL_REBOOT);
    if (!DeleteFileW(old) && GetLastError() != ERROR_FILE_NOT_FOUND) MoveFileExW(old, nullptr, MOVEFILE_DELAY_UNTIL_REBOOT);
    if (!on) RemoveDirectoryW(folder);
    PrintLine(on ? "{\"event\":\"installed\"}" : "{\"event\":\"removed\"}");
    return 0;
}

int wmain(int argc, wchar_t** argv) {
    const wchar_t* cmd = argc > 1 ? argv[1] : L"";
    if (!wcscmp(cmd, L"vcam")) return CmdVcam(argc - 2, argv + 2);
    if (!wcscmp(cmd, L"install")) return CmdInstall(true);
    if (!wcscmp(cmd, L"uninstall")) return CmdInstall(false);
    if (!wcscmp(cmd, L"selftest")) return CmdSelfTest(argc - 2, argv + 2);
    PrintError("args", E_INVALIDARG, "usage: ZamineoCamera vcam|install|uninstall|selftest");
    return 2;
}
