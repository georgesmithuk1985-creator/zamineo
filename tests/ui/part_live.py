"""The page "Live" with the real helper process. A clip plays the part of camera and microphone (PRINTIVO_LIVE_CLIP), a receiver on this
computer plays the part of the broadcast server. Nothing leaves the computer and no camera is opened."""
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kit import Kit                                                          # noqa: E402

KEY, PORT = "test-stream-key-4711", 19372


def steps(ui):
    k = Kit(ui, Path(sys.argv[3]), "live_" + os.environ.get("UI_LANG", "fa"))
    v, press, a = k.v, k.press, ui.app
    live, lang, shots = a.live, os.environ.get("UI_LANG", "fa"), Path(sys.argv[3])
    view, opt = lambda n: live.view.get(n), lambda n: live.options.get(n)
    a.setLanguage(lang)
    a.go("home")
    yield 0.8
    yield from press("nav_live", "open page", lambda: v("page") == "live")
    ok = yield from k.until(lambda: opt("has_camera") and len(opt("cameras")) > 0, 15)
    k.record("live_page", "devices are listed", ok, len(opt("cameras") or []))
    yield 0.5
    ui.shot(f"{lang}_live_off")
    yield from press("live_start", "camera on", lambda: view("on") and view("fps") > 5, limit=30, detail=lambda: view("fps"))
    yield 1.5
    ui.shot(f"{lang}_live_on")
    screen = next((i for i in ui.items() if i.metaObject().className().startswith("QQuickVideoOutput") or i.property("videoSink") is not None), None)
    size = screen.property("videoSink").videoSize() if screen else None
    k.record("live_preview", "pictures arrive in the preview", size is not None and size.width() == 1920 and size.height() == 1080, size)
    yield from press("live_mute", "mute", lambda: view("muted") is True)
    yield from press("live_mute", "sound on again", lambda: view("muted") is False)
    # --- studio and look ---
    before = opt("studio")
    yield from press("live_studio_2", "another studio while live", lambda: opt("studio") != before)
    yield 1.2
    ui.shot(f"{lang}_live_studio2")
    yield from press("live_tab_look", "tab", None)
    for name, to in (("fg_scale", 0.3), ("fg_x", 0.7), ("fg_y", 0.6), ("bg_blur", 0.6), ("bg_scale", 0.4), ("exposure", 0.7), ("temperature", 0.7), ("color_match", 0.5), ("light_wrap", 0.4), ("shadow", 0.5), ("edge_shift", 0.6)):
        yield from k.slide("live_" + name, lambda: opt("look")[name], to)
    yield 1.0
    ui.shot(f"{lang}_live_look")
    yield from press("live_look_reset", "back to normal", lambda: opt("look")["fg_scale"] == 1 and opt("look")["shadow"] == 0)
    # --- devices ---
    yield from press("live_tab_devices", "tab", None)
    yield 0.4
    ui.shot(f"{lang}_live_devices")
    yield from press("live_refresh", "search again", None)
    yield from k.slide("live_gain", lambda: opt("gain"), 0.7)
    yield from k.slide("live_delay", lambda: opt("delay"), 0.7)
    yield from press("live_mirror", "mirror off", lambda: opt("mirror") is False)
    yield from press("live_mirror", "mirror on", lambda: opt("mirror") is True)
    yield from press("live_raw", "camera file on", lambda: opt("raw") is True)
    yield from press("live_height_720", "720p while the camera is on", lambda: opt("height") == 720 and view("on") and view("fps") > 5, limit=30, detail=lambda: view("fps"))
    yield from press("live_quality_light", "lighter edges", lambda: opt("quality") == "light" and view("on") and view("fps") > 5, limit=30, detail=lambda: view("fps"))
    yield from press("live_quality_exact", "exact edges", lambda: opt("quality") == "exact" and view("on") and view("fps") > 5, limit=30)
    yield from press("live_height_1080", "1080p", lambda: opt("height") == 1080 and view("on") and view("fps") > 5, limit=30)
    # --- recording ---
    yield from press("live_record", "record", lambda: view("record") == "on" and view("record_time") > 1.5, detail=lambda: view("record_time"))
    ui.shot(f"{lang}_live_recording")
    live.setOption("height", 720)
    k.record("live_height", "size is locked while recording", opt("height") == 1080)
    # --- broadcast ---
    yield from press("live_tab_cast", "tab", None)
    yield 0.4
    ui.shot(f"{lang}_live_cast")
    yield from press("live_youtube", "opens YouTube Studio in the browser", lambda: any("youtube.com/live_dashboard" in x for x in ui.opened))
    yield from press("live_platform_custom", "other address", lambda: opt("platform") == "custom")
    yield 0.3
    receiver = None
    if opt("key_hint"):
        print("SKIP: a real key is stored for the custom address; it is left alone", flush=True)
    else:
        yield from k.type("live_address", f"rtmp://127.0.0.1:{PORT}/live2")
        yield from k.type("live_key", KEY)
        yield from press("live_key_save", "key into Windows Credential Manager", lambda: opt("key_hint") and KEY not in opt("key_hint"), detail=lambda: opt("key_hint"))
        k.record("live_address", "address kept", opt("address") == f"rtmp://127.0.0.1:{PORT}/live2", opt("address"))
        yield from press("live_bitrate_4.5", "data rate", lambda: opt("bitrate") == 4.5)
        out = shots / f"received_{lang}.mkv"
        receiver = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-listen", "1", "-i", f"rtmp://127.0.0.1:{PORT}/live2/{KEY}", "-c", "copy", str(out)],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        yield 1.5
        yield from press("live_broadcast", "asks before going live", lambda: ui.find(name="confirm_yes") is not None and view("broadcast") == "off")
        yield 0.5
        ui.shot(f"{lang}_live_ask")
        yield from press("confirm_yes", "go live", lambda: view("broadcast") == "on" and view("live_time") > 3, limit=25, detail=lambda: view("live_time"))
        ui.shot(f"{lang}_live_casting")
        ui.window.close()
        yield 0.6
        k.record("window", "closing asks while live", ui.window.isVisible() and ui.find(name="confirm_no") is not None)
        yield from press("confirm_no", "stay", None)
        yield 0.6
        yield from press("live_broadcast", "asks before the end", lambda: ui.find(name="confirm_yes") is not None)
        yield from press("confirm_yes", "end the broadcast", lambda: view("broadcast") == "off", limit=20)
        k.record("live_record", "recording goes on after the broadcast", view("record") == "on")
        try:
            receiver.wait(6)
        except subprocess.TimeoutExpired:
            receiver.kill()
        k.record("broadcast", "server received the picture", out.exists() and out.stat().st_size > 500_000, out.stat().st_size if out.exists() else 0)
        yield from press("live_key_remove", "key removed", lambda: not opt("key_hint"))
    yield from press("live_platform_youtube", "YouTube", lambda: opt("platform") == "youtube")
    # --- virtual camera: the question only, Windows would ask for the administrator ---
    if view("virtual_state") == "missing":
        yield from press("live_virtual_install", "explains before Windows asks", lambda: ui.find(name="confirm_no") is not None)
        yield 0.4
        ui.shot(f"{lang}_live_virtual")
        yield from press("confirm_no", "back", lambda: view("virtual_state") == "missing" and not view("virtual_busy"))
        yield 0.5
    # --- end of the recording, files ---
    yield from press("live_record", "stop recording", lambda: view("record") == "off", limit=20)
    yield from press("live_tab_files", "tab", None)
    yield from k.until(lambda: len(live.recordings) >= 2, 5)
    yield 0.4
    ui.shot(f"{lang}_live_files")
    files = {r["raw"]: Path(r["path"]) for r in live.recordings}
    from printivo_studio.media.probe import probe
    for raw in (False, True):
        i = probe(files[raw]) if raw in files else None
        k.record("recording", "camera file" if raw else "finished file", i is not None and (i.width, i.height) == (1920, 1080) and i.duration > 3 and bool(i.audio_codec), i and f"{i.width}x{i.height} {i.duration:.1f}s {float(i.nominal_fps):.2f} fps {i.audio_codec}")
    yield from press("live_file_0_folder", "show in folder", lambda: any("explorer" in x for x in ui.opened))
    n = len(ui.opened)
    yield from press("live_file_0_play", "play", lambda: len(ui.opened) > n)
    yield from press("live_stop", "camera off", lambda: not view("active"), limit=15)
    yield 0.6
    ui.shot(f"{lang}_live_off_again")
    row = next(i for i, r in enumerate(live.recordings) if r["raw"])
    count = len(v("projects"))
    yield from press(f"live_file_{row}_edit", "camera file into the exact processing", lambda: v("page") == "processing" and len(v("projects")) == count + 1, limit=20)
    yield 0.8
    # --- a crash of the helper ---
    a.go("live")
    yield 0.8
    yield from press("live_start", "camera on again", lambda: view("on") and view("fps") > 5, limit=30)
    live.proc.kill()
    ok = yield from k.until(lambda: view("session") == "failed" and view("error"), 8)
    yield 0.5
    ui.shot(f"{lang}_live_crash")
    k.record("live_page", "a crash of the helper is shown", ok, view("error"))
    yield from press("live_start", "starts again after the crash", lambda: view("on") and view("fps") > 5, limit=30)
    yield from press("live_stop", "camera off", lambda: not view("active"), limit=15)
