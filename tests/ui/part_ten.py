"""Ten projects in one queue, without internet: every one is processed, in the order of the list, and one is saved in the end.
UI_TEN: a folder with ten short films. PYTHONPATH must begin with tests/ui/offline and PRINTIVO_OFFLINE_LOG must name a new file."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kit import Kit                                                          # noqa: E402
from PySide6.QtCore import QUrl                                              # noqa: E402

LIMIT = 1200
FILMS = sorted(Path(os.environ["UI_TEN"]).glob("*.mp4"))
LOG = Path(os.environ["PRINTIVO_OFFLINE_LOG"])


def steps(ui):
    lang = os.environ.get("UI_LANG", "fa")
    k = Kit(ui, Path(sys.argv[3]), "ten_" + lang)
    v, press, a = k.v, k.press, ui.app
    P, J, Q = lambda: v("project"), lambda: v("job"), lambda: v("queue")
    state = lambda: {p["id"]: p["status"] for p in v("projects")}
    a.setLanguage(lang)
    a.setSetting("processing_height", 360)
    ids, order = [], []
    a.jobChanged.connect(lambda: J().get("active") and J()["project_id"] not in order and order.append(J()["project_id"]))
    k.record("queue", "ten films are there", len(FILMS) == 10, len(FILMS))
    for n, film in enumerate(FILMS, 1):
        a.importVideo(QUrl.fromLocalFile(str(film)).toString())
        yield from k.until(lambda: P().get("id") and P()["id"] not in ids, 60)
        ids.append(P()["id"])
        a.selectBackground(v("backgrounds")[n % 3]["id"])
        a.goStep(3)
        yield 0.5
        yield from press("step3_full", "choose the whole video", None)
        yield from press("step3_start", f"project {n} runs or waits", lambda: J().get("project_id") == ids[-1] or any(j["project_id"] == ids[-1] for j in Q()) or state().get(ids[-1]) == "processed", 15)
    ui.shot(f"{lang}_queue_ten")
    ok = yield from k.until(lambda: not Q() and not J().get("active"), 1000)
    k.record("queue", "the queue became empty by itself", ok, f"{len(Q())} left")
    k.record("queue", "all ten projects are processed", list(state().values()).count("processed") == 10, state())
    k.record("queue", "in the order in which they were started", order == ids, f"{len(order)} jobs")
    a.go("projects")
    yield 1.0
    ui.shot(f"{lang}_projects_ten")
    a.openProject(ids[-1])
    a.goStep(5)
    yield 1.0
    yield from press("export_start", "save the last one", lambda: J().get("active") or v("exportsList"), 20)
    ok = yield from k.until(lambda: not J().get("active") and v("exportsList"), 300)
    e = (v("exportsList") or [{}])[0]
    k.record("export_start", "saved and checked", ok and e.get("verified"), [c["name"] for c in e.get("checks", []) if not c["ok"]])
    lines = LOG.read_text("utf-8").splitlines()
    k.record("internet", "the window and the workers ran without internet", len([x for x in lines if "started without" in x]) >= 12, len(lines))
    k.record("internet", "nobody asked for the internet", all("started without" in x for x in lines), [x for x in lines if "started without" not in x][:3])
