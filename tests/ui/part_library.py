"""Studio library: import, categories, favourites, card menu, editor. No video is processed."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest                                            # noqa: E402
from kit import Kit                                                          # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PICTURE = str(ROOT / "assets" / "backgrounds" / "sample_dark_lamp.jpg")


def steps(ui):
    k = Kit(ui, Path(sys.argv[3]), "library_" + os.environ.get("UI_LANG", "fa"))
    v, press, a = k.v, k.press, ui.app
    lang = os.environ.get("UI_LANG", "fa")
    other = "en" if lang == "fa" else "fa"
    a.setLanguage(lang)
    a.go("home")
    yield 0.8
    # --- library ---
    a.go("library")
    yield 0.6
    k.record("library", "five categories are there", len(v("categories")) >= 5, [c["name"] for c in v("categories")])
    k.record("library", "free samples are there", len(v("backgrounds")) >= 4, [b["name"] for b in v("backgrounds")])
    n = len(v("backgrounds"))
    before = {b["id"] for b in v("backgrounds")}
    yield from press("library_import", "open the picture dialog", lambda: ui.picker(v("S")["import_studios"]) is not None)
    d = ui.picker(v("S")["import_studios"])
    if d:
        ui.pick(d, PICTURE)
        ok = yield from k.until(lambda: len(v("backgrounds")) == n + 1, 15)
        k.record("library_import", "add a picture", ok, len(v("backgrounds")))
    yield from press("library_all", "show all", None)
    for i in range(len(v("categories"))):
        yield from press(f"library_category_{i}", "filter by category", None, detail=lambda: len([1 for x in ui.items() if x.objectName().startswith("studio_") and x.objectName()[7:].isdigit()]))
    yield from press("library_all", "show all again", lambda: ui.find(name="studio_0") is not None)
    first = v("backgrounds")[0]
    fav = lambda: next(b for b in v("backgrounds") if b["id"] == shown())["favorite"]
    order = [b["id"] for b in v("backgrounds")]
    shown = lambda: order[0]
    ui.app.go("library")
    yield 0.3
    card = ui.find(name="studio_0")
    if card is not None:                                                      # the star and the menu show up under the mouse
        QTest.mouseMove(ui.window, ui.centre(card))
        yield 0.4
    count = lambda: sum(b["favorite"] for b in v("backgrounds"))
    c0 = count()
    yield from press("studio_0_favourite", "favourite on", lambda: count() == c0 + 1)
    yield from press("library_favourites", "only favourites", lambda: ui.find(name="studio_0") is not None and ui.find(name="studio_1") is None)
    ui.shot(f"{lang}_favourites")
    yield from press("library_all", "all", lambda: ui.find(name="studio_1") is not None)
    yield from press("studio_0_favourite", "favourite off", lambda: count() == c0)
    # card menu
    for item, title in (("rename", "rename"), ("adjust", "editor"), ("favourite", "favourite"), ("remove", "remove")):
        if item != "remove":
            QTest.mouseMove(ui.window, ui.centre(ui.find(name="studio_0")))
            yield 0.3
            yield from press("studio_0_more", "open the card menu", lambda: ui.find(name="studio_menu_" + item) is not None)
        if item == "rename":
            yield from press("studio_menu_rename", "ask for the name", lambda: ui.find(name="ask_field") is not None)
            yield from press("ask_no", "cancel", lambda: ui.find(name="ask_field") is None)
            QTest.mouseMove(ui.window, ui.centre(ui.find(name="studio_0")))
            yield 0.3
            yield from press("studio_0_more", "open the card menu", lambda: ui.find(name="studio_menu_rename") is not None)
            yield from press("studio_menu_rename", "ask for the name", lambda: ui.find(name="ask_field") is not None)
            yield from k.type("ask_field", "Test studio")
            yield from press("ask_yes", "new name", lambda: any(b["name"] == "Test studio" for b in v("backgrounds")))
        elif item == "adjust":
            yield from press("studio_menu_adjust", "open the editor", lambda: ui.find(name="editor_picture") is not None)
            yield 0.6
            read = lambda: tuple(round(next(b for b in v("backgrounds") if b["name"] == "Test studio").get(x, 0), 3) for x in ("scale", "x", "y", "blur"))
            for key, to in (("scale", 0.5), ("x", 0.8), ("y", 0.25), ("blur", 0.4)):
                yield from k.slide("editor_" + key, read, to)
            yield 0.8
            ui.shot(f"{lang}_editor")
            yield from press("editor_favourite", "favourite", lambda: count() == c0 + 1)
            yield from press("editor_reset", "reset the picture", lambda: read() == (1.0, 0.0, 0.0, 0.0), detail=read)
            combo = ui.find(name="editor_category")
            yield from press("editor_category", "open the category list", lambda: ui.find(name="editor_category_" + str(v("categories")[1]["id"])) is not None)
            target = str(v("categories")[1]["id"])
            yield from press("editor_category_" + target, "move to another category", lambda: str(next(b for b in v("backgrounds") if b["name"] == "Test studio")["category"]) == target)
            yield from press("dialog_close", "close the editor", lambda: ui.find(name="editor_picture") is None)
        elif item == "favourite":
            now = count()
            yield from press("studio_menu_favourite", "favourite in the menu", lambda: count() != now)
        else:
            n = len(v("backgrounds"))
            mine = next(i for i, b in enumerate(order) if b not in before)     # the picture that was added above
            for target, name in ((0, "a sample of the program stays"), (mine, "own picture is removed")):
                QTest.mouseMove(ui.window, ui.centre(ui.find(name=f"studio_{target}")))
                yield 0.3
                yield from press(f"studio_{target}_more", "open the card menu", lambda: ui.find(name="studio_menu_remove") is not None)
                if target == 0:                                             # samples of the program cannot be removed
                    entry = ui.find(name="studio_menu_remove")
                    why = entry.property("blockedReason") if entry else ""
                    k.record("studio_menu_remove", name + " and the menu says why", bool(why), why)
                    ui.key(Qt.Key.Key_Escape)
                    yield from k.until(lambda: ui.find(name="studio_menu_remove") is None, 3)
                    continue
                yield from press("studio_menu_remove", "ask before removing", lambda: ui.find(name="confirm_yes") is not None)
                yield from press("confirm_no", "keep", lambda: ui.find(name="confirm_yes") is None and len(v("backgrounds")) == n)
                QTest.mouseMove(ui.window, ui.centre(ui.find(name=f"studio_{target}")))
                yield 0.3
                yield from press(f"studio_{target}_more", "open the card menu", lambda: ui.find(name="studio_menu_remove") is not None)
                yield from press("studio_menu_remove", "ask before removing", lambda: ui.find(name="confirm_yes") is not None)
                yield from press("confirm_yes", name, lambda: len(v("backgrounds")) == n - 1)
                yield 0.6
    k.record("library", "the picture file itself was not deleted", Path(PICTURE).exists())
    yield from press("library_new_category", "ask for a name", lambda: ui.find(name="ask_field") is not None)
    yield from k.type("ask_field", "My category")
    yield from press("ask_yes", "new category", lambda: any(c["name"] == "My category" for c in v("categories")))
    ui.shot(f"{lang}_library")
    # without a key the picture generator must explain what is missing
    ai = ui.find(name="library_ai")
    k.record("library_ai", "blocked with a reason while there is no key", ai is not None and bool(ai.property("blockedReason")), ai.property("blockedReason") if ai else "")
    bad = sum(not r["ok"] for r in k.rows)
    print(f"RESULT {k.part}: {len(k.rows) - bad} passed, {bad} failed", flush=True)
