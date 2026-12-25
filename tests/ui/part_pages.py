"""Menu, top bar and settings. No video is processed."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kit import Kit                                                          # noqa: E402
from printivo_studio.ui import controller as program                         # noqa: E402
from printivo_studio.ui.maker import LINKS, MAKER                            # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PICTURE = str(ROOT / "assets" / "backgrounds" / "sample_dark_lamp.jpg")


def steps(ui):
    k = Kit(ui, Path(sys.argv[3]), "pages_" + os.environ.get("UI_LANG", "fa"))
    v, press, a = k.v, k.press, ui.app
    lang = os.environ.get("UI_LANG", "fa")
    other = "en" if lang == "fa" else "fa"
    a.setLanguage(lang)
    a.go("home")
    yield 0.8
    # --- menu ---
    for page in ("projects", "library", "processing", "exports", "settings", "home"):
        yield from press("nav_" + page, "open page", lambda: v("page") == page)
        yield 0.35
        ui.shot(f"{lang}_{page}_empty")
    yield from press("system_chip", "open device details", lambda: v("page") == "settings")
    a.go("home")
    yield 0.5
    # --- language and mode ---
    yield from press("language_" + other, "switch language", lambda: v("language") == other and v("rtl") == (other == "fa"))
    yield 0.4
    yield from press("language_" + lang, "switch back", lambda: v("language") == lang)
    a.go("exports")
    yield 0.5
    yield from press("mode_true", "professional mode", lambda: v("proMode") is True)
    yield from press("mode_false", "simple mode", lambda: v("proMode") is False)
    # --- the program and its maker: nothing is really opened, and the clipboard of the person is left alone ---
    copied = []
    program.copy_text = copied.append
    yield from press("nav_about", "the logo opens the page of the maker", lambda: v("page") == "about")
    yield 0.4
    texts = [t.strip("\u200e\u200f\u202a\u202c") for t in ui.texts()]      # an address carries marks that keep it left to right
    for word in ("George Smith", v("S")["about_maker"], *(MAKER[x] for x in ("email", "youtube", "instagram"))):
        k.record("nav_about", f"the page shows: {word}", word in texts)
    ui.shot(f"{lang}_about")
    for kind, url in LINKS.items():
        n = len(ui.opened)
        yield from press("about_" + kind, "open " + url, lambda: len(ui.opened) == n + 1 and ui.opened[-1] == url, detail=lambda: ui.opened[-1:])
        want = MAKER["email"] if kind == "email" else url
        yield from press(f"about_{kind}_copy", "copy the address", lambda: copied[-1:] == [want], detail=lambda: copied[-1:])
    # --- themes ---
    yield from press("look_open", "open the themes", lambda: v("page") == "settings" and ui.find(name="theme_zamineo") is not None)
    colours = {}
    for name in (*program.THEMES[1:], program.THEMES[0]):
        yield from press("theme_" + name, "choose this theme", lambda: v("settings")["theme"] == name)
        yield 0.35
        picture = ui.window.grabWindow()
        colours[name] = (picture.pixelColor(picture.width() // 2, 4).name(), picture.pixelColor(6, picture.height() - 6).name())
        ui.shot(f"{lang}_theme_{name}")
    k.record("theme_zamineo", "every theme gives the window other colours", len(set(colours.values())) == len(program.THEMES), colours)
    yield from press("settings_look", "section", None)
    # --- home: file picker ---
    a.go("home")
    yield 0.6
    yield from press("home_import", "open the file dialog", lambda: ui.picker(v("S")["pick_video"]) is not None)
    d = ui.picker(v("S")["pick_video"])
    if d:
        d.setProperty("visible", False)
        yield 0.3
    # --- settings ---
    a.go("settings")
    yield 0.6
    yield from press("settings_general", "section", None)
    yield 0.3
    ui.shot(f"{lang}_settings_general")
    s = lambda key: v("settings")[key]
    yield from press("settings_folder_open", "open the project folder", lambda: any("explorer" in x or x.startswith("file:") for x in ui.opened), detail=lambda: ui.opened[-1:])
    yield from press("settings_folder_change", "open the folder dialog", lambda: ui.picker(v("S")["data_folder"]) is not None)
    d = ui.picker(v("S")["data_folder"])
    if d:
        d.setProperty("visible", False)
        yield 0.3
    for name, key in (("settings_low_priority", "low_priority"), ("settings_confirm_delete", "confirm_delete")):
        old = s(key)
        yield from press(name, "switch", lambda: s(key) != old, detail=lambda: f"{old} -> {s(key)}")
        yield from press(name, "switch back", lambda: s(key) == old)
    seconds = s("preview_seconds")
    for opt in ("5", "10", "15", "20", "30"):
        if ui.find(name="settings_preview_" + opt) is not None:
            yield from press("settings_preview_" + opt, "length of the short preview", lambda: s("preview_seconds") == int(opt))
    a.setSetting("preview_seconds", seconds)
    yield from press("settings_language_" + other, "language", lambda: v("language") == other)
    yield from press("settings_language_" + lang, "language back", lambda: v("language") == lang)
    yield from press("settings_mode_true", "professional mode", lambda: v("proMode") is True)
    yield from press("settings_mode_false", "simple mode", lambda: v("proMode") is False)
    yield from press("settings_processing", "section", None)
    yield 0.3
    ui.shot(f"{lang}_settings_processing")
    old = s("auto_qc")
    yield from press("settings_auto_qc", "switch", lambda: s("auto_qc") != old)
    yield from press("settings_auto_qc", "switch back", lambda: s("auto_qc") == old)
    for h in (720, 2160, 1080):
        yield from press(f"settings_height_{h}", "default processing size", lambda: s("processing_height") == h)
    yield from press("settings_engine", "open the engine list", lambda: any(x.objectName().startswith("settings_engine_") for x in ui.items()))
    names = [x.objectName() for x in ui.items() if x.objectName().startswith("settings_engine_")]
    if names:
        yield from press(names[-1], "default engine", lambda: "settings_engine_" + s("default_engine") == names[-1], detail=lambda: names)
        a.setSetting("default_engine", "rvm_resnet50")
    # --- budget ---
    yield from press("settings_budget", "section", None)
    yield 0.3
    yield from k.type("budget_limit", "12")
    yield from press("budget_save", "monthly limit", lambda: float(v("budget").get("limit", 0)) == 12, detail=lambda: v("budget").get("limit_text"))
    ui.shot(f"{lang}_settings_budget")
    a.setBudget(0)
    # --- about ---
    yield from press("settings_about", "section", None)
    yield 0.3
    ui.shot(f"{lang}_settings_about")
    yield from press("about_licences", "show the licences", lambda: ui.find(name="confirm_yes") is not None or ui.find(name="dialog_close") is not None)
    ui.shot(f"{lang}_licences")
    yield from press("confirm_yes", "close", lambda: ui.find(name="confirm_yes") is None)
    yield from press("about_open", "open the page of the maker", lambda: v("page") == "about")
    a.go("settings")
    yield 0.5
    yield from press("settings_about", "section", None)
    yield 0.3
    n = len(ui.opened)
    yield from press("about_diagnostics", "save the report", lambda: len(ui.opened) > n or any("zip" in t or "txt" in t for _, t in ui.toasts[-2:]), 15, detail=lambda: ui.opened[-1:])
    for name in ("help_manual", "help_trouble"):
        n = len(ui.opened)
        yield from press(name, "open the guide", lambda: len(ui.opened) > n and Path(ui.opened[-1].removeprefix("file:///")).exists(), detail=lambda: ui.opened[-1:])
    bad = sum(not r["ok"] for r in k.rows)
    print(f"RESULT {k.part}: {len(k.rows) - bad} passed, {bad} failed", flush=True)
