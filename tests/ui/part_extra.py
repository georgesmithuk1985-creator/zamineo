"""Everything that the other parts do not reach: suspicious moments, full screen, volume, brush options, queue, the small
job display in the top bar, transparent export, silent video, a lost original, drop from Windows, keyboard.
UI_DEFECTS: a silent clip with real picture jumps (so the quality control finds something). UI_VIDEO: any other clip."""
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kit import Kit                                                          # noqa: E402
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl                      # noqa: E402
from PySide6.QtGui import QDropEvent, QDragEnterEvent, QGuiApplication, QWindow       # noqa: E402

SRC, OTHER = os.environ["UI_DEFECTS"], os.environ["UI_VIDEO"]


def steps(ui):
    lang = os.environ.get("UI_LANG", "fa")
    k = Kit(ui, Path(sys.argv[3]), "extra_" + lang)
    v, press, a = k.v, k.press, ui.app
    P, J = lambda: v("project"), lambda: v("job")
    home = Path(sys.argv[2])
    film = home / "films" / "my film.mp4"
    film.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SRC, film)
    a.setLanguage(lang)
    a.setProMode(True)
    a.go("projects")
    yield 0.8
    # --- empty list, new project, drop ---
    yield from press("empty_action", "empty list: choose a video", lambda: ui.picker("") is not None)
    d = ui.picker("")
    d and d.setProperty("visible", False)
    a.go("home")
    yield 0.8
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(film))])
    spot = QPointF(ui.window.width() / 2, ui.window.height() / 2)
    enter = QDragEnterEvent(spot.toPoint(), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    QGuiApplication.sendEvent(ui.window, enter)
    yield 0.4
    ui.shot(f"{lang}_drop")
    QGuiApplication.sendEvent(ui.window, QDropEvent(spot, Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    ok = yield from k.until(lambda: P().get("id"), 30)
    k.record("home_import", "drop a video on the window", ok, P().get("name"))
    if not ok:
        a.importVideo(QUrl.fromLocalFile(str(film)).toString())
        yield from k.until(lambda: P().get("id"), 30)
    k.record("import", "a video without sound is recognised", not P()["info"].get("audio"), P()["info"].get("summary"))
    first = P()["id"]
    yield from press("step1_other_video", "choose another video", lambda: ui.picker("") is not None)
    d = ui.picker("")
    d and d.setProperty("visible", False)
    # --- open a studio from the library and use it for the open project ---
    a.go("library")
    yield 0.8
    use = v("backgrounds")[2]["id"]
    order = [b["id"] for b in v("backgrounds")]
    yield from press("studio_2", "open the studio", lambda: ui.find(name="editor_use") is not None)
    yield 0.4
    yield from press("editor_use", "use this studio", lambda: P().get("background_id") == use, detail=lambda: order.index(P().get("background_id")))
    yield 0.4
    if ui.find(name="dialog_close") is not None:
        yield from press("dialog_close", "close", lambda: ui.find(name="editor_use") is None)
    a.go("processing")
    # --- step 2: category filter ---
    a.setProcessingHeight(360)
    a.goStep(2)
    yield 0.8
    shown = lambda: sum(i.objectName().startswith("step2_studio_") for i in ui.items())
    before = shown()
    yield from press("step2_category", "open the categories", None)
    yield 0.4
    first_cat = next((i.objectName() for i in ui.items() if i.objectName().startswith("step2_category_") and not i.objectName().endswith(("_", "*"))), "step2_category_*")
    yield from press(first_cat, "show one category", lambda: shown() != before, detail=shown)
    yield from press("step2_category", "open the categories", None)
    yield 0.4
    yield from press("step2_category_", "all categories", lambda: shown() == before, detail=shown)
    a.selectBackground(v("backgrounds")[1]["id"])
    a.goStep(3)
    yield 0.6
    yield from press("step3_full", "choose the whole video", None)
    yield from press("step3_start", "start the whole video", lambda: J().get("active"), 20)
    # --- a second project waits in the queue ---
    a.importVideo(QUrl.fromLocalFile(OTHER).toString())
    yield from k.until(lambda: P().get("id") and P()["id"] != first, 30)
    a.setProcessingHeight(360)
    a.selectBackground(v("backgrounds")[0]["id"])
    a.go("home")
    yield 1.0
    ui.shot(f"{lang}_job_pill")
    yield from press("job_pill_pause", "pause from the top bar", lambda: J().get("paused"), 60)
    a.openProject(v("projects")[0]["id"])
    yield 0.5
    a.startPreview(0)
    yield 0.6
    k.record("queue", "the second job waits", len(v("queue")) >= 2, [(q.get("project_name"), q.get("status_text")) for q in v("queue")])
    a.go("processing")
    a.goStep(3)
    yield 0.8
    ui.shot(f"{lang}_queue")
    n = len(v("queue"))
    yield from press("step3_queue_remove_1", "take the waiting job out", lambda: len(v("queue")) == n - 1)
    a.go("home")
    yield 0.6
    yield from press("job_pill_pause", "continue from the top bar", lambda: not J().get("paused"), 20)
    yield from press("job_pill_cancel", "ask before cancelling", lambda: ui.find(name="confirm_no") is not None)
    yield from press("confirm_no", "do not cancel", lambda: J().get("active"))
    yield from press("job_pill", "go to the running job", lambda: v("page") == "processing" and P().get("id") == first)
    if P().get("id") != first:
        a.openProject(first)
    ok = yield from k.until(lambda: not J().get("active") and P().get("full_alpha"), 400)
    k.record("job", "whole video finished", ok, P().get("qc"))
    # --- suspicious moments ---
    issues = lambda: v("issues")
    k.record("issues", "the real picture jumps were found", len(issues()) > 0, [(i["frame"], i.get("kind_text")) for i in issues()][:6])
    a.goStep(4)
    yield 2.0
    ui.shot(f"{lang}_issues")
    core = lambda: ui.find(name="player_timeline").parentItem().property("core")
    if issues():
        rows = [i for i in issues() if i["status"] == "open"]
        yield from press("issue_0", "jump to the moment", lambda: core().property("position") > 0, detail=lambda: core().property("position"))
        yield 0.5
        ui.shot(f"{lang}_issue_open")
        yield from press("issue_reprocess", "calculate this part again", lambda: J().get("active") or issues()[0]["status"] != "open", 20)
        yield from k.job(300)
        still = [n for n, i in enumerate(issues()) if i["status"] == "open"]
        if still:
            if ui.find(name="issue_fix") is None:
                yield from press("issue_0", "open the moment", None)
                yield 0.4
            yield from press("issue_fix", "open the brush at this moment", lambda: ui.find(name="corrector_picture") is not None)
            yield 0.6
            item = ui.find(name="corrector_size")
            yield from k.slide("corrector_size", lambda: item.property("value"), 0.7)
            span = ui.find(name="corrector_span")
            yield from k.slide("corrector_span", lambda: span.property("value"), 0.5)
            yield from press("corrector_mode_keep", "mode: bring back", None)
            yield from press("corrector_done", "close the brush", lambda: ui.find(name="corrector_picture") is None)
            yield 0.4
            opened = sum(i["status"] == "open" for i in issues())
            if ui.find(name="issue_ignore") is None:
                yield from press("issue_0", "open the moment", None)
                yield 0.4
            yield from press("issue_ignore", "mark as fine", lambda: sum(i["status"] == "open" for i in issues()) == opened - 1)
    n = len(ui.toasts)
    a.stills.failed.emit("simulated failure of the live picture")                 # the only simulated event in this file
    ok = yield from k.until(lambda: len(ui.toasts) > n, 3)
    k.record("view_still", "a failed live picture is reported", ok, ui.toasts[-1:])
    a.setLook("exposure", 0.2)
    yield 0.5
    yield from press("step4_refresh", "refresh the comparison", lambda: J().get("active") or not P().get("pack_stale"), 20)
    yield from k.job(200)
    k.record("step4_refresh", "comparison is up to date", not P().get("pack_stale"))
    # --- player ---
    yield 1.5
    play = lambda: core().property("playing")
    vol = ui.find(name="player_volume")
    yield from k.slide("player_volume", lambda: vol.property("value"), 0.3)
    yield from press("player_full_screen", "full screen", lambda: ui.window.visibility() == QWindow.Visibility.FullScreen)
    yield 0.8
    ui.shot(f"{lang}_full_screen")
    yield from press("player_full_screen", "back to the window", lambda: ui.window.visibility() != QWindow.Visibility.FullScreen)
    # --- steps and export ---
    for n in (1, 2, 3, 4, 5):
        yield from press(f"step_{n}", "go to the step", lambda: v("step") == n)
        yield 0.4
    out = home / "a saved videos"
    out.mkdir(exist_ok=True)
    for x in ui.pickers():                                                     # the in-window dialog takes the first folder that it lists
        if x.property("title") == v("S")["save_to"]:
            x.setProperty("currentFolder", QUrl.fromLocalFile(str(home)))
    yield from press("export_folder_change", "choose another folder", lambda: ui.picker("") is not None)
    yield 1.0
    d = ui.picker("")
    if d:
        ui.pick(d, str(out))
        yield 0.4
    k.record("export_folder_change", "folder is stored", str(v("settings").get("export_folder", "")).replace("/", "\\") == str(out), v("settings").get("export_folder"))
    box = lambda n: ui.find(name=n)
    for combo, keys in (("export_fps", ("24", "25", "30", "60", "source")), ("export_quality", ("max", "small", "youtube"))):
        for key in keys:
            yield from press(combo, "open the list", None)
            yield 0.4
            yield from press(f"{combo}_{key}", "choose", lambda: str(box(combo).property("current")) == key)
            yield 0.3
    yield from press("export_quality", "open the list", None)
    yield 0.4
    yield from press("export_quality_custom", "own bitrate", lambda: ui.find(name="export_bitrate") is not None)
    yield from k.type("export_bitrate", "12")
    yield from press("export_resolution_1080", "1080p", None)
    yield from press("export_alpha", "transparent background", lambda: ui.find(name="export_alpha").property("checked"))
    ui.shot(f"{lang}_export_alpha")
    yield from press("export_start", "save with transparency", lambda: J().get("active"), 20)
    ok = yield from k.until(lambda: not J().get("active") and v("exportsList"), 300)
    e = (v("exportsList") or [{}])[0]
    k.record("export_alpha", "finished file passed every check", ok and e.get("verified"), [c["name"] for c in e.get("checks", []) if not c["ok"]] or f"{Path(e.get('path', '')).name}, {len(e.get('checks', []))} checks")
    k.record("export_folder_change", "file is in the chosen folder", Path(e.get("path", "")).parent == out)
    yield 0.8
    yield from press("export_checks", "show the measured checks", None)
    yield 0.6
    ui.shot(f"{lang}_export_checks")
    a.go("exports")
    yield 0.8
    yield from press("export_0_checks", "show the measured checks", None)
    yield 0.5
    ui.shot(f"{lang}_exports_checks")
    # --- small things ---
    yield from k.until(lambda: ui.find(name="toast_close_0") is None, 30)       # let old messages go, then use a fresh one
    a.verifyExport(e["id"])
    yield from k.until(lambda: ui.find(name="toast_close_0") is not None, 60)
    yield from press("toast_close_0", "close the message", None)
    a.go("home")
    yield 0.6
    yield from press("home_all_projects", "all projects", lambda: v("page") == "projects")
    yield 0.6
    yield from press("projects_new", "new project", lambda: ui.picker("") is not None)
    d = ui.picker("")
    d and d.setProperty("visible", False)
    yield 0.3
    # --- the preview only: export must refuse and lead to the whole video ---
    second = next(p["id"] for p in v("projects") if p["id"] != first)
    a.openProject(second)
    a.startPreview(0)
    yield from k.until(lambda: J().get("active"), 20)
    yield from k.job(300)
    a.goStep(5)
    yield 0.8
    yield from press("export_go_full", "leads to the whole video", lambda: v("step") == 3)
    yield 0.5
    yield from press("step3_next", "to the check", lambda: v("step") == 4)
    # --- lost original ---
    a.closeProject()
    moved = film.with_name("moved film.mp4")
    ok = yield from k.until(lambda: _move(film, moved), 15)
    a.openProject(first)
    yield 0.8
    a.goStep(1)
    yield 0.8
    k.record("source", "a moved original is noticed", P().get("source_missing"))
    ui.shot(f"{lang}_lost")
    yield from press("step1_relink", "search the video", lambda: ui.picker("") is not None)
    d = ui.picker("")
    d and ui.pick(d, OTHER)
    yield 2.0
    k.record("step1_relink", "a different video is refused", P().get("source_missing"), ui.toasts[-1:])
    yield 0.4
    yield from press("step1_relink", "search again", lambda: ui.picker("") is not None)
    d = ui.picker("")
    d and ui.pick(d, str(moved))
    ok = yield from k.until(lambda: not P().get("source_missing"), 30)
    k.record("step1_relink", "the moved video is connected again", ok, ui.toasts[-1:])
    bad = sum(not r["ok"] for r in k.rows)
    print(f"RESULT {k.part}: {len(k.rows) - bad} passed, {bad} failed", flush=True)


def _move(a, b):
    try:
        a.rename(b)
    except PermissionError:
        return False
    return True
