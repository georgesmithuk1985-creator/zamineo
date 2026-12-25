"""The real program from the first moment: start screen, then the window. Own empty library, about 12 seconds on the screen."""
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


def windows(pid):
    """{title: (width, height)} of the visible windows of this program."""
    user, found = ctypes.windll.user32, {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _):
        p = wintypes.DWORD()
        user.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and user.IsWindowVisible(h):
            title, r = ctypes.create_unicode_buffer(200), wintypes.RECT()
            user.GetWindowTextW(h, title, 200)
            user.GetWindowRect(h, ctypes.byref(r))
            found[h] = (title.value, r.right - r.left, r.bottom - r.top)
        return True
    user.EnumWindows(each, 0)
    return found


def until(condition, limit):
    end = time.time() + limit
    while time.time() < end:
        if (got := condition()):
            return got
        time.sleep(0.03)


def test_logo_first_then_the_program(tmp_path):
    env = {**os.environ, "PRINTIVO_HOME": str(tmp_path / "home"), "PYTHONPATH": str(ROOT / "src")}
    env.pop("QT_QPA_PLATFORM", None)                                                                  # another test file sets it to "no windows"
    p = subprocess.Popen([sys.executable, "-X", "utf8", "-m", "printivo_studio"], env=env, cwd=ROOT, stderr=subprocess.PIPE)
    try:
        import psutil
        family = lambda: [p.pid, *(c.pid for c in psutil.Process(p.pid).children(recursive=True))]      # python.exe of a venv starts the real one
        seen = lambda: {h: w for pid in family() for h, w in windows(pid).items()}
        begin = time.time()
        first = until(seen, 20)
        assert first and len(first) == 1, first
        splash = next(iter(first))
        shown = time.time()
        main = until(lambda: {h: w for h, w in seen().items() if h != splash}, 25)
        assert main, "the window of the program did not appear"
        stood = time.time() - shown
        assert next(iter(main.values()))[0].endswith("Zamineo") and next(iter(main.values()))[1] > 900, main
        assert until(lambda: splash not in seen(), 5), "the start screen stays"
        print(f"start screen after {shown - begin:.1f} s, on the screen for {stood:.1f} s")
        assert 2.4 < stood < 12                                                                       # long enough to read the names, never longer than the program needs
        again = subprocess.run([sys.executable, "-X", "utf8", "-m", "printivo_studio"], env=env, cwd=ROOT, timeout=20)
        assert again.returncode == 0 and len(seen()) == 1                                             # a second start opens no second program
        ctypes.windll.user32.PostMessageW(wintypes.HWND(next(iter(main))), 0x10, 0, 0)                # the X of the window
        assert p.wait(15) == 0
        log = next((tmp_path / "home").rglob("app*.log")).read_text("utf-8")
        assert "ERROR" not in log and "WARNING" not in log, log[-3000:]
    finally:
        import psutil
        if p.poll() is None:
            for c in psutil.Process(p.pid).children(recursive=True):
                c.kill()
            p.kill()


def test_address_really_reaches_the_clipboard():
    """In a program without a screen: it has a clipboard of its own, the one of the person is left alone."""
    code = ("from PySide6.QtGui import QGuiApplication; a = QGuiApplication([]); from printivo_studio.ui.controller import copy_text; "
            "from printivo_studio.ui.maker import MAKER; copy_text(MAKER['email']); assert a.clipboard().text() == MAKER['email']")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(ROOT / "src")}
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


def test_english_comes_first_and_a_choice_stays(tmp_path):
    """Also for a library that an older version made in Persian. The start screen is English whatever is chosen inside."""
    code = """
from PySide6.QtGui import QGuiApplication
a = QGuiApplication([])
from printivo_studio.core import paths
paths.ensure_data_folders()
from printivo_studio.core.store import Store
from printivo_studio.ui.app import load_texts, open_splash
from printivo_studio.ui.controller import Controller
store = Store()
store.set_setting('language', 'fa')
texts = load_texts()
c = Controller(store, texts)
assert c.property('language') == 'en' and not c.property('rtl') and c.property('S')['nav_home'] == texts['en']['nav_home']
c.setLanguage('fa')
c = Controller(store, texts)
assert c.property('language') == 'fa' and c.property('rtl')
splash = open_splash(texts, visible=False)
assert splash.rootObjects()[0].property('label') == 'Programmer and creator'
print('fine', flush=True)
import os
os._exit(0)
"""
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(ROOT / "src"), "PRINTIVO_HOME": str(tmp_path)}
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert "fine" in r.stdout, r.stderr


def _run(code, home, **more):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PRINTIVO_HOME": str(home), **more}
    if "QT_QPA_PLATFORM" not in more:
        env.pop("QT_QPA_PLATFORM", None)
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], env=env, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0 and "fine" in r.stdout, r.stdout + r.stderr


def test_no_large_library_before_the_logo(tmp_path):
    """They cost more than a second and a half; they are loaded beside the moving logo."""
    _run("""
import os, sys
import printivo_studio.ui.app as program
def logo(*_):
    print([m for m in ('cv2', 'numpy', 'onnx', 'onnxruntime', 'av', 'requests', 'pyopencl') if m in sys.modules] or 'fine', flush=True)
    os._exit(0)
program.open_splash = logo
program.main([])
""", tmp_path, QT_QPA_PLATFORM="offscreen")


def test_both_fonts_have_every_sign_of_the_program(tmp_path):
    """One missing sign makes Windows search all its fonts, and the window stands still for about a second."""
    _run(r"""
import os, re
from pathlib import Path
from PySide6.QtGui import QFont, QGuiApplication, QRawFont
a = QGuiApplication([])
from printivo_studio.ui import messages
from printivo_studio.ui.app import load_fonts, load_texts, ui_dir
load_fonts()
english, persian = (QRawFont.fromFont(QFont(n, 14)) for n in ('Segoe UI Variable Text', 'Vazirmatn'))
assert persian.familyName() == 'Vazirmatn'
texts = {'fa': [], 'en': [], 'both': []}
for language, all_of_it in load_texts().items():
    texts[language] += all_of_it.values()
def walk(x):
    if isinstance(x, str):
        texts['both'].append(x)
    elif isinstance(x, dict):
        [walk(y) for y in x.values()]
    elif isinstance(x, (tuple, list)):
        [walk(y) for y in x]
[walk(x) for n, x in vars(messages).items() if not n.startswith('_')]
for f in ui_dir('qml').rglob('*.qml'):
    code = re.sub(r'(^|\s)//.*', '', f.read_text('utf-8'))
    code = re.sub(r'/[^/\n]*\[[^\n]*?\]/', '', code)                                     # patterns are not shown
    texts['both'] += [re.sub(r'\\u([0-9A-Fa-f]{4})', lambda m: chr(int(m[1], 16)), t) for t in re.findall(r'"([^"\n]*)"', code)]
missing = set()
for language, many in texts.items():
    for t in many:
        fonts = [persian] if language == 'fa' or re.search('[\u0600-\u06ff]', t) else [english] if language == 'en' else [english, persian]
        missing |= {(hex(ord(c)), f.familyName(), t[:40]) for c in t for f in fonts if c not in '\n\t' and not f.supportsCharacter(ord(c))}
marks = [t for t in texts['both'] if '\u202a' in t]
assert marks, 'the direction marks were not found'
print(sorted(missing)[:20] or 'fine', flush=True)
os._exit(0)
""", tmp_path)
