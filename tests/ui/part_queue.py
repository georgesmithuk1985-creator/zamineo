"""Several projects at the same time: a queue whose order can be changed, the state of every project on its card, a running job in
both languages, and a top bar that stays inside a small window. UI_FILMS: a folder with five short clips and one that was filmed upright."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kit import Kit                                                          # noqa: E402
from PySide6.QtCore import QPointF, QUrl                                     # noqa: E402

FILMS = sorted(Path(os.environ["UI_FILMS"]).glob("clip *.mp4"))[:5]
TURNED = Path(os.environ["UI_FILMS"]) / "turned.mp4"


def steps(ui):
    lang = os.environ.get("UI_LANG", "fa")
    k = Kit(ui, Path(sys.argv[3]), "queue_" + lang)
    v, press, a = k.v, k.press, ui.app
    P, J, Q = lambda: v("project"), lambda: v("job"), lambda: v("queue")
    a.setLanguage(lang)
    a.setSetting("processing_height", 360)
    ids, order, known = [], [], []
    a.jobChanged.connect(lambda: J().get("active") and J()["project_id"] not in order and order.append(J()["project_id"]))

    def add(film):
        a.importVideo(QUrl.fromLocalFile(str(film)).toString())
        yield from k.until(lambda: P().get("id") and P()["id"] not in known and P().get("thumb"), 60)
        ids.append(P()["id"])
        known.append(ids[-1])
        a.selectBackground(v("backgrounds")[len(ids) % 3]["id"])
        a.goStep(3)
        yield 0.6

    # --- the picture of a film that was filmed upright ---
    a.importVideo(QUrl.fromLocalFile(str(TURNED)).toString())
    yield from k.until(lambda: P().get("id") and P().get("thumb"), 60)
    known.append(P()["id"])
    for step, name in ((1, "video"), (3, "processing")):
        if step == 3:
            a.selectBackground(v("backgrounds")[0]["id"])
        a.goStep(step)
        yield 1.5
        pic = ui.find(name="player_picture")
        k.record("player", f"upright film is not stretched, step {step}", pic is not None and abs(pic.width() / pic.height() - 720 / 1280) < 0.01, f"{pic.width():.0f}x{pic.height():.0f}" if pic else "no picture")
        ui.shot(f"{lang}_turned_{name}")

    # --- a short film is its own preview ---
    yield from add(FILMS[0])
    a.goStep(1)
    yield 0.8
    sound = next((i for i in ui.items() if i.objectName() == "sound_note"), None)
    k.record("sound_note", "no remark about sound for a film without sound", not P()["info"].get("audio") and (sound is None or not sound.property("text")), P()["info"].get("summary"))
    a.goStep(3)
    yield 0.6
    text = ui.find(name="step3_preview").property("text")
    k.record("step3_preview", "the preview is not longer than the film", "2" in text or "۲" in text, text)
    yield from press("step3_full", "choose the whole video", None)
    yield from press("step3_start", "start the first project", lambda: J().get("active"), 20)
    for n, film in enumerate(FILMS[1:], 2):
        yield from add(film)
        if n == 2:
            k.record("step3_start", "another project's job does not cover this project", ui.find(name="step3_start") is not None and ui.find(name="job_cancel") is None)
        yield from press("step3_full", "choose the whole video", None)
        yield from press("step3_start", f"put project {n} into the queue", lambda: any(j["project_id"] == ids[-1] for j in Q()), 10)
        if n == 2:
            yield 0.4
            why = ui.find(name="step3_start").property("blockedReason")
            k.record("step3_start", "the same job cannot be queued twice", bool(why), why)
            ui.shot(f"{lang}_queue_two")
    ui.shot(f"{lang}_queue_five")
    k.record("queue", "five projects run or wait", len(Q()) >= 4 and len({j["project_id"] for j in Q()}) == len(Q()), [j["project_name"] for j in Q()])
    yield from press("job_pill_pause", "pause the running job from the top bar", lambda: J().get("paused"), 60)      # so that the list stands still
    last, at = Q()[-1]["id"], len(Q()) - 1
    yield from press(f"step3_queue_up_{at}", "do the last one earlier", lambda: Q()[at - 1]["id"] == last)
    yield from press(f"step3_queue_down_{at - 1}", "and later again", lambda: Q()[-1]["id"] == last)
    yield from press(f"step3_queue_up_{at}", "and earlier for good", lambda: Q()[at - 1]["id"] == last)
    ui.shot(f"{lang}_queue_order")
    wanted = [j["project_id"] for j in Q()]

    # --- project cards tell what happens ---
    a.go("projects")
    yield 0.8
    cards = {p["id"]: ui.find(name=f"project_{i}_state") for i, p in enumerate(v("projects"))}
    plain = {p["id"]: p["status_text"] for p in v("projects")}
    read = lambda: {i: c.property("text") for i, c in cards.items() if c}
    shown, run = read(), J().get("project_id")
    k.record("project card", "a paused project says so", J().get("paused") and run in shown and len(shown[run]) > len(v("job")["title"]) + 6, shown.get(run))
    halted = shown.get(run)
    yield from press("job_pill_pause", "go on", lambda: not J().get("paused"), 20)
    yield from k.until(lambda: read().get(run) != halted, 20)
    shown = read()
    k.record("project card", "running project shows its percent", run in shown and shown[run] != halted and any(c in shown[run] for c in "%٪"), shown.get(run))
    k.record("project card", "waiting projects say so", all(shown[i] != plain[i] for i in wanted if i in shown and i != run), shown)
    ui.shot(f"{lang}_cards")

    # --- other programs use the processor: the window says why it is slow ---
    from printivo_studio.ui import controller as module
    real, module.cpu_of_others = module.cpu_of_others, lambda: 70
    a.openProject(J().get("project_id"))
    a.goStep(3)
    a._measure_later()
    crowded = lambda: next((i.property("text") for i in ui.items() if i.objectName() == "job_crowded"), "")
    ok = yield from k.until(lambda: "70" in crowded() or "۷۰" in crowded(), 20)
    k.record("job_crowded", "says that other programs use much of the processor", ok, crowded())
    ui.shot(f"{lang}_crowded")
    module.cpu_of_others = real

    # --- the running job changes its language with the window ---
    other = "en" if lang == "fa" else "fa"
    before = J().get("title"), J().get("stage_text")
    a.setLanguage(other)
    yield 0.4
    now = J().get("title"), J().get("stage_text")
    k.record("language", "the running job changes its language at once", J().get("active") and all(x != y for x, y in zip(before, now)), f"{before} -> {now}")
    a.setLanguage(lang)
    yield 0.4

    # --- small window, long name, running job: nothing is cut off ---
    a.openProject(wanted[-1])
    a.renameProject(wanted[-1], "A very long project name that somebody typed for a video about 3D printing")
    size = ui.window.width(), ui.window.height()
    for w, h in ((1182, 931), (1100, 720)):
        ui.window.setWidth(w)
        ui.window.setHeight(h)
        for page in ("processing", "projects"):
            a.go(page)
            yield 0.9
            bar = []
            for name in ("project_close", "job_pill", "system_chip", "look_open", "mode", "language"):
                i = ui.find(name=name)
                if i is not None:
                    x = i.mapToScene(QPointF(0, 0)).x()
                    bar.append((round(x), round(x + i.width()), name))
            bar.sort()
            inside = bool(bar) and bar[0][0] >= 0 and bar[-1][1] <= ui.window.width() and all(p[1] <= n[0] + 1 for p, n in zip(bar, bar[1:]))
            k.record("top bar", f"everything is inside a window of {w}x{h}, page {page}", inside and any(n == "job_pill" for *_, n in bar), bar)
            ui.shot(f"{lang}_bar_{w}_{page}")
    ui.window.setWidth(size[0])
    ui.window.setHeight(size[1])

    # --- save a finished project while others are still worked on ---
    ok = yield from k.until(lambda: next(p for p in v("projects") if p["id"] == ids[0])["status"] == "processed", 200)
    k.record("job", "the first project is finished while others wait", ok and len(Q()) > 0, len(Q()))
    a.openProject(ids[0])
    a.goStep(5)
    yield 1.2
    ok = yield from k.until(lambda: str(P().get("poster", "")).endswith(".jpg"), 20)                                  # made in the background
    k.record("export", "the page shows the finished picture, not the camera picture", ok, P().get("poster"))
    ui.shot(f"{lang}_save_before")
    yield from press("export_resolution_1080", "save in 1080p", None) if ui.find(name="export_resolution_1080") is not None else iter(())
    yield from press("export_start", "put the saving into the queue", lambda: any(j["kind"] == "export" for j in Q()), 10)
    yield from k.until(lambda: not J().get("active") and not Q(), 500)
    k.record("queue", "all projects are finished", all(p["status"] in ("processed", "exported") for p in v("projects") if p["id"] in ids), [p["status_text"] for p in v("projects")])
    k.record("queue", "they were done in the chosen order", [i for i in order if i in wanted] == wanted, [ids.index(i) + 1 for i in order if i in ids])
    k.record("export", "the file was saved", any(e["exists"] and e["project_id"] == ids[0] for e in v("exportsList")), [e["file_name"] for e in v("exportsList")])

    # --- after a change the saved file is marked as older ---
    a.openProject(ids[0])
    a.goStep(5)
    yield 0.8
    note = lambda: next((i for i in ui.items() if i.objectName() == "export_outdated"), None)
    k.record("export", "a fresh file has no warning", note() is None or not note().property("text"))
    ui.shot(f"{lang}_save_after")
    a.selectBackground(v("backgrounds")[2]["id"])                              # the first project was made with number 1
    a.goStep(5)
    yield 2.5
    k.record("export", "after a new studio the file is marked as older", note() is not None and bool(note().property("text")), note() and note().property("text"))
    ui.shot(f"{lang}_save_outdated")
    yield from press("export_open", "play the older file all the same", lambda: ui.opened and ui.opened[-1].endswith(".mp4"))
    bad = sum(not r["ok"] for r in k.rows)
    print(f"RESULT {k.part}: {len(k.rows) - bad} passed, {bad} failed", flush=True)
