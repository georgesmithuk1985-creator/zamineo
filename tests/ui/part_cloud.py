"""Online services without paying: price dialog, both approvals, spending limit, key storage. The "own server" runs on
this computer (UI_SERVER, UI_TOKEN), so one complete job is sent, processed and fetched for real, at no cost."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from kit import Kit                                                          # noqa: E402

SRC, SERVER, TOKEN = os.environ["UI_VIDEO"], os.environ["UI_SERVER"], os.environ["UI_TOKEN"]


def steps(ui):
    lang = os.environ.get("UI_LANG", "fa")
    k = Kit(ui, Path(sys.argv[3]), "cloud_" + lang)
    v, press, a = k.v, k.press, ui.app
    P, J, Q = lambda: v("project"), lambda: v("job"), lambda: v("cloudQuote")
    prov = lambda key: next(p for p in v("providers") if p["key"] == key)
    a.setLanguage(lang)
    a.setProMode(True)
    a.go("settings")
    yield 0.8
    yield from press("settings_cloud", "section", None)
    yield 0.4
    ui.shot(f"{lang}_cloud")
    keys = [p["key"] for p in v("providers")]
    k.record("providers", "services in the list", len(keys) >= 3, keys)
    # --- a wrong key: stored safely, refused by the real service, removable ---
    fal = next(x for x in keys if "fal" in x)
    yield from press("provider_" + fal, "open the service", lambda: ui.find(name="provider_key") is not None)
    yield 0.4
    n = len(ui.opened)
    yield from press("provider_website", "open the web page", lambda: len(ui.opened) > n, detail=lambda: ui.opened[-1])
    yield from k.type("provider_key", "not-a-real-key:0000")
    yield from press("provider_key_show", "show the typed key", None)
    yield from press("provider_key_save", "store the key", lambda: prov(fal)["has_key"], detail=lambda: prov(fal).get("masked"))
    yield 0.4
    ui.shot(f"{lang}_cloud_key")
    n = len(ui.toasts)
    yield from press("provider_test", "a wrong key is refused by the real service", lambda: len(ui.toasts) > n and ui.toasts[-1][0] == "error", 40)
    yield from press("provider_key_remove", "ask before removing", lambda: ui.find(name="confirm_yes") is not None)
    yield from press("confirm_yes", "remove the key", lambda: not prov(fal)["has_key"])
    yield 0.4
    yield from press("provider_" + fal, "close the service", lambda: ui.find(name="provider_key") is None)
    # --- own server ---
    own = "own_server"
    yield from press("provider_" + own, "open the service", lambda: ui.find(name="provider_url") is not None)
    yield 0.4
    yield from k.type("provider_url", SERVER)
    yield from press("provider_url_save", "store the address", lambda: prov(own).get("url") == SERVER, detail=lambda: prov(own).get("url"))
    yield from k.type("provider_key", TOKEN)
    yield from press("provider_key_save", "store the token", lambda: prov(own)["has_key"])
    n = len(ui.toasts)
    yield from press("provider_test", "connection works", lambda: len(ui.toasts) > n and ui.toasts[-1][0] == "success", 40)
    n = len(ui.opened)
    yield from press("help_api", "open the key guide", lambda: len(ui.opened) > n, detail=lambda: ui.opened[-1:])
    # --- a job on the server ---
    a.importVideo("file:///" + SRC)
    yield from k.until(lambda: P().get("id"), 30)
    a.setProcessingHeight(720)
    a.setSetting("preview_seconds", 3)
    a.selectBackground(v("backgrounds")[0]["id"])
    a.setEngine(own)
    k.record("engine_own_server", "service can be chosen", P()["engine"] == own)
    # the price button in the professional settings
    a.goStep(4)
    yield 1.0
    tabs = [x.objectName() for x in ui.items() if x.objectName().startswith("panel_")]
    if tabs:
        ui.click(name=tabs[-1])                                                # the settings tab of the side panel
        yield 0.8
    if ui.find(name="engine_price") is None and ui.find(name="group_engine") is not None:
        yield from press("group_engine", "open the engine group", None)
        yield 0.8
    if ui.find(name="engine_price") is not None:
        yield from press("engine_price", "ask for the price", lambda: Q().get("token"), 40, detail=lambda: Q().get("estimate_text"))
        yield 0.6
        yield from press("cloud_no", "refuse", lambda: not Q().get("token"))
        yield 0.5
    else:
        k.record("engine_price", "ask for the price", False, "button not on the screen")
    a.goStep(3)
    yield 0.8
    tabs = [x.objectName() for x in ui.items() if x.objectName().startswith("panel_")]
    if tabs:
        ui.click(name=tabs[0])                                                 # back from the settings to the processing tab
        yield 0.6
    yield from press("step3_start", "asks before anything is sent", lambda: Q().get("token"), 40, detail=lambda: {x: Q().get(x) for x in ("provider", "estimate_text")})
    yield 0.8
    ui.shot(f"{lang}_cloud_question")
    yes = ui.find(name="cloud_yes")
    k.record("cloud_yes", "locked until both boxes are ticked", yes is not None and bool(yes.property("blockedReason")), yes.property("blockedReason") if yes else "")
    yield from press("cloud_no", "refuse", lambda: not Q().get("token"))
    k.record("cloud_no", "nothing was started", not J().get("active"))
    yield 0.6
    yield from press("step3_start", "ask again", lambda: Q().get("token"), 40)
    yield 0.6
    yield from press("cloud_yes_upload", "agree to sending", None)
    yes = ui.find(name="cloud_yes")
    k.record("cloud_yes", "one box is not enough", bool(yes.property("blockedReason")))
    yield from press("cloud_yes_cost", "agree to the cost", lambda: not ui.find(name="cloud_yes").property("blockedReason"))
    yield from press("cloud_yes", "send and start", lambda: J().get("active"), 20)
    yield 1.5
    ui.shot(f"{lang}_cloud_job")
    ok = yield from k.until(lambda: P().get("pack_url") and not J().get("active") and not v("queue"), 500)
    k.record("own_server", "matte came back and the preview is ready", ok, P().get("qc"))
    a.goStep(4)
    yield 2.0
    ui.shot(f"{lang}_cloud_result")
    bad = sum(not r["ok"] for r in k.rows)
    print(f"RESULT {k.part}: {len(k.rows) - bad} passed, {bad} failed", flush=True)
