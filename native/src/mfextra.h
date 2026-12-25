// Media Foundation pieces that the MinGW headers do not have. GUIDs and vtable
// orders were checked against Microsoft's win32metadata (windows-rs) and Learn.
#pragma once
#include <windows.h>
#include <unknwn.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mferror.h>

template <class T> class Com {
    T* p_ = nullptr;
public:
    Com() = default;
    Com(const Com&) = delete;
    Com& operator=(const Com&) = delete;
    ~Com() { Reset(); }
    void Reset() { T* p = p_; p_ = nullptr; if (p) p->Release(); }
    T* Get() const { return p_; }
    T* operator->() const { return p_; }
    explicit operator bool() const { return p_ != nullptr; }
    T** Put() { Reset(); return &p_; }
    void** PutVoid() { return reinterpret_cast<void**>(Put()); }
    void Set(T* p) { if (p) p->AddRef(); T* o = p_; p_ = p; if (o) o->Release(); }
    void Attach(T* p) { Reset(); p_ = p; }
    T* Detach() { T* p = p_; p_ = nullptr; return p; }
    void Swap(Com& o) { T* p = p_; p_ = o.p_; o.p_ = p; }
};

enum MFSampleAllocatorUsage {
    MFSampleAllocatorUsage_UsesProvidedAllocator = 0,
    MFSampleAllocatorUsage_UsesCustomAllocator = 1,
    MFSampleAllocatorUsage_DoesNotAllocate = 2
};

MIDL_INTERFACE("c5bc37d6-75c7-46a1-a132-81b5f723c20f")
IMFMediaStream2 : public IMFMediaStream {
    virtual HRESULT STDMETHODCALLTYPE SetStreamState(MF_STREAM_STATE value) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetStreamState(MF_STREAM_STATE* value) = 0;
};
__CRT_UUID_DECL(IMFMediaStream2, 0xc5bc37d6, 0x75c7, 0x46a1, 0xa1, 0x32, 0x81, 0xb5, 0xf7, 0x23, 0xc2, 0x0f)

MIDL_INTERFACE("da62b958-3a38-4a97-bd27-149c640c0771")
IMFSampleAllocatorControl : public IUnknown {
    virtual HRESULT STDMETHODCALLTYPE SetDefaultAllocator(DWORD dwOutputStreamID, IUnknown* pAllocator) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetAllocatorUsage(DWORD dwOutputStreamID, DWORD* pdwInputStreamID,
                                                       MFSampleAllocatorUsage* peUsage) = 0;
};
__CRT_UUID_DECL(IMFSampleAllocatorControl, 0xda62b958, 0x3a38, 0x4a97, 0xbd, 0x27, 0x14, 0x9c, 0x64, 0x0c, 0x07, 0x71)

struct SENSORPROFILEID { GUID Type; UINT32 Index; UINT32 Unused; };

MIDL_INTERFACE("22f765d1-8dab-4107-846d-56baf72215e7")
IMFSensorProfile : public IUnknown {
    virtual HRESULT STDMETHODCALLTYPE GetProfileId(SENSORPROFILEID* pId) = 0;
    virtual HRESULT STDMETHODCALLTYPE AddProfileFilter(UINT32 StreamId, LPCWSTR wzFilterSetString) = 0;
    virtual HRESULT STDMETHODCALLTYPE IsMediaTypeSupported(UINT32 StreamId, IMFMediaType* pMediaType, BOOL* pfSupported) = 0;
    virtual HRESULT STDMETHODCALLTYPE AddBlockedControl(LPCWSTR wzBlockedControl) = 0;
};
__CRT_UUID_DECL(IMFSensorProfile, 0x22f765d1, 0x8dab, 0x4107, 0x84, 0x6d, 0x56, 0xba, 0xf7, 0x22, 0x15, 0xe7)

MIDL_INTERFACE("c95ea55b-0187-48be-9353-8d2507662351")
IMFSensorProfileCollection : public IUnknown {
    virtual DWORD STDMETHODCALLTYPE GetProfileCount() = 0;
    virtual HRESULT STDMETHODCALLTYPE GetProfile(DWORD Index, IMFSensorProfile** ppProfile) = 0;
    virtual HRESULT STDMETHODCALLTYPE AddProfile(IMFSensorProfile* pProfile) = 0;
    virtual HRESULT STDMETHODCALLTYPE FindProfile(SENSORPROFILEID* ProfileId, IMFSensorProfile** ppProfile) = 0;
    virtual void STDMETHODCALLTYPE RemoveProfileByIndex(DWORD Index) = 0;
    virtual void STDMETHODCALLTYPE RemoveProfile(SENSORPROFILEID* ProfileId) = 0;
};
__CRT_UUID_DECL(IMFSensorProfileCollection, 0xc95ea55b, 0x0187, 0x48be, 0x93, 0x53, 0x8d, 0x25, 0x07, 0x66, 0x23, 0x51)

// ks.h cannot be mixed freely with the audio headers, so the few KS items are here.
struct SimKsIdentifier { GUID Set; ULONG Id; ULONG Flags; };
MIDL_INTERFACE("28f54685-06fd-11d2-b27a-00a0c9223196")
ISimKsControl : public IUnknown {      // = IKsControl
    virtual HRESULT STDMETHODCALLTYPE KsProperty(SimKsIdentifier* Property, ULONG PropertyLength, void* Data,
                                                 ULONG DataLength, ULONG* BytesReturned) = 0;
    virtual HRESULT STDMETHODCALLTYPE KsMethod(SimKsIdentifier* Method, ULONG MethodLength, void* Data,
                                               ULONG DataLength, ULONG* BytesReturned) = 0;
    virtual HRESULT STDMETHODCALLTYPE KsEvent(SimKsIdentifier* Event, ULONG EventLength, void* Data,
                                              ULONG DataLength, ULONG* BytesReturned) = 0;
};
__CRT_UUID_DECL(ISimKsControl, 0x28f54685, 0x06fd, 0x11d2, 0xb2, 0x7a, 0x00, 0xa0, 0xc9, 0x22, 0x31, 0x96)

