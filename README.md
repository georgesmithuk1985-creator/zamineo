<p align="center">
  <img src="assets/brand/app_512.png" width="140" alt="Zamineo logo">
</p>

<h1 align="center">Zamineo</h1>

<p align="center">
  Take the room out of your phone video and put a studio behind you. No green screen.<br>
  Free and open source, for Windows. Your videos stay on your computer.
</p>

<p align="center">
  <a href="../../releases"><b>Download the beta</b></a> ·
  <a href="docs/manuals/User_Manual.md">User manual</a> ·
  <a href="docs/en/LIMITATIONS.md">Known limits</a> ·
  <a href="../../issues">Report a problem</a>
</p>

![The home page of Zamineo](docs/images/home.jpg)

## What it does

- **Phone videos.** Drop in a MOV or MP4 file from any phone, Android or iPhone. Zamineo cuts you out of every frame and puts a studio picture or video behind you.
- **Up to 4K.** Save for YouTube in 4K, 1440p or 1080p with your original sound, or as a ProRes file with a transparent background.
- **You stay real.** Your face, voice and movements are not generated or repainted.
- **Live.** Use your webcam with a studio behind you and record it. Sending to YouTube and a virtual camera for Zoom and OBS are included, but still experimental.
- **Your own backgrounds.** Four studios are included. Add your own pictures and videos.
- **A queue.** Line up several projects. Close the program at any time and go on later from the same place.
- **English and Persian**, with nine colour themes.

## How it works

1. Choose a video.
2. Choose a studio.
3. Look at a short preview, then process the whole video.
4. Compare before and after. Correct a spot with the brush if you need to.
5. Save. The finished file is checked before the program calls it ready.

## Download

Go to [Releases](../../releases) and choose one file:

| File | For whom |
|---|---|
| `Zamineo_Setup_1.3.1.exe` | Most people. Installs the program. |
| `Zamineo_Portable_1.3.1.exe` | Installs nothing. Unpacks itself beside the file. |

Both files are about 535 MB, because the AI models are included.

**Windows may show "Windows protected your PC".** The program has no paid code signature yet. Choose **More info**, then **Run anyway**. To check that your file is the original, compare its SHA-256 value with the one in the release notes:

```powershell
Get-FileHash .\Zamineo_Setup_1.3.1.exe
```

## What you need

| Part | Needed |
|---|---|
| Windows | 11, 64-bit. Windows 10 (version 1809 or newer) should work, but nobody has tested it yet. |
| Graphics | A card or chip with DirectX 12: AMD, Intel or NVIDIA. The live page also needs OpenCL. |
| Memory | 16 GB for 1080p. More is better for 4K. |
| Disk | About 2 GB for the program, plus space for your videos. |

## How long it takes

Cutting out a person is heavy work. These times were measured on a laptop without a separate graphics card (Ryzen 7 6800H, Radeon 680M), with other programs open:

| A 5-minute phone video (720p, 30 frames per second) | Time |
|---|---|
| Cutting out the person | about 26 minutes |
| Saving in 4K | about 15 minutes |

A faster graphics card should help, but we have not measured one yet. The program shows its own estimate before you start.

## Beta: please read

Version 1.3.1 is a public test version. So far it has been tested on one computer only.

- **Not tested yet:** a real YouTube broadcast, the virtual camera inside Zoom and OBS, NVIDIA and Intel graphics, Windows 10, and original recordings from a wide range of phones.
- **Fast hands** look soft on the live page, because the camera itself blurs them. More light helps.
- **Difficult pictures:** loose hair in front of a bright window, glass, and thin tools can show errors.

The full list is in [Known limits](docs/en/LIMITATIONS.md).

## Privacy

Everything runs on your computer. The program has no account, no advertising and no tracking.

Paid online services (fal.ai, Google AI Studio, or your own server) are optional and switched off at first. Before every paid job you see what is sent, where it goes and what it should cost, and you have to agree. Your keys are stored in the Windows Credential Manager. Details: [privacy policy](PRIVACY.md).

## Pictures

| Live page | Themes |
|---|---|
| ![Live page, camera off](docs/images/live.jpg) | ![The nine themes](docs/images/themes.jpg) |
| **Studios** | **Online services, off at first** |
| ![The four studios](docs/images/studios.jpg) | ![Online services page](docs/images/online.jpg) |

## Report a problem

Open an [issue](../../issues). In the program, **Settings > About > Save report** makes a file with technical facts about your PC and the last errors. It contains no video and no keys. Please read it before you attach it, and never post keys or private videos.

## For developers

Python 3.13, PySide6 (QML), ONNX Runtime with DirectML, PyAV and FFmpeg.

```powershell
python -m venv venv
venv\Scripts\pip install -r requirements.txt
$env:PYTHONPATH = "src"
venv\Scripts\python -m printivo_studio
```

- **Models** are too large for this repository. Copy the folder `models` from an installed or portable Zamineo into the root of the repository.
- **FFmpeg** must be on `PATH`.
- **Tests:** `venv\Scripts\python -m pytest tests -q`. Some interface tests need sample films that we are not allowed to publish.
- **Build:** `powershell -ExecutionPolicy Bypass -File packaging\build.ps1`
- **More:** [Architecture](docs/en/ARCHITECTURE.md), [Hardware](docs/en/HARDWARE.md), [Live page](docs/en/LIVE.md), [Quality control](docs/en/QUALITY_CONTROL.md)

The internal package name `printivo_studio` comes from the first name of the project.

## Licence

Zamineo is free software under the [GNU General Public License, version 3](LICENSE). It is built on [RobustVideoMatting](https://github.com/PeterL1n/RobustVideoMatting), ViTMatte, Depth Anything V2 Small, Qt, FFmpeg and other free software. All parts and their licences are listed in [THIRD_PARTY.md](licenses/THIRD_PARTY.md).

The videos you make with Zamineo belong to you.

## Made by

**George Smith** · [YouTube @Printivo3D](https://www.youtube.com/@Printivo3D) · [Instagram @printivo3d.uk](https://www.instagram.com/printivo3d.uk/) · [George.Smith.uk1985@gmail.com](mailto:George.Smith.uk1985@gmail.com)
