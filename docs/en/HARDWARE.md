# Hardware report and graphics card advice

## This computer (measured 2026-12-23)

| Part | Found | Meaning for the program |
|---|---|---|
| Processor | AMD Ryzen 7 6800H, 8 cores | decodes, tracks motion and encodes |
| Graphics | AMD Radeon 680M, built in, shared memory, no NVIDIA card | every engine in the program runs on it through DirectML |
| Memory | 32 GB fitted, 27.8 GB usable | enough for 4K; keep about 6 GB free while a video is processed |
| C: | NVMe, about 48 GB free | program and engines |
| I: | USB, exFAT, about 325 GB free, slow writing | projects and exports; frames are streamed, never stored as pictures |

## Version 1.3.0 (measured 2026-12-25)

- Stable engine, processing size 1080, interview of 300 frames, quiet computer: 0.122 seconds per frame. With the parallel tests of the program running beside it: 0.165.
- The comparison with 1.2.2 on the same film, quiet and under load, and a whole film of five minutes are at the end of this section.
- The worker runs one step above normal priority and FFmpeg at normal. Before, the graphics chip waited at every hand-over when other programs were busy.
- The motion search that keeps edges calm uses a faster preset: 0.001 to 0.006 grey levels of difference on clips with a known matte.
- Memory: 2.3 to 2.6 GB while cutting, 3.3 GB while saving 4K.
- Every finished piece is written safely to the drive before it counts. This costs no measurable time (42.1 s with, 43.6 s without, 300 frames).
- A whole film of five minutes (720p, 9002 frames) with the installed program: cut in 25 min 50 s, saved in 4K in 14 min 31 s, at most 5.43 GB of memory, other programs open.

The same 300 frames with both versions, one after the other:

| | 1.2.2 | 1.3.0 |
|---|---|---|
| twelve programs keep the processor busy, time per frame | 312 and 320 ms | 231 and 261 ms |
| no other work, time per frame | 157 ms | 141 and 157 ms |
| whole job, busy | 109.5 and 113.4 s | 106.4 s |
| whole job, no other work | 55.7 s | 63.2 s |

The whole job contains the search for lost feet, hands and hair, which is new in 1.3.0.

## Version 1.0.2 (measured 2026-12-23)

Measured with the finished program 1.0.2 while other programs were open (browser, Camo Studio: about 25 % of the graphics
chip and 20 % of the processor). One minute of a 30 fps film has 1800 frames.

| Work | Seconds per frame | One minute of film | 30 minutes of film |
|---|---|---|---|
| Stable engine, processing size 1080 (standard), small 848×464 clip | 0.26 | 8 min | 3 h 50 min |
| Stable engine, processing size 1080, 4K HDR HEVC clip | 0.22 | 7 min | 3 h 20 min |
| Finer edges, processing size 1080 (depends on how much edge is in the picture) | 1.1 to 1.8 | 33 to 55 min | 17 to 27 h |
| Saving 2160p, H.264, small clip | 0.19 | 6 min | 2 h 50 min |
| Saving 2160p, H.264, 4K HDR HEVC clip | 0.19 | 6 min | 2 h 50 min |
| Saving 1080p, H.264, small clip | 0.10 | 3 min | 1 h 30 min |

The first row and the fourth row come from a whole film of 59 seconds, the others from clips of 60 to 150 frames. With processing size 720 the stable engine
needed 0.21 seconds, hardly less than with 1080. The times for 30 minutes are
calculated, not measured. The computer also needs 6 to 13 seconds to load the engines, and a check of the finished file.

A real clip (848×464, 59 s) with the slowest choice took about 5 seconds per frame in 1.0.1, which means about 2.5 hours. What changed in 1.0.2:

| Change | Before | After |
|---|---|---|
| All steps of a job run side by side instead of one after the other | one thread | up to 8 |
| Main network in one piece for the graphics card (1080) | 184 ms | 72 ms |
| Building the picture (1080) | 59 ms | 10 ms |
| Building the picture (4K) | 188 ms | 26 ms |
| Moving a 4K picture between FFmpeg and the program | 51 ms | 11 ms |
| Smoothing the edges a second time while saving | 160 ms | not needed, stored |