MIDL_INTERFACE("1c08a864-ef6c-4c75-af59-5f2d68da9563")
IMFVirtualCamera : public IMFAttributes {
    virtual HRESULT STDMETHODCALLTYPE AddDeviceSourceInfo(LPCWSTR DeviceSourceInfo) = 0;
    virtual HRESULT STDMETHODCALLTYPE AddProperty(const void* pKey, ULONG Type, const BYTE* pbData, ULONG cbData) = 0;
    virtual HRESULT STDMETHODCALLTYPE AddRegistryEntry(LPCWSTR EntryName, LPCWSTR SubkeyPath, DWORD dwRegType,
                                                       const BYTE* pbData, ULONG cbData) = 0;
    virtual HRESULT STDMETHODCALLTYPE Start(IMFAsyncCallback* pCallback) = 0;
    virtual HRESULT STDMETHODCALLTYPE Stop() = 0;
    virtual HRESULT STDMETHODCALLTYPE Remove() = 0;
    virtual HRESULT STDMETHODCALLTYPE GetMediaSource(IMFMediaSource** ppMediaSource) = 0;
    virtual HRESULT STDMETHODCALLTYPE SendCameraProperty(REFGUID propertySet, ULONG propertyId, ULONG propertyFlags,
                                                         void* propertyPayload, ULONG propertyPayloadLength,
                                                         void* data, ULONG dataLength, ULONG* dataWritten) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateSyncEvent(REFGUID kseventSet, ULONG kseventId, ULONG kseventFlags,
                                                      HANDLE eventHandle, IUnknown** cameraSyncObject) = 0;
    virtual HRESULT STDMETHODCALLTYPE CreateSyncSemaphore(REFGUID kseventSet, ULONG kseventId, ULONG kseventFlags,
                                                          HANDLE semaphoreHandle, LONG semaphoreAdjustment,
                                                          IUnknown** cameraSyncObject) = 0;
    virtual HRESULT STDMETHODCALLTYPE Shutdown() = 0;
};
__CRT_UUID_DECL(IMFVirtualCamera, 0x1c08a864, 0xef6c, 0x4c75, 0xaf, 0x59, 0x5f, 0x2d, 0x68, 0xda, 0x95, 0x63)

typedef HRESULT(WINAPI* PFN_MFCreateVirtualCamera)(int type, int lifetime, int access, LPCWSTR friendlyName,
                                                   LPCWSTR sourceId, const GUID* categories, ULONG categoryCount,
                                                   IMFVirtualCamera** virtualCamera);
typedef HRESULT(WINAPI* PFN_MFCreateSensorProfileCollection)(IMFSensorProfileCollection**);
typedef HRESULT(WINAPI* PFN_MFCreateSensorProfile)(REFGUID type, UINT32 index, LPCWSTR constraints, IMFSensorProfile**);

#define PV_GUID(name, l, w1, w2, b1, b2, b3, b4, b5, b6, b7, b8) \
    static const GUID name = {l, w1, w2, {b1, b2, b3, b4, b5, b6, b7, b8}}
PV_GUID(PV_PINNAME_VIDEO_CAPTURE, 0xfb6c4281, 0x0353, 0x11d1, 0x90, 0x5f, 0x00, 0x00, 0xc0, 0xcc, 0x16, 0xba);
PV_GUID(PV_DEVICESTREAM_STREAM_CATEGORY, 0x2939e7b8, 0xa62e, 0x4579, 0xb6, 0x74, 0xd4, 0x07, 0x3d, 0xfa, 0xbb, 0xba);
PV_GUID(PV_DEVICESTREAM_STREAM_ID, 0x11bd5120, 0xd124, 0x446b, 0x88, 0xe6, 0x17, 0x06, 0x02, 0x57, 0xff, 0xf9);
PV_GUID(PV_DEVICESTREAM_FRAMESERVER_SHARED, 0x1cb378e9, 0xb279, 0x41d4, 0xaf, 0x97, 0x34, 0xa2, 0x43, 0xe6, 0x83, 0x20);
PV_GUID(PV_DEVICESTREAM_FRAMESOURCE_TYPES, 0x17145fd1, 0x1b2b, 0x423c, 0x80, 0x01, 0x2b, 0x68, 0x33, 0xed, 0x35, 0x88);
PV_GUID(PV_DEVICEMFT_SENSORPROFILE_COLLECTION, 0x36ebdc44, 0xb12c, 0x441b, 0x89, 0xf4, 0x08, 0xb2, 0xf4, 0x1a, 0x9c, 0xfc);
PV_GUID(PV_PROFILE_LEGACY, 0xb4894d81, 0x62b7, 0x4eec, 0x87, 0x40, 0x80, 0x65, 0x8c, 0x4a, 0x9d, 0x3e);
PV_GUID(PV_PROFILE_HIGHFRAMERATE, 0x566e6113, 0x8c35, 0x48e7, 0xb8, 0x9f, 0xd2, 0x3f, 0xdc, 0x12, 0x19, 0xdc);
PV_GUID(PV_SAMPLE_TOKEN, 0x8294da66, 0xf328, 0x4805, 0xb5, 0x51, 0x00, 0xde, 0xb4, 0xc5, 0x7a, 0x61);
constexpr UINT32 PV_FRAMESOURCE_COLOR = 1;
static const GUID PV_GUID_NULL = {};
