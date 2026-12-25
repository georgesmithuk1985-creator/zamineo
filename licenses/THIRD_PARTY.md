# Third-party parts of Zamineo

Zamineo is released under the GNU GPL, version 3 (`GPL-3.0.txt`), because its main engine, RobustVideoMatting, is GPL-3.0.
The complete source code is installed with the program: `source/Zamineo_source.zip`.
Videos that you make with the program belong to you. The GPL covers the program, not its output.

| Part | Used for | Licence | Text | Origin |
|---|---|---|---|---|
| RobustVideoMatting (ResNet50, ONNX; also in 16 bit with a fixed inner size: `rvm_resnet50_768_fp16.onnx`) | video matting engine | GPL-3.0 | GPL-3.0.txt | https://github.com/PeterL1n/RobustVideoMatting |
| RobustVideoMatting (MobileNetV3, 16 bit, fixed inner sizes: `rvm_mobilenetv3_live_*.onnx`) | live picture | GPL-3.0 | GPL-3.0.txt | https://github.com/PeterL1n/RobustVideoMatting |
| ViTMatte small (converted to ONNX, 16 bit: `vitmatte_s_672_fp16.onnx`) | hair and edge refinement in the engine "Stable engine with finer edges" | MIT (code), Apache-2.0 (published weights) | ViTMatte_LICENSE.txt, Apache-2.0.txt | https://github.com/hustvl/ViTMatte |
| Depth Anything V2 **Small** | depth for the new light | Apache-2.0 | DepthAnythingV2_LICENSE.txt | https://github.com/DepthAnything/Depth-Anything-V2 |
| Qt 6 and PySide6 | window and video player | LGPL-3.0 | LGPL-3.0.txt, GPL-3.0.txt | https://www.qt.io, https://doc.qt.io/qtforpython-6 |
| FFmpeg (gyan.dev build) | reading and writing video | GPL-3.0 | FFmpeg_LICENSE.txt, FFmpeg_README.txt | https://www.gyan.dev/ffmpeg/builds, source commit named in the README |
| PyAV with its own FFmpeg libraries (`_internal/av.libs`, with x264 and x265) | camera, microphone, recording and broadcast of the page "Live" | BSD-3-Clause (PyAV), LGPL-3.0 (FFmpeg libraries), GPL-2.0 or later (x264, x265), others free | python_packages/av.txt, LGPL-3.0.txt, GPL-3.0.txt | https://github.com/PyAV-Org/PyAV, https://github.com/PyAV-Org/pyav-ffmpeg |
| Virtual camera (`camera/`) | the camera for Zoom, OBS and others | GPL-3.0, part of this program; source in `native/` | GPL-3.0.txt | own code, first written for another camera project of the same author |
| llvm-mingw runtime (inside the two files of `camera/`) | C++ and C runtime | Apache-2.0 with LLVM exception, MIT/ZPL (mingw-w64) | Apache-2.0.txt, LLVM_MINGW.txt | https://github.com/mstorsjo/llvm-mingw |
| ONNX Runtime (DirectML) | runs the engines | MIT | ONNXRuntime_MIT.txt | https://github.com/microsoft/onnxruntime |
| PyOpenCL | builds the picture on the graphics card | MIT | python_packages/ | https://github.com/inducer/pyopencl |
| Other Python packages | see the list | see the list | python_packages/ | https://pypi.org |
| Vazirmatn | Persian font | OFL-1.1 | Vazirmatn_OFL.txt | https://github.com/rastikerdar/vazirmatn |
| Lucide | icons | ISC | Lucide_ISC.txt | https://lucide.dev |
| Four example studios | backgrounds | CC0 | no text needed | https://polyhaven.com |

Qt is used as separate, replaceable library files (`_internal/PySide6`), as the LGPL asks.

MatAnyone 2 (non-commercial licence), SAM 2.1 and BiRefNet (MIT) were used only to compare quality during development. They are not part of the program.
The PRINTIVO 3D logo belongs to the channel and is not covered by the GPL.
