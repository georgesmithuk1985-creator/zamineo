"""What the window says before a job starts: the time, the size that is really used, and a warning for a slow choice."""
import pytest

from printivo_studio.ui.controller import FIRST_GUESS, SPEEDS
from test_cloud_bridge import clip, env, prepare                               # noqa: F401  (fixtures)


@pytest.fixture
def project(env, tmp_path, clip):                                              # noqa: F811
    w = env()
    pid = prepare(w, tmp_path, clip, engine="rvm_hair")

    def show(**values):
        info = {**w.c.store.get_project(pid)["info"], "width": 848, "height": 464, "frames": 1776, "duration": 59.2, **values.pop("info", {})}
        w.c.store.update_project(pid, info=info, **values)
        w.c._refresh_project()
        return w.c._v["project"]
    return w.c, show


def test_small_video_with_the_slowest_choice(project):
    c, show = project
    d = show(processing_height=2160)
    assert d["processing_height"] == 2160 and d["used_height"] == 1080
    assert "848×464" in d["size_note"] and "1080p" in d["size_note"] and "straight from the phone" in d["size_note"]
    e = d["estimate"]
    assert not e["measured"] and "first estimate" in e["full_text"] and "56 min" in e["full_text"]
    assert "56 min" in e["slow_text"] and "7 min" in e["slow_text"]              # says how fast the stable engine is


def test_the_measured_speed_replaces_the_first_estimate(project):
    c, show = project
    c.store.set_setting(SPEEDS, {"rvm_resnet50:1080": 0.1})
    first = show(processing_height=1080, engine="rvm_resnet50")["estimate"]
    assert "first estimate" in first["export_text"] and "6 min" in first["export_text"]
    c.store.set_setting(SPEEDS, {"rvm_resnet50:1080": 0.1, "export:2160": 0.2})
    e = show(processing_height=1080, engine="rvm_resnet50")["estimate"]
    assert e["export_text"] == "about 6 min"
    assert e["measured"] and e["full_text"] == "about 3 min" and e["slow_text"] == ""


def test_a_long_video_says_so_before_the_start(project):
    c, show = project
    e = show(processing_height=1080, engine="rvm_resnet50", info=dict(width=3840, height=2160, frames=54000, duration=1800.0))["estimate"]
    assert "3 h 36 min" in e["full_text"] and "overnight" in e["slow_text"]
    assert c._v["project"]["size_note"] == ""


def test_every_choice_in_the_window_has_a_first_estimate():
    assert set(FIRST_GUESS) == {f"{e}:{h}" for e in ("rvm_resnet50", "rvm_hair") for h in (720, 1080, 2160)} | {"export:2160"}


def test_a_very_short_time_reads_well(project):
    c, show = project
    short = dict(frames=30, duration=1.0)
    assert show(processing_height=1080, engine="rvm_resnet50", info=short)["estimate"]["full_text"] == "less than a minute (first estimate)"
    c.store.set_setting(SPEEDS, {"rvm_resnet50:1080": 0.1})
    assert show(processing_height=1080, engine="rvm_resnet50", info=short)["estimate"]["full_text"] == "less than a minute"
