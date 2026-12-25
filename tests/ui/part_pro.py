"""Professional mode: every slider, reset, engine, quality, processing size, live view after each change."""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kit import Kit                                                          # noqa: E402

SRC = os.environ["UI_VIDEO"]
GROUPS = dict(edge=("edge_shift", "edge_soft", "hair_detail"), stable=("temporal",),
              studio=("bg_scale", "bg_x", "bg_y", "bg_persp_x", "bg_persp_y", "bg_blur"), person=("fg_scale", "fg_x", "fg_y"),
              light=("color_match", "relight", "exposure", "temperature", "light_wrap"), shadow=("shadow",))


def steps(ui):
    lang = os.environ.get("UI_LANG", "fa")
    k = Kit(ui, Path(sys.argv[3]), "pro_" + lang)
    v, press, a = k.v, k.press, ui.app
    P, J = lambda: v("project"), lambda: v("job")
    look = lambda key: round(P()["look"].get(key, 0), 3)
    a.setLanguage(lang)
    a.setSetting("preview_seconds", 1)
    a.setProMode(True)
    a.importVideo("file:///" + SRC)
    yield from k.until(lambda: P().get("id"), 30)
    a.setProcessingHeight(720)
    a.selectBackground(v("backgrounds")[0]["id"])
    a.goStep(2)
    yield from k.until(lambda: v("stillUrl"), 60)
    a.goStep(4)
    yield 1.0
    panel = [x.objectName() for x in ui.items() if x.objectName().startswith("panel_")]
    k.record("panel", "adjustment panel is there", bool(panel), panel)
    if panel:
        yield from press(panel[-1], "open the adjustments", lambda: ui.find(name="look_reset_all") is not None)
    ui.shot(f"{lang}_pro")
    scroll = lambda name: _reveal(ui, name)
    # --- engine group ---
    if ui.find(name="quality") is None:
        yield from press("group_engine", "open the group", lambda: ui.find(name="quality") is not None)
    yield 0.4
    k.record("engine", "engines in the list", len(v("engines")) >= 3, [(e["key"], e["available"]) for e in v("engines")])
    for e in v("engines"):
        if e["available"] and e["where"] != "cloud":
            scroll("engine_" + e["key"])
            yield 0.3
            yield from press("engine_" + e["key"], "choose the engine", lambda: P()["engine"] == e["key"], detail=lambda: P()["engine"])
        elif not e["available"]:
            k.record("engine_" + e["key"], "says why it cannot be used", bool(e["reason"]), e["reason"])
    a.setEngine("rvm_resnet50")
    for q in v("qualityPresets"):
        old = P()["processing_height"]
        scroll("quality")
        yield 0.2
        yield from press("quality_" + q["key"], "quality level", None, detail=lambda: P()["processing_height"])
    scroll("group_engine")
    yield 0.6
    yield from press("group_engine", "close the group", lambda: ui.find(name="quality") is None)
    a.setProcessingHeight(720)
    # --- sliders ---
    for group, keys in GROUPS.items():
        scroll("group_" + group)
        yield 0.3
        if ui.find(name="look_" + keys[0]) is None:
            yield from press("group_" + group, "open the group", lambda: ui.find(name="look_" + keys[0]) is not None)
        yield 0.4
        for key in keys:
            scroll("look_" + key)
            yield 0.25
            old_still = v("stillUrl")
            yield from k.slide("look_" + key, lambda: look(key), 0.7)
            shown = yield from k.until(lambda: v("stillUrl") != old_still, 25)
            k.record("look_" + key, "live picture follows", shown)
            if key in ("bg_persp_x", "relight", "shadow", "fg_scale", "edge_shift"):
                yield 0.3
                ui.shot(f"{lang}_look_{key}")
            yield from press("look_" + key + "_reset", "back to normal", lambda: ui.find(name="look_" + key + "_reset") is None, detail=lambda: look(key))
        if group == "light":
            a.setLook("relight", 0.6)
            yield 0.5
            scroll("look_relight_angle")
            yield 0.3
            yield from k.slide("look_relight_angle", lambda: look("relight_angle") if "relight_angle" in P()["look"] else a.light_angle, 0.9, action="turn the light")
        scroll("group_" + group)
        yield 0.5
        yield from press("group_" + group, "close the group", lambda: ui.find(name="look_" + keys[0]) is None)
    a.setLook("exposure", 0.4)
    yield 0.6
    yield from press("look_reset_all", "everything back to normal", lambda: look("exposure") == 0 and look("relight") == 0)
    # --- processing size ---
    scroll("group_height")
    yield 0.3
    yield from press("group_height", "open the group", lambda: ui.find(name="height") is not None)
    yield 0.4
    for h in (1080, 2160, 720):
        scroll(f"height_{h}")
        yield 0.2
        yield from press(f"height_{h}", "processing size", lambda: P()["processing_height"] == h)
    # --- preview, then refresh after a change ---
    a.startPreview(0)
    yield from k.job(240)
    k.record("startPreview", "preview is ready", bool(P().get("pack_url")), P().get("qc"))
    a.goStep(4)
    a.setLook("exposure", 0.3)
    ok = yield from k.until(lambda: P().get("pack_stale"), 5)
    k.record("look", "a changed look marks the preview as old", ok)
    yield 0.6
    old = P().get("pack_url")
    yield from press("look_refresh", "refresh the preview", lambda: J().get("active"), 15)
    yield from k.job(200)
    k.record("look_refresh", "new preview", P().get("pack_url") != old and not P().get("pack_stale"))
    bad = sum(not r["ok"] for r in k.rows)
    print(f"RESULT {k.part}: {len(k.rows) - bad} passed, {bad} failed", flush=True)


def _reveal(ui, name):
    """Scroll the panel until the control is inside the visible part."""
    from PySide6.QtCore import QPointF
    item = ui.find(name=name)
    if item is None:
        return
    p = item.parentItem()
    while p is not None and p.property("contentY") is None:
        p = p.parentItem()
    if p is None:
        return
    y = item.mapToItem(p, QPointF(0, 0)).y()
    if y < 0 or y + item.height() > p.height() - 10:
        top = p.property("contentY") + y - 60
        p.setProperty("contentY", max(0.0, min(top, max(0.0, p.property("contentHeight") - p.height()))))
