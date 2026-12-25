"""python tools/make_manifest.py <built program folder>: writes docs/en/MANIFEST.md (what is inside the finished program)."""
import hashlib
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
from printivo_studio import __version__                                     # noqa: E402
from printivo_studio.engines.registry import ENGINES                         # noqa: E402
from printivo_studio.engines.rvm import FIXED                                # noqa: E402

app = Path(sys.argv[1])
sha = lambda f: hashlib.sha256(f.read_bytes()).hexdigest()
ff = subprocess.run([str(app / "ffmpeg" / "ffmpeg.exe"), "-version"], capture_output=True, text=True).stdout.splitlines()[0]
size = lambda p: sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 1e6
used = {f: ", ".join(e.key for e in ENGINES.values() if f in e.files) for spec in ENGINES.values() for f in spec.files}
used[FIXED] = "rvm_resnet50, rvm_hair (fast form for the graphics card)"
out = [f"# Contents of Zamineo {__version__}", "", "Made by `tools/make_manifest.py` from the finished program folder.", "",
       f"Program folder: {size(app):.0f} MB. Python {sys.version.split()[0]} is built in. {ff.split(" Copyright")[0]}.", "", "## Engine and model files", "",
       "| File | Used by | MB | SHA-256 |", "|---|---|---|---|"]
for f in sorted((app / "models").rglob("*")):
    if f.is_file() and f.suffix in (".onnx", ".data"):
        rel = f.relative_to(app / "models").as_posix()
        out.append(f"| {rel} | {used.get(rel, 'new light (depth)')} | {f.stat().st_size / 1e6:.0f} | `{sha(f)}` |")
out += ["", "## Python packages", "", "| Package | Version | Licence |", "|---|---|---|"]
for line in (app / "licenses" / "python_packages" / "PACKAGES.txt").read_text("utf-8").splitlines():
    if ": " in line:
        name, lic = line.split(": ", 1)
        out.append(f"| {' | '.join(name.rsplit(' ', 1))} | {lic} |")
out += ["", "Exact versions of the build and test tools: `requirements.lock.txt`. Licence texts: `licenses/`.", "",
        "Used only for comparison during development, not part of the program: MatAnyone 2 (non-commercial), SAM 2.1, PyTorch."]
target = root / "docs" / "en" / "MANIFEST.md"
target.write_text("\n".join(out) + "\n", "utf-8")
print(target, len(out))
