"""Choosing between several cameras and microphones. Two clips play the parts of two cameras; a guard refuses to start anything that is not a
clip, so no real camera is opened. For the removal of the virtual camera only the request to Windows is checked, nothing is run."""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kit import Kit                                                          # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def steps(ui):
    from printivo_studio.ui import live as module
    lang = os.environ.get("UI_LANG", "fa")
    k = Kit(ui, Path(sys.argv[3]), "live_devices_" + lang)
    press, a = k.press, ui.app
    live, view, opt = a.live, lambda n: a.live.view.get(n), lambda n: a.live.options.get(n)
    big, small = os.environ.pop("PRINTIVO_LIVE_CLIP"), f"file:{(ROOT / 'samples/input/public/sample2.mp4').as_posix()}"
    plugged = dict(cameras=[dict(id=big, name="Camera A"), dict(id=small, name="Camera B")], microphones=[dict(id=big, name="Microphone A")])
    started, send = [], live._send

    def guarded(cmd, **values):
        if cmd == "devices":                                                  # the list of this computer is replaced by the two clips
            live.devices = {kind: list(items) for kind, items in plugged.items()}
            return live._refresh_options()
        if cmd == "start":
            if not values["camera"].startswith("file:") or not (values["microphone"] == "" or values["microphone"].startswith("file:")):
                raise RuntimeError("the test must not open a real device")
            started.append((values["camera"], values["microphone"]))
        send(cmd, **values)
    live._send = guarded
    size = lambda: tuple(live.numbers.get("camera", ()))
    a.setLanguage(lang)
    a.go("live")
    yield 1.0
    yield from press("live_tab_devices", "tab", None)
    yield 0.4
    k.record("live_camera", "both cameras are in the list", [d["label"] for d in opt("cameras")] == ["Camera A", "Camera B"], opt("cameras"))
    yield from press("live_start", "switch on with the first camera", lambda: view("on") and view("camera") == "on" and size() == (1920, 1080), limit=40, detail=size)
    yield from press("live_camera", "open the list", lambda: ui.find(name="live_camera_" + small) is not None)
    yield 0.4
    ui.shot(f"{lang}_live_pick")
    yield from press("live_camera_" + small, "other camera while the picture is on", lambda: opt("camera") == small and view("on") and view("camera") == "on" and size() not in ((), (0, 0), (1920, 1080)), limit=40, detail=size)
    k.record("live_camera", "the helper was started with the chosen one", started[-1][0] == small and live._get("camera") == small, len(started))
    yield from press("live_microphone", "open the list", lambda: ui.find(name="live_microphone_none") is not None)
    yield 0.4
    yield from press("live_microphone_none", "without a microphone", lambda: opt("microphone") == "none" and started[-1][1] == "" and view("on") and view("microphone") == "none", limit=40, detail=lambda: view("microphone"))
    yield from press("live_microphone", "open the list again", lambda: ui.find(name="live_microphone_" + big) is not None)
    yield 0.4
    yield from press("live_microphone_" + big, "with the microphone", lambda: opt("microphone") == big and started[-1][1] == big and view("microphone") == "on", limit=40, detail=lambda: view("microphone"))
    yield from press("live_stop", "camera off", lambda: not view("active"), limit=20)
    plugged["cameras"].pop()
    live._put("camera", "usb-camera-c")                                       # chosen last time, not plugged in today (names of clips are never looked up)
    yield from press("live_refresh", "chosen camera is gone: the first one is offered", lambda: opt("camera") == big and len(opt("cameras")) == 1)
    k.record("live_camera", "the choice is kept for the day it is back", live._get("camera") == "usb-camera-c", live._get("camera"))
    # --- removal of the virtual camera ---
    asked, real = [], (module.run_as_admin, module.camera_state)
    module.run_as_admin = lambda program, what: asked.append((Path(program).name, what)) or 0
    module.camera_state = lambda: "missing" if asked else "ready"
    live.virtual_state = "ready"
    live._refresh()
    yield 0.4
    yield from press("live_tab_cast", "tab", None)
    yield 0.4
    yield from press("live_virtual_remove", "asks Windows to remove exactly this camera", lambda: asked == [("ZamineoCamera.exe", "uninstall")] and view("virtual_state") == "missing" and not view("virtual_busy"), detail=lambda: asked)
    module.run_as_admin, module.camera_state = real
    # --- the helper goes home after a minute; the camera must work at once when the user comes back ---
    plugged["cameras"].append(dict(id=small, name="Camera B"))
    a.go("home")
    yield 1.0
    before = live.proc
    live._quit_if_idle()                                                      # what the timer does after a minute
    k.record("live_page", "the helper is let go, nothing waits for it", before is not None and live.proc is None and not view("active"))
    a.go("live")
    yield 0.6
    yield from press("live_start", "switch on right after coming back", lambda: view("on") and view("camera") == "on" and live.proc is not before, limit=40, detail=lambda: (view("session"), view("camera")))
    begin = time.time()
    live.shutdown()
    k.record("live_page", "closing the program with the camera on does not keep the user waiting", live.goodbye and live.proc is None and time.time() - begin < 6, f"{time.time() - begin:.1f} s")
