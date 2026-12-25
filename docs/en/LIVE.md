# The page "Live"

## Processes
`ui/live.py` (window) starts `ZamineoWorker.exe --live <logs> <models>` when the page is opened and ends it a minute after it was last needed.
Commands go to stdin, messages come from stdout, one JSON object per line; pictures come through shared memory (four NV12 pictures of 1080p).
When the window ends for any reason, stdin ends and the helper finishes its files.

| File | Job |
|---|---|
| `live/mf.py` | cameras through Media Foundation (plain ctypes): list, format, pictures; alone or in shared mode |
| `live/devices.py` | camera (Media Foundation first, DirectShow for cameras that exist only there) and microphone (DirectShow); pictures are stamped with the clock of the camera, late ones are skipped |
| `live/matte.py` | RobustVideoMatting MobileNetV3, 16 bit, fixed size, DirectML; "exact" 1280x720, "light" 768x432 |
| `live/room.py` | photograph of the empty room: takes chairs and other things of the room out of the matte |
| `live/blend.py` | colour conversion, edge colour repair, studio, light and shadow in OpenCL; NV12 in, NV12 out |
| `live/sinks.py` | MP4 file (fragmented, playable after a crash), RTMP/RTMPS broadcast with reconnect, virtual camera |
| `live/session.py` | commands, two picture threads, sound mixing into every output, numbers |
| `native/` | virtual camera for Windows 11 (Media Foundation) and its helper program |

## Decisions
- A camera is opened alone first, because only then the size can be chosen. When another program is using it (`0xC00D3704`), it is opened with `MF_DEVSOURCE_ATTRIBUTE_FRAMESERVER_SHARE_MODE`: Windows gives the same pictures to both. A change of size by the other program reopens the camera without a message.
- The network and the OpenCL programs are loaded when the page opens (`warm`), so the click on "Turn the camera on" only opens the devices.
- The window process runs above normal priority and without power throttling; settings are written by a thread (`ui/quick.py`).
- One clock (`perf_counter`) for picture and sound. Every output has a constant 30 pictures a second; missing ones are repeated.
- The first available encoder of NVENC, AMF, Quick Sync, Media Foundation, x264 is used; it is tried out before.
- The stream key is read from Windows Credential Manager when the broadcast starts, goes to the helper through stdin and is replaced by `***` in every message and log.
- Going live always needs a confirmation. Changing camera, microphone, size or edge precision is locked while recording or live.
- While the camera is on, a red dot in the menu shows it on every page. A running job is paused after a question and goes on by itself when the camera is off.
- The virtual camera has its own class number and name and does not touch other virtual cameras.

## The photograph of the empty room (1.3.0)
The small live network sometimes takes a chair behind the presenter for a part of the body. "Photo of the empty room" (tab "Look") counts five
seconds down, takes the middle of 20 pictures without the presenter and keeps it in memory only, until the camera is moved to another device,
the program is closed or the user forgets it. Then two things are taken out of the matte: compact places that look exactly like the
photograph, and strong colours of the photograph (a yellow chair) within 14 % of the picture width of the place where they stood, because
a chair turns with the presenter. Colours that belong to the presenter (measured in the middle of the body), red to orange tones (skin, lips), soft edges and
places inside the body are never touched. When somebody is still in the picture during the photograph, it is thrown away with a message.

| Measured on 25 December 2026 | Without | With the photograph |
|---|---|---|
| Real recording with a yellow chair, 120 pictures: yellow pixels left per picture | 2826 | 67 |
| Two clips with a known right matte: error (MAD) | 2.63 / 1.41 | 2.63 / 1.41 (nothing damaged) |
| Time per picture | - | 8 ms (95 % below 12 ms) |

It is no cure for blurred hands: when a hand moves quickly in weak light, the camera itself records it blurred, and a blurred edge stays soft.
More light on the presenter helps, because the camera then uses a shorter exposure. An object in the hand that has exactly the strong colour of
the chair can lose parts; the page says so.

## Rebuilding
- Networks: `benchmarks/export_live.py` (from the published RVM weights). Virtual camera: `LLVM_MINGW=<folder of llvm-mingw> bash native/build.sh`; check with `native/bin/PrintivoCamera.exe selftest`.

## Tests
`tests/test_room.py` (empty room: chair, chair that moved, shirt in the colour of the chair, somebody in the picture) with `tests/ui/part_room.py`, `tests/test_live.py` (picture work, steady rate, crash, reconnect, whole helper with sound against picture) and `tests/ui/part_live.py` (every control of the page), `tests/ui/part_live_job.py` (camera switched on while a video is processed), `tests/ui/part_live_taken.py` (camera held by another program), `tests/ui/part_live_devices.py` (choosing between devices, two clips as cameras).
Both use a clip in place of the camera and a receiver on the same computer.

## Not tested
- A real broadcast to YouTube, and the registered virtual camera inside Zoom or OBS: not tested yet. (Real devices, 24 December 2026: one webcam with its microphone, alone and beside another program that was using it, two virtual cameras alone, one DirectShow-only camera.)
- NVIDIA and Intel graphics cards, Windows 10, cameras that deliver only H.264.
