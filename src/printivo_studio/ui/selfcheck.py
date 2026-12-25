"""Zamineo.exe --selfcheck <folder> [video]: tests the installed program without touching the user's projects.

The window opens beside the desktop with an empty library inside <folder>. With a video the check also makes a
one-second preview and a complete export. Results: <folder>/selfcheck.json and pictures of the window."""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
import traceback
from pathlib import Path


def main(folder: str, video: str = "") -> int:
    out = Path(folder).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ["PRINTIVO_HOME"] = str(out / "home")                       # own settings, own library, own key names
    from PySide6.QtCore import QTimer, QUrl, Qt, qInstallMessageHandler
    from PySide6.QtGui import QGuiApplication
    from ..core import paths
    from ..core.logs import setup_logging
    from .app import load_texts, open_splash, open_window

    rows: list[dict] = []

    def note(name: str, ok: bool, detail="") -> None:
        rows.append(dict(check=name, ok=bool(ok), detail=str(detail)[:400]))
        (out / "selfcheck.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), "utf-8")

    qt_texts: list[str] = []
    qInstallMessageHandler(lambda kind, ctx, text: qt_texts.append(text))
    app = QGuiApplication(sys.argv[:1])
    paths.ensure_data_folders()
    setup_logging(paths.logs_dir(), "app")
    note("program", True, dict(exe=sys.executable, frozen=paths.is_frozen(), python=sys.version.split()[0]))
    for tool in ("ffmpeg", "ffprobe"):
        found = shutil.which(tool) or ""
        note(tool, bool(found) and (not paths.is_frozen() or str(paths.app_dir()).lower() in found.lower()), found)
    splash = open_splash(load_texts(), visible=False)
    note("start screen", bool(splash.rootObjects()) and not [t for t in qt_texts if ".qml" in t], qt_texts[:3])
    controller, engine = open_window()
    broken = [t for t in qt_texts if ".qml" in t]
    note("window", bool(engine.rootObjects()) and not broken, broken[:3])
    if not engine.rootObjects():
        return 1
    window = engine.rootObjects()[0]
    window.setProperty("flags", int(Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus))
    window.setPosition(-6000, 100)
    v = controller.property

    def until(cond, limit):
        end = time.time() + limit
        while time.time() < end:
            if cond():
                return True
            yield 0.1
        return False

    def shot(name):
        window.grabWindow().save(str(out / f"{name}.jpg"), None, 90)

    def steps():
        yield 1.5
        for lang in ("en", "fa"):
            controller.setLanguage(lang)
            for page in ("home", "library", "settings", "about"):
                controller.go(page)
                yield 0.9
                shot(f"{lang}_{page}")
        note("engines", any(e["available"] for e in v("engines")), [(e["key"], e["available"], e["reason"]) for e in v("engines")])
        note("studios", len(v("backgrounds")) > 0, len(v("backgrounds")))
        try:
            from ..providers.credentials import Credentials
            store = Credentials()
            store.save("selfcheck", "test-value-123")
            store_ok = store.get("selfcheck") == "test-value-123"
            store.remove("selfcheck")
            note("key storage", store_ok, "Windows Credential Manager")
        except Exception as exc:
            note("key storage", False, repr(exc))
        if not video:
            return
        controller.setSetting("preview_seconds", 1)
        controller.setProcessingHeight(720)
        controller.importVideo(QUrl.fromLocalFile(str(Path(video).resolve())).toString())
        ok = yield from until(lambda: v("project").get("id"), 60)
        note("import", ok, v("project").get("info", {}).get("summary"))
        if not ok:
            return
        controller.setProcessingHeight(720)
        controller.selectBackground(v("backgrounds")[0]["id"])
        controller.goStep(2)
        ok = yield from until(lambda: v("stillUrl"), 180)
        note("live view", ok, v("stillUrl"))
        for name, start in (("preview", lambda: controller.startPreview(0)), ("whole video", controller.startProcessing),
                            ("export 2160p", lambda: controller.startExport(json.dumps(dict(height=2160, fps="source", codec="h265", quality="youtube"))))):
            t = time.time()
            start()
            yield from until(lambda: v("job").get("active"), 20)
            yield from until(lambda: not v("job").get("active"), 1800)
            if name.startswith("export"):
                e = (v("exportsList") or [{}])[0]
                note(name, e.get("verified"), dict(path=e.get("path"), checks=len(e.get("checks", [])), failed=[c["name"] for c in e.get("checks", []) if not c["ok"]], seconds=round(time.time() - t)))
            else:
                note(name, v("project").get("pack_url"), f"{round(time.time() - t)} s")
            yield 1.5
            shot("job_" + name.split()[0])

    run, state, code = steps(), {"until": 0.0}, [0]

    def tick():
        if time.time() < state["until"]:
            return
        try:
            state["until"] = time.time() + next(run)
        except StopIteration:
            timer.stop()
            app.quit()
        except Exception:
            note("selfcheck", False, traceback.format_exc()[-380:])
            timer.stop()
            app.quit()
    timer = QTimer(interval=50)
    timer.timeout.connect(tick)
    timer.start()
    app.exec()
    controller.shutdown()
    broken = [t for t in qt_texts if ".qml" in t]
    note("qt messages", not broken, broken[:5] or qt_texts[:3])
    code[0] = 0 if all(r["ok"] for r in rows) else 1
    note("finished", code[0] == 0)
    os._exit(code[0])
