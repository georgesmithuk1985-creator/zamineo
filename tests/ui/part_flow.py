"""The five steps in simple mode with a real video: import, studio, preview, whole video, check, correction, export."""
import json
import os
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from PySide6.QtTest import QTest                                             # noqa: E402
from kit import Kit                                                          # noqa: E402

SRC = os.environ["UI_VIDEO"]
LIMIT = 600


def steps(ui):
    lang = os.environ.get("UI_LANG", "fa")
    k = Kit(ui, Path(sys.argv[3]), "flow_" + lang)
    v, press, a = k.v, k.press, ui.app
    P, J = lambda: v("project"), lambda: v("job")
    a.setLanguage(lang)
    a.setSetting("preview_seconds", 1)
    a.setSetting("processing_height", 720)
    a.go("home")
    yield 0.8
    # --- 1 import ---
    yield from press("home_import", "open the file dialog", lambda: ui.picker(v("S")["pick_video"]) is not None)
    d = ui.picker(v("S")["pick_video"])
    ui.pick(d, __file__)                                                     # not a video
    yield 1.5
    k.record("home_import", "a file that is no video gives a clear message", not P().get("id") and ui.toasts and ui.toasts[-1][0] == "error", ui.toasts[-1:] )
    a.go("home")
    yield 0.6
    yield from press("home_import", "open the file dialog again", lambda: ui.picker(v("S")["pick_video"]) is not None)
    from printivo_studio.ui.controller import Controller
    small, asked = Controller._thumb, threading.Event()
    Controller._thumb = staticmethod(lambda *x: (asked.wait(60), small(*x)))  # as on a completely busy computer
    ui.pick(ui.picker(v("S")["pick_video"]), SRC)
    ok = yield from k.until(lambda: P().get("id"), 30)
    k.record("home_import", "video becomes a project", ok and v("page") == "processing", P().get("info", {}).get("summary"))
    k.record("home_import", "nobody waits for the small picture", P().get("id") and P()["thumb"] == "")
    asked.set()
    Controller._thumb = staticmethod(small)
    ok = yield from k.until(lambda: P()["thumb"] and v("projects")[0]["thumb"], 90)
    k.record("home_import", "the small picture arrives later", ok)
    yield 1.0
    ui.shot(f"{lang}_step1")
    yield from press("project_rename", "ask for the name", lambda: ui.find(name="ask_field") is not None)
    yield from k.type("ask_field", "Test film")
    yield from press("ask_yes", "rename the project", lambda: P()["name"] == "Test film")
    yield from press("step1_next", "to step 2", lambda: v("step") == 2)
    # --- 2 studio ---
    yield 0.6
    yield from press("step2_studio_0", "choose a studio", lambda: P().get("background_id"), detail=lambda: P().get("background_name"))
    ok = yield from k.until(lambda: v("stillUrl"), 60)
    k.record("step2", "live picture of the presenter in the studio", ok, v("stillUrl")[-30:])
    yield 1.0
    ui.shot(f"{lang}_step2")
    look = lambda: json.dumps(P()["look"], sort_keys=True)
    old = look()
    yield from press("step2_natural", "match light and colour on", lambda: look() != old)
    yield 0.8
    yield from press("step2_natural", "off again", lambda: look() == old)
    fav = lambda: next(b for b in v("backgrounds") if b["id"] == P()["background_id"])["favorite"]
    f0 = fav()
    yield from press("step2_favourite", "favourite", lambda: fav() != f0)
    yield from press("step2_adjust", "open the editor", lambda: ui.find(name="editor_picture") is not None)
    ui.click(ui.find(name="editor_scale"), at=(0.4, 0.5))                      # a position needs a picture larger than the frame
    yield 0.5
    ui.drag(ui.find(name="editor_picture"), (0.5, 0.5), (0.6, 0.55))
    yield 0.4
    moved = next(b for b in v("backgrounds") if b["id"] == P()["background_id"])
    k.record("editor_picture", "drag the studio picture", (moved["x"], moved["y"]) != (0.0, 0.0), (moved["x"], moved["y"]))
    yield from press("editor_reset", "back to the middle", None)
    yield from press("dialog_close", "close", lambda: ui.find(name="editor_picture") is None)
    yield from press("step2_import", "open the picture dialog", lambda: ui.picker(v("S")["import_studios"]) is not None)
    ui.picker(v("S")["import_studios"]).setProperty("visible", False)
    yield 0.4
    yield from press("step2_next", "to step 3", lambda: v("step") == 3)
    # --- 3 processing ---
    yield 0.6
    ui.shot(f"{lang}_step3")
    yield from press("step3_full", "choose the whole video", None)
    yield from press("step3_preview", "choose the short preview", None)
    yield from press("step3_start", "start the preview", lambda: J().get("active"), 15)
    yield from k.until(lambda: J().get("done", 0) > 0, 90)
    ui.shot(f"{lang}_processing_now")
    yield from press("job_pause", "the click is answered at once", lambda: (J().get("pausing") or J().get("paused")) and (ui.find(name="job_pause").property("iconName") == "play"), 1)
    ok = yield from k.until(lambda: J().get("paused") and not J().get("pausing"), 60)
    k.record("job_pause", "pause", ok)
    n = J().get("done")
    yield 2.5
    k.record("job_pause", "nothing moves while paused", J().get("done") - n <= 3, f"{n} -> {J().get('done')}")
    yield from press("job_pause", "continue", lambda: not J().get("paused"), 15)
    ok = yield from k.until(lambda: not J().get("active") and P().get("pack_url"), 200)
    k.record("step3_start", "preview finished", ok, f"{P().get('qc')}")
    a.goStep(3)
    yield 0.6
    yield from press("step3_full", "choose the whole video", None)
    yield from press("step3_start", "start the whole video", lambda: J().get("active"), 15)
    yield from k.until(lambda: J().get("done", 0) > 5, 90)
    yield from press("job_cancel", "ask before cancelling", lambda: ui.find(name="confirm_yes") is not None)
    yield from press("confirm_yes", "cancel: the click is answered at once", lambda: not J().get("active") or J().get("can_pause") is False, 1)
    ok = yield from k.until(lambda: not J().get("active"), 60)
    k.record("job_cancel", "cancel", ok)
    a.goStep(3)
    yield 0.6
    yield from press("step3_full", "choose the whole video", None)
    yield from press("step3_start", "start again", lambda: J().get("active"), 15)
    ok = yield from k.until(lambda: not J().get("active") and P().get("full_alpha"), 400)
    k.record("step3_start", "whole video finished", ok, P().get("qc"))
    # --- 4 check ---
    a.goStep(4)
    ok = yield from k.until(lambda: ui.find(name="view_slider") is not None, 20)
    yield 2.0
    for view in ("side", "after", "before", "matte", "slider"):
        yield from press("view_" + view, "view", None)
        yield 0.5
        ui.shot(f"{lang}_view_{view}")
    line = lambda: ui.find(name="player_timeline")
    at = lambda: round(float(line().parentItem().property("core").property("position")), 1)      # milliseconds
    yield from press("player_play", "play", None)
    yield 1.0
    yield from press("player_play", "pause", None)
    f1 = at()
    k.record("player_play", "the picture moved", f1 > 0, f1)
    yield from press("player_forward", "one frame forward", lambda: at() > f1, detail=at)
    f2 = at()
    yield from press("player_back", "one frame back", lambda: at() < f2, detail=at)
    yield from k.slide("player_timeline", at, 0.25, action="jump on the time line")
    picture = ui.find(name="player_picture")
    grab = lambda: ui.window.grabWindow().copy(ui.centre(picture).x() - 60, 300, 40, 200)
    was = grab()
    ui.drag(picture, (0.5, 0.5), (0.25, 0.5))
    yield 0.5
    k.record("player_picture", "drag the divider: the picture beside the old place changed", grab() != was)
    ui.shot(f"{lang}_slider_moved")
    yield from press("zoom_in", "zoom in", None)
    yield from press("zoom_in", "zoom in more", None)
    yield 0.4
    ui.shot(f"{lang}_zoom")
    yield from press("zoom_out", "zoom out", None)
    yield from press("zoom_fit", "whole picture", None)
    yield from press("player_mute", "mute", None)
    yield from press("player_mute", "sound on", None)
    yield from press("step4_check_again", "measure again", lambda: J().get("active"), 15)
    yield from k.job(120)
    yield from press("step4_fix", "open the brush", lambda: ui.find(name="corrector_picture") is not None)
    yield 1.0
    yield from press("corrector_mode_remove", "mode: cut away", None)
    canvas = ui.find(name="corrector_picture")
    ui.drag(canvas, (0.30, 0.30), (0.36, 0.40))
    yield 0.4
    yield from press("corrector_undo", "undo the stroke", None)
    ui.drag(canvas, (0.30, 0.30), (0.36, 0.40))
    yield 0.4
    yield from press("corrector_clear", "clear all strokes", None)
    ui.drag(canvas, (0.30, 0.30), (0.36, 0.40))
    yield 0.4
    ui.shot(f"{lang}_brush")
    k.record("corrector_picture", "draw on the picture", not ui.find(name="corrector_undo").property("blockedReason"))
    yield from press("corrector_apply", "the click is answered at once", lambda: any(t[1] == a.t("info_correcting") for t in ui.toasts[-2:]), 1)
    ok = yield from k.until(lambda: v("corrections"), 60)
    k.record("corrector_apply", "apply the correction", ok, v("corrections")[:1])
    yield from k.job(200)
    yield from press("correction_undo_0", "undo the correction", lambda: not v("corrections"), 15)
    yield from k.job(200)
    yield from press("corrector_done", "close the brush", lambda: ui.find(name="corrector_picture") is None)
    yield from press("step4_next", "to step 5", lambda: v("step") == 5)
    # --- 5 export ---
    yield 0.8
    ui.shot(f"{lang}_step5")
    for name in ("export_codec_h264", "export_codec_h265", "export_resolution_1440", "export_resolution_1080", "export_resolution_2160"):
        yield from press(name, "choose", None)
    yield from press("export_youtube", "YouTube preset", None)
    yield from press("export_resolution_1080", "1080p for a quick test", None)
    yield from press("export_start", "save the video", lambda: J().get("active"), 15)
    ok = yield from k.until(lambda: not J().get("active") and v("exportsList"), 300)
    e = (v("exportsList") or [{}])[0]
    k.record("export_start", "finished file passed every check", ok and e.get("verified"), [c["name"] for c in e.get("checks", []) if not c["ok"]] or f"{len(e.get('checks', []))} checks")
    yield 1.0
    ui.shot(f"{lang}_exported")
    for name in ("export_play", "export_folder"):
        n = len(ui.opened)
        yield from press(name, "open", lambda: len(ui.opened) > n, detail=lambda: ui.opened[-1][-60:])
    yield from press("export_check", "measure the file again", lambda: ui.toasts and ui.toasts[-1][0] in ("success", "warning"), 60)
    a.go("exports")
    yield 1.0
    ui.shot(f"{lang}_exports")
    for name in ("export_0_play", "export_0_folder"):
        n = len(ui.opened)
        yield from press(name, "open", lambda: len(ui.opened) > n, detail=lambda: ui.opened[-1][-60:])
    yield from press("export_0_check", "measure the file again", None)
    file = Path(e["path"])
    yield from press("export_0_remove", "ask before removing", lambda: ui.find(name="confirm_yes") is not None)
    yield from press("confirm_yes", "remove from the list", lambda: not v("exportsList"))
    k.record("export_0_remove", "the video file itself stays", file.exists(), file.name)
    # --- projects ---
    a.go("projects")
    yield 0.8
    ui.shot(f"{lang}_projects")
    QTest.mouseMove(ui.window, ui.centre(ui.find(name="project_0")))
    yield 0.3
    yield from press("project_0_more", "open the card menu", lambda: ui.find(name="project_menu_open") is not None)
    yield from press("project_menu_open", "open the project", lambda: v("page") == "processing")
    yield 0.5
    yield from press("project_close", "close the project", lambda: not P().get("id"))
    a.go("projects")
    yield 0.6
    for item in ("rename", "delete"):
        QTest.mouseMove(ui.window, ui.centre(ui.find(name="project_0")))
        yield 0.3
        yield from press("project_0_more", "open the card menu", lambda: ui.find(name="project_menu_" + item) is not None)
        if item == "rename":
            yield from press("project_menu_rename", "ask for the name", lambda: ui.find(name="ask_field") is not None)
            yield from k.type("ask_field", "Second name")
            yield from press("ask_yes", "rename", lambda: v("projects")[0]["name"] == "Second name")
        else:
            yield from press("project_menu_delete", "ask before deleting", lambda: ui.find(name="confirm_yes") is not None)
            yield from press("confirm_yes", "delete the project", lambda: not v("projects"), 20)
    k.record("project_menu_delete", "the original video stays", Path(SRC).exists())
    k.record("project_menu_delete", "the exported video stays", file.exists())
    bad = sum(not r["ok"] for r in k.rows)
    print(f"RESULT {k.part}: {len(k.rows) - bad} passed, {bad} failed", flush=True)
