"""The version of the Microsoft Store: what is different when Windows runs the program as a package."""
import re
from pathlib import Path

from printivo_studio.core import paths

ROOT = Path(__file__).resolve().parents[1]


def test_a_normal_start_is_no_package():
    assert paths.is_packaged() is False


def test_the_store_version_comes_without_the_virtual_camera(monkeypatch):
    from printivo_studio.ui import live
    monkeypatch.setattr(paths, "is_packaged", lambda: True)
    assert live.camera_state() == "store"


def test_the_live_page_hides_the_virtual_camera_in_the_store_version():
    text = (ROOT / "src/printivo_studio/qml/pages/LivePage.qml").read_text("utf-8")
    assert re.search(r'PanelTitle \{ visible: page\.v\.virtual_state !== "store"; title: Store\.s\.live_virtual_title', text)
    assert not re.search(r'virtual_state !== "(ready|missing|unsupported)"', text)            # nothing else shows itself for "store"
