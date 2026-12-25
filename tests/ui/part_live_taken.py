"""Another program holds the camera: the page says so, nothing can be recorded or sent, and the picture comes by itself when the camera is free."""
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kit import Kit                                                          # noqa: E402


def steps(ui):
    lang = os.environ.get("UI_LANG", "fa")
    k = Kit(ui, Path(sys.argv[3]), "live_taken_" + lang)
    v, press, a = k.v, k.press, ui.app
    view = lambda n: a.live.view.get(n)

    def locked(name):
        """The button stays reachable, does nothing and says why."""
        button = ui.find(name=name)
        reason = button.property("blockedReason")
        ui.click(button)
        k.record(name, "locked, and says that the camera is not there", reason == view("camera_text"), reason)
    real, free = Path(os.environ["PRINTIVO_LIVE_CLIP"][5:]), Path(sys.argv[2]) / "camera.mp4"
    os.environ["PRINTIVO_LIVE_CLIP"] = f"file:{free}"                         # not there yet, like a camera in other hands
    a.setLanguage(lang)
    a.go("live")
    yield 1.5
    yield from press("live_start", "switch on", lambda: view("on") and view("camera") == "failed", limit=40)
    k.record("live_page", "says that the camera cannot be used", view("camera_text") == v("S")["live_err_camera"], view("camera_text"))
    yield 0.5
    ui.shot(f"{lang}_live_taken")
    locked("live_record")
    yield 1.0
    k.record("live_record", "no recording begins", view("record") == "off" and not list(Path(sys.argv[2]).rglob("Live_*.mp4")), view("record"))
    a.live.record(True)
    yield 0.5
    k.record("live_record", "not even when it is asked for directly", view("record") == "off" and ui.toasts and ui.toasts[-1][0] == "warning", ui.toasts[-1:])
    locked("live_broadcast")
    yield 1.0
    k.record("live_broadcast", "no question, no broadcast", view("broadcast") == "off" and ui.find(name="confirm_yes") is None, view("broadcast"))
    shutil.copy(real, free)
    ok = yield from k.until(lambda: view("camera") == "on" and view("fps") > 5, 20)
    k.record("live_page", "camera free again: the picture comes by itself", ok, view("fps"))
    yield from press("live_record", "now it records", lambda: view("record") == "on", limit=15)
    yield 2.0
    yield from press("live_record", "stop", lambda: view("record") == "off" and a.live.recordings, limit=20)
    yield from press("live_stop", "camera off", lambda: not view("active"), limit=20)
