"""Where the app keeps its things.

Small settings file: ~/.zamineo/config.json (not AppData). Everything large: data_root().
Until version 1.1 the program was called Printivo AI Studio. Settings and data of that time stay in use where they are.
Environment overrides (tests, portable use): PRINTIVO_HOME = the settings folder itself, PRINTIVO_MODELS = the models
folder. When PRINTIVO_HOME is set and no data folder was chosen, data also stays below it, so a test can never touch
the owner's real library.

Portable program: `portable.txt` beside the exe. Settings and data then live in `Data` beside the exe, and paths inside
the program folder are written down relative to it, so the folder can move to another place or drive letter.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path

OLD_SETTINGS = ".printivo-ai-studio"
OLD_DATA = "Printivo AI Studio Data"
DEV_MODELS = Path("I:/PrintivoAIStudio/models")
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_lock = threading.RLock()


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """Folder of the exe, or the repository root during development."""
    return Path(sys.executable).resolve().parent if is_frozen() else Path(__file__).resolve().parents[3]


def is_portable() -> bool:
    return is_frozen() and not os.environ.get("PRINTIVO_HOME") and (app_dir() / "portable.txt").is_file()


def is_packaged() -> bool:
    """True for the version of the Microsoft Store: Windows runs the program as an installed package (packaging/msix.ps1)."""
    if sys.platform != "win32":
        return False
    import ctypes
    size = ctypes.c_uint32(0)
    return ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(size), None) != 15700      # 15700: no package


def assets_dir() -> Path:
    if is_frozen():      # PyInstaller: _MEIPASS is the `_internal` folder of a one-folder build
        return Path(getattr(sys, "_MEIPASS", app_dir() / "_internal")) / "assets"
    return app_dir() / "assets"


def models_dir() -> Path:
    override = os.environ.get("PRINTIVO_MODELS")
    if override:
        return Path(override)
    if is_frozen():
        return app_dir() / "models"
    return DEV_MODELS if DEV_MODELS.is_dir() else app_dir() / "models"


# --- settings file ---------------------------------------------------------------------------------------------------
def config_dir() -> Path:
    override = os.environ.get("PRINTIVO_HOME")
    if override:
        return Path(override)
    if is_portable():
        return app_dir() / "Data" / "settings"
    new, old = Path.home() / ".zamineo", Path.home() / OLD_SETTINGS
    return old if old.is_dir() and not new.is_dir() else new


def config_path() -> Path:
    return config_dir() / "config.json"


def load_config() -> dict:
    """The settings, or {} when there are none. A damaged file is kept as config.damaged.json and replaced."""
    with _lock:
        path = config_path()
        try:
            data = json.loads(path.read_text("utf-8"))
        except FileNotFoundError:
            return {}
        except (ValueError, UnicodeDecodeError):
            os.replace(path, path.with_name("config.damaged.json"))
            return {}
        return data if isinstance(data, dict) else {}


def save_config(data: dict) -> None:
    with _lock:
        folder = config_dir()
        folder.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=folder, prefix="config.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, config_path())
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise


def get_config(key: str, default=None):
    return load_config().get(key, default)


def set_config(key: str, value) -> None:
    with _lock:
        data = load_config()
        if value is None:
            data.pop(key, None)
        else:
            data[key] = value
        save_config(data)


# --- data folder -----------------------------------------------------------------------------------------------------
def default_data_root() -> Path:
    if os.environ.get("PRINTIVO_HOME"):
        return config_dir() / "data"
    if is_portable():
        return app_dir() / "Data"
    documents = Path.home() / "Documents"
    for old in (Path("I:/") / OLD_DATA, documents / OLD_DATA):
        if (old / "library.db").is_file():
            return old
    return documents / "Zamineo Data"


def data_root() -> Path:
    chosen = get_config("data_root")
    if not chosen:
        return default_data_root()
    return app_dir() / chosen if is_portable() else Path(chosen)          # an absolute path stays what it is


def _remember_data_root(root: Path) -> None:
    inside = is_portable() and root.resolve().is_relative_to(app_dir())
    set_config("data_root", root.resolve().relative_to(app_dir()).as_posix() if inside else str(root))


def set_data_root(path: str | Path) -> Path:
    """Choose another data folder. It must be writable. Existing data is not moved."""
    root = Path(path).expanduser()
    if not root.is_absolute():
        raise ValueError("The data folder must be a full path.")
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=root, prefix=".write-test-"):
        pass
    _remember_data_root(root)
    return root


def data_root_available() -> bool:
    """False when the drive of the data folder is not connected."""
    return Path(data_root().anchor).exists()


def ensure_data_folders() -> Path:
    """Create the data folders. The first choice is written down, so an unplugged drive gives a clear error later
    instead of a new, empty library somewhere else."""
    root = data_root()
    for name in ("projects", "backgrounds", "exports", "logs"):
        (root / name).mkdir(parents=True, exist_ok=True)
    if not get_config("data_root"):
        _remember_data_root(root)
    return root


def library_path() -> Path:
    return data_root() / "library.db"


def projects_dir() -> Path:
    return data_root() / "projects"


def project_dir(project_id: str, create: bool = False) -> Path:
    """Folder of one project. The id is checked, so it can never point outside `projects`."""
    if not _ID.fullmatch(project_id or ""):
        raise ValueError("Bad project id.")
    folder = projects_dir() / project_id
    if create:
        for sub in ("alpha", "corrections"):
            (folder / sub).mkdir(parents=True, exist_ok=True)
    return folder


def alpha_dir(project_id: str) -> Path:
    return project_dir(project_id) / "alpha"


def corrections_dir(project_id: str) -> Path:
    return project_dir(project_id) / "corrections"


def backgrounds_dir() -> Path:
    return data_root() / "backgrounds"


def exports_dir() -> Path:
    return data_root() / "exports"


def logs_dir() -> Path:
    return data_root() / "logs"
