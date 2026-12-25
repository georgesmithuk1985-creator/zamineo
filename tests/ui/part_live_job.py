"""A video is processed while the camera is switched on: the job makes room, waits, and goes on by itself afterwards."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from PySide6.QtCore import QUrl                                              # noqa: E402
from kit import Kit                                                          # noqa: E402

LIMIT = 600


def steps(ui):
    lang = os.environ.get("UI_LANG", "fa")
    k = Kit(ui, Path(sys.argv[3]), "live_job_" + lang)
    v, press, a = k.v, k.press, ui.app
    J, view = lambda: v("job"), lambda n: a.live.view.get(n)
    a.setLanguage(lang)
    a.setSetting("preview_seconds", 3)
    a.setSetting("processing_height", 720)
    a.importVideo(QUrl.fromLocalFile(os.environ["UI_VIDEO"]).toString())
    yield from k.until(lambda: v("project").get("id"), 30)
    a.goStep(2)
    yield 0.8
    yield from press("step2_studio_0", "choose a studio", lambda: v("project").get("background_id"))
    a.goStep(3)
    yield 0.8
    yield from press("step3_preview", "short preview", None)
    yield from press("step3_start", "start the job", lambda: J().get("active"), 15)
    yield from k.until(lambda: J().get("done", 0) > 0, 90)
    a.go("live")
    yield 0.8
    yield from press("live_start", "asks because a video is being processed", lambda: ui.find(name="confirm_yes") is not None and not view("active"))
    yield 0.4
    ui.shot(f"{lang}_live_job")
    yield from press("confirm_yes", "camera on, the job waits", lambda: view("on") and view("fps") > 5 and J().get("paused"), limit=40)
    n = J().get("done")
    yield 2.0
    k.record("live_start", "nothing of the job moves while the camera is on", J().get("done") == n and J().get("active"), f"{n} -> {J().get('done')}")
    a.go("processing")
    a.goStep(3)
    yield 0.8
    k.record("camera_on", "the menu shows on every page that the camera is on", ui.find(name="camera_on") is not None)
    ui.shot(f"{lang}_live_job_waits")
    a.resumeJob()
    yield 1.5
    k.record("job_pause", "continue waits for the camera", J().get("paused") and ui.toasts[-1][0] == "info", ui.toasts[-1:])
    a.go("live")
    yield 0.8
    k.record("live_page", "the camera stays on while another page is open", view("on") and view("fps") > 5, view("fps"))
    yield from press("live_stop", "camera off, the job goes on", lambda: not view("active") and not J().get("paused"), limit=20)
    ok = yield from k.until(lambda: not J().get("active") and v("project").get("pack_url"), 200)
    k.record("live_stop", "the job is finished", ok, v("project").get("qc"))

    # --- a job that is started while the camera is already on ---
    a.go("live")
    yield 0.8
    yield from press("live_start", "camera on again", lambda: view("on") and view("fps") > 5, limit=40)
    a.go("processing")
    a.goStep(3)
    yield 0.8
    yield from press("step3_full", "choose the whole video", None)
    yield from press("step3_start", "start a job beside the camera: it waits", lambda: ui.toasts and ui.toasts[-1][0] == "info" and not J().get("active") and len(v("queue")) == 1, 10)
    ui.shot(f"{lang}_live_job_queued")
    a.go("live")
    yield 0.8
    yield from press("live_stop", "camera off, the waiting job begins by itself", lambda: not view("active") and J().get("active"), limit=30)
    ok = yield from k.until(lambda: not J().get("active") and v("project").get("status") == "processed", 250)
    k.record("live_stop", "the job that waited is finished", ok, v("project").get("status_text"))
