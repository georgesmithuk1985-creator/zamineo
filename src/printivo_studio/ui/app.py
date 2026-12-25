"""Opens the start screen and the window: fonts, icons, texts, controller, QML."""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import traceback
from pathlib import Path


def ui_dir(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", "")) / "printivo_studio" if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
    return base / name


def load_texts() -> dict:
    return {lang: json.loads((ui_dir("ui") / "i18n" / f"{lang}.json").read_text("utf-8")) for lang in ("fa", "en")}


def _single_instance(app):
    """A second start only brings the first window to the front."""
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from ..core import paths
    import hashlib
    name = "Zamineo-" + hashlib.sha1(str(paths.config_dir()).lower().encode()).hexdigest()[:10]
    s = QLocalSocket()
    s.connectToServer(name)
    if s.waitForConnected(400):
        s.write(b"show")
        s.waitForBytesWritten(400)
        return None
    QLocalServer.removeServer(name)
    server = QLocalServer(app)
    server.listen(name)
    return server


def read_window():
    """An engine that reads the files of the window on its own thread, so that open_window() finds them ready."""
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
    from ..core import paths
    from .icons import install
    load_fonts()
    engine = QQmlApplicationEngine()
    install(engine, paths.assets_dir() / "icons")
    engine.addImportPath(str(ui_dir("qml")))
    main = QUrl.fromLocalFile(str(ui_dir("qml") / "Main.qml"))
    return engine, main, QQmlComponent(engine, main, QQmlComponent.CompilationMode.Asynchronous, engine)


def open_window(visible: bool = True, read=None):
    """Controller and QML of the real app (also used by tools/drive_ui.py, which presses every button)."""
    from .controller import Controller
    engine, main, _files = read or read_window()
    controller = Controller(ui_texts=load_texts())
    engine.rootContext().setContextProperty("app", controller)
    if not visible:
        engine.setInitialProperties({"visible": False})
    engine.load(main)
    return controller, engine


def load_fonts() -> None:
    from PySide6.QtGui import QFontDatabase, QGuiApplication
    from ..core import paths
    app = QGuiApplication.instance()                         # asking Windows for all its fonts would take a second
    if not app.property("own_fonts"):
        app.setProperty("own_fonts", True)
        for f in (paths.assets_dir() / "fonts").glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(f))


def open_splash(texts: dict, visible: bool = True):
    """The start screen (qml/Splash.qml): logo, name of the program, name of its maker. Always in English."""
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlApplicationEngine
    from .. import __version__
    from ..core import paths
    from .icons import install
    from .maker import NAME
    load_fonts()
    engine = QQmlApplicationEngine()
    install(engine, paths.assets_dir() / "icons")
    engine.setInitialProperties(dict(label=texts["en"]["about_maker"], maker=NAME, version=__version__, visible=visible))
    engine.load(QUrl.fromLocalFile(str(ui_dir("qml") / "Splash.qml")))
    return engine


def main(args: list[str]) -> int:
    from PySide6.QtCore import QTimer, QtMsgType, QUrl, qInstallMessageHandler
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQuickControls2 import QQuickStyle
    from ..core import paths
    from ..core.logs import setup_logging
    from ..providers.credentials import install_redaction

    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    if paths.is_portable():                                  # nothing is left behind on the computer
        os.environ["QML_DISK_CACHE_PATH"] = str(paths.config_dir() / "qmlcache")
        os.environ["QSG_RHI_DISABLE_DISK_CACHE"] = "1"
    if sys.platform == "win32" and not paths.is_packaged():  # a Store package has its own number, which the taskbar needs
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GeorgeSmith.Zamineo")
    app = QGuiApplication(sys.argv[:1])
    app.setApplicationName("Zamineo")
    app.setOrganizationName("George Smith")
    QQuickStyle.setStyle("Basic")
    assets = paths.assets_dir()
    app.setWindowIcon(QIcon(str(assets / "brand" / "app.ico")))
    server = _single_instance(app)
    if server is None:
        return 0
    if not paths.data_root_available():                      # the data drive is unplugged: say so, never start an empty library elsewhere
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, f"The drive of the data folder is not connected:\n{paths.data_root()}\n\nدرایو پوشه داده وصل نیست.",
                                         "Zamineo", 0x30 | 0x100000)
        return 1
    paths.ensure_data_folders()
    install_redaction()
    setup_logging(paths.logs_dir(), "app")
    log = logging.getLogger("printivo.app")

    def hook(kind, value, tb):
        log.error("unhandled\n%s", "".join(traceback.format_exception(kind, value, tb)))
    sys.excepthook = hook

    def qt_message(kind, _context, text):
        if kind != QtMsgType.QtDebugMsg:
            log.log(logging.INFO if kind == QtMsgType.QtInfoMsg else logging.WARNING, "qt: %s", text)
    qInstallMessageHandler(qt_message)

    texts = load_texts()
    splash_engine = open_splash(texts)
    splash = splash_engine.rootObjects()[0] if splash_engine.rootObjects() else None
    parts: dict = {}                                         # controller, engine, window, as soon as they exist

    def show():
        while (c := server.nextPendingConnection()) is not None:
            c.close()
        window = parts.get("window")
        if window is None:
            return splash and splash.raise_()
        window.show()
        window.raise_()
        window.requestActivate()

    def failed():
        import ctypes
        if splash:
            splash.close()
        ctypes.windll.user32.MessageBoxW(None, texts["en"]["start_error"] + "\n\n" + texts["fa"]["start_error"] + f"\n\n{paths.logs_dir()}", "Zamineo", 0x10 | 0x100000)
        app.exit(1)

    def build():
        """Runs while the logo stands still, because the window needs a moment on this thread."""
        try:
            parts["controller"], parts["engine"] = open_window(visible=False, read=parts.pop("read"))
        except Exception:
            log.exception("the program could not be started")
            return failed()
        if not parts["engine"].rootObjects():
            log.error("the interface could not be loaded")
            return failed()
        parts["window"] = parts["engine"].rootObjects()[0]
        app.aboutToQuit.connect(server.close)                # a new start from now on opens a new window and does not call this one
        app.aboutToQuit.connect(parts["controller"].shutdown)
        for a in args:                                       # "open with" and tests
            if Path(a).is_file():
                parts["controller"].importVideo(QUrl.fromLocalFile(str(Path(a).resolve())).toString())
        if splash:
            splash.setProperty("ready", True)
        else:
            show()

    def load():                                              # the large libraries, beside the moving logo
        try:
            import onnxruntime  # noqa: F401

            from . import cloud, controller, live  # noqa: F401
        except Exception:
            log.exception("a part of the program could not be loaded")       # build() reports it to the user
    parts["read"] = read_window()
    loader = threading.Thread(target=load, daemon=True)
    loader.start()

    def turn():
        if not loader.is_alive():
            timer.stop()
            build()
    timer = QTimer(interval=30)
    timer.timeout.connect(turn)
    if splash and splash.property("intro"):                  # no Python on this thread while the logo moves: it would wait for the libraries
        splash.introChanged.connect(timer.start)
    else:
        timer.start()
    if splash:
        def reveal():
            show()
            app.setQuitOnLastWindowClosed(True)
            splash.leave()
        splash.finished.connect(reveal)
        app.setQuitOnLastWindowClosed(False)                 # the start screen closes, the program stays
    server.newConnection.connect(show)
    code = app.exec()
    parts.pop("engine", None)
    parts.clear()
    log.info("closed")
    return code
