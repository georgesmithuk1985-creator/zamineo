"""The program is killed while it works (like a power cut), then started again. Run twice with the same home folder:
UI_PHASE=1 starts a job and kills everything without a goodbye (UI_CLOSE=1: closes it like the user does), UI_PHASE=2 checks what the
next start does.
PRINTIVO_SEG=20 must be set: pieces of 20 pictures, else the short film is one piece and is finished before the kill."""
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from PySide6.QtCore import QUrl                                              # noqa: E402
from kit import Kit                                                          # noqa: E402

FILM = os.environ["UI_VIDEO"]


def steps(ui):
    lang, phase = os.environ.get("UI_LANG", "fa"), os.environ["UI_PHASE"]
    assert os.environ.get("PRINTIVO_SEG") == "20", "set PRINTIVO_SEG=20"
    k = Kit(ui, Path(sys.argv[3]), f"restart{phase}_{lang}")
    v, a = k.v, ui.app
    P, J = lambda: v("project"), lambda: v("job")
    pieces = lambda: sorted(p for p in Path(sys.argv[2]).rglob("alpha/seg_*.mkv") if p.with_name(p.stem.replace("seg", "state") + ".npz").exists())      # finished ones
    if phase == "1":
        a.setLanguage(lang)
        a.setSetting("processing_height", 720)
        a.importVideo(QUrl.fromLocalFile(FILM).toString())
        yield from k.until(lambda: P().get("id"), 30)
        a.setProcessingHeight(720)
        a.selectBackground(v("backgrounds")[0]["id"])
        a.startProcessing()
        ok = yield from k.until(lambda: len(pieces()) >= 2 and J().get("active"), 400)
        k.record("job", "killed in the middle of the work", ok, f"finished pieces {len(pieces())}, {J().get('done')}/{J().get('total')}")
        if os.environ.get("UI_CLOSE") == "1":                                 # the user closes the window: that takes a moment, and nothing is lost
            done, t = J().get("done"), time.perf_counter()
            a.shutdown()
            print(f"CLOSED after {time.perf_counter() - t:.1f} s at picture {done}", flush=True)
            (Path(sys.argv[3]) / "closed_at.txt").write_text(str(done))
            os._exit(0)
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(os.getpid())], creationflags=0x08000000)
        time.sleep(5)
    before = {p: p.stat().st_mtime_ns for p in pieces()}
    yield 2.0
    ui.shot(f"{lang}_after_restart")
    k.record("start", "the project is still in the list", len(v("projects")) == 1, [(p["name"], p.get("status_text")) for p in v("projects")])
    k.record("start", "the finished pieces are still there", len(before) >= 1, len(before))
    if not J().get("active"):
        a.openProject(v("projects")[0]["id"])
        yield 1.0
        a.goStep(3)
        yield 0.8
        ui.shot(f"{lang}_after_restart_step3")
        yield from k.press("step3_full", "choose the whole video", None)
        yield from k.press("step3_start", "continue", lambda: J().get("active"), 20)
    else:
        k.record("start", "the work continues by itself", True)
    closed = Path(sys.argv[3]) / "closed_at.txt"
    if closed.exists():
        yield from k.until(lambda: J().get("done"), 60)
        k.record("job", "goes on at the picture where the window was closed", J().get("done", 0) >= int(closed.read_text()), f"closed at {closed.read_text()}, goes on at {J().get('done')}")
    yield from k.until(lambda: not J().get("active") and not v("queue"), 500)
    a.openProject(v("projects")[0]["id"])
    k.record("job", "whole video finished", P().get("full_alpha"), P().get("qc"))
    k.record("job", "finished pieces were used again, not calculated twice", all(p.exists() and p.stat().st_mtime_ns == t for p, t in before.items()), f"{len(before)} pieces")
    bad = sum(not r["ok"] for r in k.rows)
    print(f"RESULT {k.part}: {len(k.rows) - bad} passed, {bad} failed", flush=True)