Differences in the picture: at most 1 of 255 for building the picture, at most 0.8 % for single edge pixels after smoothing, at most 2.7 %
for single pixels of the matte from the 16 bit network (mean 0.004 %), none for the other steps.
The new light is calculated every 6 frames instead of every frame and glides in between: the mean difference is 0.2 %, and it moves more calmly.

**Processing size for small videos.** On three clips with a known right matte, scaled down to 832×468, 1080 had 4 to 25 % less error than 540, but 2160 only about 2 % less
than 1080 and takes several times longer. So videos below 1080 lines are cut at 1080 at most, and the window says so. For real 1080p films 2160 is 2 to 4 % better; there is no limit.

**Encoder.** Faster x264 settings were tested and rejected: they save 14 to 24 ms per 4K picture but are measurably worse.

**Start of an iPhone HDR film (1.2.1).** The colour step of HDR films needs the graphics chip, and FFmpeg opened it twice at every start of
the reader. It is opened once now, and the tables and programs of this step are kept in the settings folder (`shaders`). Measured three times each on this
computer with other programs using about 88 % of the processor: 2.1 to 5.0 seconds before, 1.3 to 1.7 seconds after for three pictures, with identical pictures.
A hand correction reads the film once instead of three times or more.

**Start of the program (1.2.1).** Four starts of 1.2.0 and of 1.2.1 in turn on this computer, same settings and library, other programs using 50 to 70 % of the
processor. From the double click to the window: 1.2.0 needed 8.3 to 17.0 seconds, 1.2.1 needs 5.8 to 11.1 (typical 9.5 and 6.1). The start screen itself stands for 2.9 seconds of it.
What was wrong: the picture libraries were loaded before the start screen, only to open the log file; the rest was loaded after the logo had stopped; and some signs were missing in
the fonts (Persian letters in the English window, the direction marks U+2066 and U+2069 in both), so that Windows searched all its fonts, about a second. `tests/test_start.py` watches all of this.

**A trap when measuring.** The AMD driver notes every program that uses the graphics chip under `HKCU\SOFTWARE\AMD\HKIDs` and reads the whole list at every start.
Inside an app container (a program started by a Microsoft Store app or by an MSIX package) Windows answers these questions very slowly and the driver does not tidy the list: with 140 entries of ended programs
every start of the graphics chip took 10 seconds of processor time, 0.4 seconds with 4 entries. Outside of the container the driver tidies the list by itself and the same start took 1.7 seconds with 130 entries.
So measure the start of the program and of HDR films only in a normal Windows terminal.

Without a graphics card (processor only, matte alone, 1080): built-in engine 0.8 seconds per frame, finer hair engine 7.4 seconds per frame.

## What works on which computer

| Computer | Result |
|---|---|
| Any Windows 10/11 PC with a DirectX 12 graphics card (AMD, Intel, NVIDIA) | works through DirectML, no extra driver package |
| No usable graphics card | the processor is used; much slower, the program says so |
| Two graphics cards | the stronger one is chosen by itself |
| Below 16 GB memory | 1080p works, 4K is not advised |
| macOS, Linux, Windows on ARM | not supported, not tested |

## Future NVIDIA card (24 to 32 GB)

The installed program runs on an NVIDIA card without any change, through DirectML. For the highest speed, the CUDA
version of ONNX Runtime can replace the DirectML version in a build from the source code:

    pip uninstall onnxruntime-directml
    pip install "onnxruntime-gpu[cuda,cudnn]"
    powershell -ExecutionPolicy Bypass -File packaging\build.ps1

The program looks for CUDA first and DirectML second (`engines/rvm.py`, `make_session`). This CUDA path has not been
tested: there is no NVIDIA card here. The same is true for the memory use at 4K on such a card.

| Card | Memory | Advice |
|---|---|---|
| RTX 4090 | 24 GB | enough for every engine of the program at 4K; good used choice |
| RTX 5090 | 32 GB | room for larger research models later; needs a strong power supply and a desktop case |
| RTX 4070 Ti Super / 5070 Ti | 16 GB | already a large step; the engines in the program need far less than 16 GB |

The engines in the program are small (between 100 and 300 MB). A faster card shortens the waiting time; it does not
change the picture. More memory only matters for bigger models, which today are either non-commercial or not better in
the comparison.

A card with NVENC is not used for the final file on purpose: x264 and x265 give a better picture for the same file size.
