"""The photograph of the empty room on the page "Live", with the real helper. PRINTIVO_LIVE_CLIP: a clip of a room without presenter
(UI_SOMEBODY=1: with one, then the program has to notice that somebody is still there)."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kit import Kit                                                          # noqa: E402


def steps(ui):
    lang, somebody = os.environ.get("UI_LANG", "fa"), os.environ.get("UI_SOMEBODY") == "1"
    k = Kit(ui, Path(sys.argv[3]), f"room{'_somebody' if somebody else ''}_{lang}")
    v, press, a = k.v, k.press, ui.app
    view, said = lambda n: a.live.view.get(n), []
    a.toast.connect(lambda kind, text: said.append((kind, text)))
    a.setLanguage(lang)
    a.go("live")
    yield from k.until(lambda: a.live.options.get("has_camera"), 15)
    yield from press("live_tab_look", "tab", None)
    yield 0.4
    button = lambda: ui.find(name="live_room")
    k.record("live_room", "says that the camera has to be on first", bool(button().property("blockedReason")), button().property("blockedReason"))
    yield from press("live_start", "camera on", lambda: view("on") and view("fps") > 5, limit=40, detail=lambda: view("fps"))
    yield from press("live_tab_look", "tab", None)
    yield 0.5
    yield from press("live_room", "the countdown begins", lambda: view("room") == "wait" and view("room_left") > 0, detail=lambda: view("room_left"))
    yield 0.6
    ui.shot(f"{lang}_room_wait")
    yield from press("live_room_forget", "stop before the photograph", lambda: view("room") == "off")
    yield 1.0
    k.record("live_room", "nothing was photographed after the stop", view("room") == "off")
    yield from press("live_room", "once more", lambda: view("room") == "wait")
    ok = yield from k.until(lambda: view("room") != "wait", 12)
    yield 0.4
    ui.shot(f"{lang}_room_done{'_somebody' if somebody else ''}")
    if somebody:
        k.record("live_room", "notices that somebody is still in the picture", ok and view("room") == "person" and any(t == a.t("live_err_person") for _, t in said), (view("room"), said[-1:]))
    else:
        k.record("live_room", "the room is photographed", ok and view("room") == "ready" and any(t == a.t("live_ok_room") for _, t in said), (view("room"), said[-1:]))
        yield 3.0
        k.record("live_room", "the picture goes on", view("fps") > 5, view("fps"))
        yield from press("live_stop", "camera off", lambda: not view("active"), limit=15)
        yield from press("live_start", "camera on again", lambda: view("on") and view("fps") > 5, limit=40)
        k.record("live_room", "the photograph is still known", view("room") == "ready", view("room"))
        yield from press("live_tab_look", "tab", None)
        yield 0.4
        yield from press("live_room_forget", "forget it", lambda: view("room") == "off")
    yield from press("live_stop", "camera off", lambda: not view("active"), limit=15)
    bad = sum(not r["ok"] for r in k.rows)
    print(f"RESULT {k.part}: {len(k.rows) - bad} passed, {bad} failed", flush=True)
