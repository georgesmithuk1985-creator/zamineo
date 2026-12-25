"""Which files belong to the published source code. The source package inside the program and the public repository use the same list.

Left out: test films, models (too large, the Setup contains them), generated pages, and helper scripts and reports that only make sense on the
computer of the developer."""
import re

FOLDERS = ("src", "assets", "packaging", "tests", "tools", "benchmarks", "cloud_worker", "docs", "licenses", "native")
KEEP = {                                                                       # only these files of a folder
    "tools": {"make_icon.py", "make_manifest.py", "make_manual.py"},
    "benchmarks": {"export_common.py", "export_fixed.py", "export_live.py", "export_vitmatte.py"},
    "docs/en": {"API_SETUP.md", "ARCHITECTURE.md", "HARDWARE.md", "LIMITATIONS.md", "LIVE.md", "QUALITY_CONTROL.md"},
    "docs/fa": {"راهنمای_API.md"},
}
OUT_OF_IT = ("docs/reports/", "docs/manuals/html/", "tests/setup/", "assets/brand/printivo3d_logo_original.png")


def wanted(rel: str) -> bool:
    if rel.startswith(OUT_OF_IT) or "__pycache__" in rel or rel.endswith((".pyc", ".mp4", ".mov", ".npz", ".onnx")) or re.search(r"/(bin|obj)/", rel):
        return False
    return all(not rel.startswith(folder + "/") or rel[len(folder) + 1:] in names for folder, names in KEEP.items())
