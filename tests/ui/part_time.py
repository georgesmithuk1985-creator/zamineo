"""A small video with the slowest choice: the window says before the start how long it takes, why, and what is faster.
UI_SMALL: a clip with fewer than 1080 lines."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from PySide6.QtCore import QUrl                                              # noqa: E402
from kit import Kit                                                          # noqa: E402


def steps(ui):
    lang = os.environ.get("UI_LANG", "fa")
    k = Kit(ui, Path(sys.argv[3]), "time_" + lang)
    v, a = k.v, ui.app
    P = lambda: v("project")
    note = lambda name: next((x.property("text") for x in ui.items() if x.objectName() == name and x.isVisible()), "")
    a.setLanguage(lang)
    a.importVideo(QUrl.fromLocalFile(os.environ["UI_SMALL"]).toString())
    yield from k.until(lambda: P().get("id"), 30)
    pid = P()["id"]
    a.selectBackground(v("backgrounds")[0]["id"])
    a.store.update_project(pid, info={**a.store.get_project(pid)["info"], "frames": 1776, "duration": 59.2})      # as long as the owner's clip
    a.setProMode(True)
    a.setEngine("rvm_hair")
    a.setProcessingHeight(2160)
    a.goStep(3)
    yield from k.until(lambda: ui.find(name="step3_full"), 20)
    yield from k.press("step3_full", "whole video chosen", lambda: note("slow_note"), detail=lambda: note("slow_note"))
    k.record("size_note", "says which size is used", "1080" in note("size_note").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")), note("size_note"))
    k.record("step3_full", "time is shown before the start", bool(P()["estimate"]["full_text"]), P()["estimate"]["full_text"])
    yield 0.6
    ui.shot(f"{lang}_time_slow")
    a.setEngine("rvm_resnet50")
    ok = yield from k.until(lambda: not note("slow_note"), 5)
    k.record("engine_rvm_resnet50", "no warning with the stable engine", ok, P()["estimate"]["full_text"])
    a.goStep(5)
    yield 1.0
    k.record("step5", "saving time is shown before the first export", bool(P()["estimate"]["export_text"]), P()["estimate"]["export_text"])
    bad = sum(not r["ok"] for r in k.rows)
    print(f"RESULT {k.part}: {len(k.rows) - bad} passed, {bad} failed", flush=True)
