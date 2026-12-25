"""Adds what PyInstaller does not collect: models, licences, manuals and the source code (required by the GPL)."""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import zipfile
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from printivo_studio.engines.registry import ENGINES                      # noqa: E402
from printivo_studio.engines.rvm import FIXED                             # noqa: E402
from printivo_studio.live.matte import NETWORKS                            # noqa: E402
from printivo_studio.pipeline.relight import DEPTH_MODEL                   # noqa: E402
from source_files import FOLDERS, wanted                                   # noqa: E402  (this folder)

app = Path(sys.argv[1])
known = {}
for line in (ROOT / "models" / "SHA256SUMS.txt").read_text("utf-8").splitlines():
    parts = line.split(maxsplit=1)
    if len(parts) == 2:
        known[parts[1].lstrip("*").strip().replace("\\", "/").removeprefix("models/")] = parts[0].lower()

MODEL_LICENCE = {"rvm": "GPL-3.0", "vitmatte_s": "Apache-2.0"}
files = {str(DEPTH_MODEL): "Apache-2.0", FIXED: MODEL_LICENCE["rvm"]}         # FIXED: same network in one piece, for DirectML; engines run without it, slower
files.update({f: MODEL_LICENCE["rvm"] for f, _ in NETWORKS.values()})                   # the page "Live"
for spec in ENGINES.values():
    files.update({f: MODEL_LICENCE[f.split("/")[0]] for f in spec.files})             # a new model must be named here on purpose
manifest = []
for name, lic in files.items():
    src, dst = ROOT / "models" / name, app / "models" / name
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    if known.get(name) != digest:
        sys.exit(f"{name}: checksum is not the recorded one")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or dst.stat().st_size != src.stat().st_size:
        shutil.copy2(src, dst)
    manifest.append(dict(file=name, sha256=digest, bytes=src.stat().st_size, license=lic))
(app / "models" / "MODELS.json").write_text(json.dumps(manifest, indent=1), "utf-8")

(app / "camera").mkdir(exist_ok=True)                                                  # the virtual camera (native/build.sh)
for f in ("ZamineoCamera.exe", "ZamineoVCam.dll"):
    shutil.copy2(ROOT / "native" / "bin" / f, app / "camera" / f)

for f in (ROOT / "licenses").iterdir():
    shutil.copy2(f, app / "licenses" / f.name)
packages = app / "licenses" / "python_packages"
shutil.rmtree(packages, ignore_errors=True)
packages.mkdir()
inside = {p.name.lower() for p in (app / "_internal").iterdir()}
toc = app.parents[1] / "work" / "Zamineo" / "PYZ-00.toc"                       # pure Python modules inside the exe
inside |= {m.lower() for m in re.findall(r"^\s*\(?\[?\('([A-Za-z0-9_]+)", toc.read_text("utf-8"), re.M)}
inside.discard("pyside6")                                                               # named below; other PySide6 wheels are not shipped
rows = []
for d in metadata.distributions():
    tops = {str(f).split("/")[0].lower() for f in d.files or [] if "/" in str(f)}
    name = d.metadata["Name"]
    tops |= {str(f)[:-3].lower() for f in d.files or [] if str(f).endswith(".py") and "/" not in str(f)}
    tops |= {str(f).lower() for f in d.files or [] if str(f).endswith(".pyd") and "/" not in str(f)}       # one compiled file, no folder
    if not (tops & inside) and name not in ("PySide6_Essentials", "PySide6_Addons"):
        continue
    lic = d.metadata.get("License-Expression") or (d.metadata.get("License") or "").splitlines()[:1] or [c.split("::")[-1].strip() for c in d.metadata.get_all("Classifier") or [] if c.startswith("License")]
    rows.append(f"{name} {d.version}: {lic if isinstance(lic, str) else ', '.join(lic)}")
    texts = [f for f in d.files or [] if any(k in f.name.upper() for k in ("LICENSE", "LICENCE", "COPYING", "NOTICE")) and f.suffix.lower() in ("", ".txt", ".md", ".rst")]
    out = "\n\n".join(Path(d.locate_file(f)).read_text("utf-8", "replace") for f in texts if Path(d.locate_file(f)).is_file())
    if out:
        (packages / f"{name}.txt").write_text(out, "utf-8")
(packages / "PACKAGES.txt").write_text("\n".join(sorted(rows, key=str.lower)), "utf-8")

subprocess.run([sys.executable, str(ROOT / "tools" / "make_manual.py"), str(app / "docs")], check=True)
with zipfile.ZipFile(app / "source" / "Zamineo_source.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for d in FOLDERS:
        for f in (ROOT / d).rglob("*"):
            if f.is_file() and wanted(f.relative_to(ROOT).as_posix()) and f.name != "گزارش_نهایی.md":
                z.write(f, f.relative_to(ROOT))
    for f in ("requirements.txt", "requirements.lock.txt", "README.md", "models/SHA256SUMS.txt"):
        if (ROOT / f).exists():
            z.write(ROOT / f, f)
# This package goes to other people: no private name and no key may be in it. The names stand in a file that is not part of the source code:
# first line = names, which may be nowhere; all lines = also folders of the developer's computer, which may not be in the source code.
words = ROOT / "publish" / "private_words.txt"
if words.is_file():
    lines, keys = words.read_text("utf-8").split(), r"|AIza[0-9A-Za-z_\-]{35}|\bsk[-_][0-9A-Za-z_\-]{20,}|\bgh[pousr]_\w{30,}|github_pat_\w{20,}"
    names, all_words = (re.compile((w + keys).encode(), re.I) for w in (lines[0], "|".join(lines)))
    with zipfile.ZipFile(app / "source" / "Zamineo_source.zip") as z:
        inside = [(all_words, i.filename, z.read(i)) for i in z.infolist()]
    inside += [(names, str(f.relative_to(app)), f.read_bytes()) for d in ("docs", "licenses") for f in (app / d).rglob("*") if f.is_file()]
    found = [n for look, n, data in inside if look.search(re.sub(rb"base64,[A-Za-z0-9+/=]+", b"", data))]
    if found:
        sys.exit("private name or key in: " + ", ".join(found))
print(len(manifest), "models,", len(rows), "packages")
