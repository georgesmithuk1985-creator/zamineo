# One folder with two programs that share everything: the window and the console-type worker.
# Build: packaging/build.ps1 (sets the build folders). Licence of the finished program: GPL-3.0 (see licenses/).
import re
from pathlib import Path
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

ROOT = Path(SPECPATH).parent
SRC, PKG = ROOT / "src", ROOT / "src" / "printivo_studio"
VERSION = re.search(r'__version__\s*=\s*"([\d.]+)"', (PKG / "__init__.py").read_text("utf-8")).group(1)

used_icons = set()                                         # ship only the icons that the interface uses
words = set(re.findall(r'"([a-z0-9]+(?:-[a-z0-9]+)*)"', "\n".join(f.read_text("utf-8") for f in [*PKG.rglob("*.qml"), *PKG.rglob("*.py"), *(PKG / "ui" / "i18n").glob("*.json")])))
for f in (ROOT / "assets" / "icons").glob("*.svg"):
    if f.stem in words:
        used_icons.add(f)
datas = [(str(f), "assets/icons") for f in used_icons]
datas += [(str(f), "assets/icons") for f in (ROOT / "assets" / "icons").glob("*LICENSE*")]
datas += [(str(ROOT / "assets" / d), f"assets/{d}") for d in ("fonts", "backgrounds")]
datas += [(str(f), "assets/brand") for f in (ROOT / "assets" / "brand").glob("*") if f.name.startswith("zamineo_") or f.name == "app.ico"]
datas += [(str(PKG / "qml"), "printivo_studio/qml"), (str(PKG / "ui" / "i18n"), "printivo_studio/ui/i18n")]

hidden = ["printivo_studio." + ".".join(f.relative_to(PKG).with_suffix("").parts) for f in PKG.rglob("*.py") if f.stem not in ("__init__", "__main__")]
hidden += ["PySide6.QtQuick", "PySide6.QtQuickControls2", "PySide6.QtMultimedia", "PySide6.QtSvg", "PySide6.QtNetwork", "keyring.backends.Windows", "win32ctypes.core"]
excludes = ["torch", "torchvision", "torchgen", "functorch", "transformers", "timm", "kornia", "kornia_rs", "tokenizers", "safetensors", "huggingface_hub", "hf_xet", "einops",
            "hydra", "omegaconf", "sympy", "networkx", "imageio", "onnxscript", "onnx_ir", "fastapi", "uvicorn", "starlette", "pytest", "_pytest", "tkinter", "matplotlib", "scipy",
            "pandas", "IPython", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineQuick", "PySide6.QtWebEngineWidgets", "PySide6.QtPdf", "PySide6.QtWidgets", "PySide6.QtCharts",
            "PySide6.QtDataVisualization", "PySide6.Qt3DCore", "PySide6.QtQuick3D", "PySide6.QtBluetooth", "PySide6.QtLocation", "PySide6.QtSerialPort", "PySide6.QtDesigner"]

a = Analysis([str(PKG / "__main__.py")], pathex=[str(SRC)], datas=datas, hiddenimports=hidden, excludes=excludes, noarchive=False)

# The Qt hook collects every QML module that exists. Only these are used.
drop = re.compile(r"(WebEngine|WebView|WebChannel|WebSockets|Qt6?Pdf|QtQuick3D|Quick3D|Qt6?3D|Charts|Graphs|DataVisualization|Bluetooth|Nfc|Location|Positioning|SerialPort|SerialBus|Sensors|"
                  r"RemoteObjects|Scxml|StateMachine|SpatialAudio|TextToSpeech|VirtualKeyboard|Designer|QtTest|Qt6Test|QtHelp|Material|Universal|Fusion|Imagine|FluentWinUI3|qmltooling|"
                  r"translations|HttpServer|qml[\\/]Qt5Compat|qml[\\/]QtWayland)", re.I)
qt = lambda entry: "PySide6" in entry[0] and drop.search(entry[0])
a.binaries = [e for e in a.binaries if not qt(e)]
a.datas = [e for e in a.datas if not qt(e)]

pyz = PYZ(a.pure)
number = tuple(int(x) for x in (VERSION.split(".") + ["0"] * 4)[:4])


def version(description, name):
    return VSVersionInfo(ffi=FixedFileInfo(filevers=number, prodvers=number),
                         kids=[StringFileInfo([StringTable("040904B0", [StringStruct("CompanyName", "George Smith"), StringStruct("FileDescription", description), StringStruct("FileVersion", VERSION),
                                                                        StringStruct("ProductName", "Zamineo"), StringStruct("ProductVersion", VERSION), StringStruct("OriginalFilename", name),
                                                                        StringStruct("LegalCopyright", "Free software, GNU GPL version 3")])]),
                               VarFileInfo([VarStruct("Translation", [1033, 1200])])])


common = dict(exclude_binaries=True, upx=False, icon=str(ROOT / "assets" / "brand" / "app.ico"), contents_directory="_internal")
window = EXE(pyz, a.scripts, [], name="Zamineo", console=False, version=version("Zamineo", "Zamineo.exe"), **common)
worker = EXE(pyz, a.scripts, [], name="ZamineoWorker", console=True, version=version("Zamineo worker", "ZamineoWorker.exe"), **common)
COLLECT(window, worker, a.binaries, a.datas, upx=False, name="Zamineo")
