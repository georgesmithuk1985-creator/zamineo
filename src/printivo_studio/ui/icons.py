"""Icon provider for QML: image://icon/<name>/<rrggbb>[/<stroke>] draws a Lucide SVG sharply at any size.

The caller asks for physical pixels (sourceSize = size * devicePixelRatio), so nothing is ever scaled up.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QRectF, QSize, Qt, Slot
from PySide6.QtGui import QImage, QPainter
from PySide6.QtQuick import QQuickImageProvider
from PySide6.QtSvg import QSvgRenderer


def default_icon_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    return base / "assets" / "icons"


class IconProvider(QQuickImageProvider):
    def __init__(self, folder: Path | str | None = None):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.folder = Path(folder) if folder else default_icon_dir()
        self._svg = lru_cache(maxsize=None)(self._read)

    def _read(self, name: str) -> str:
        if not name.replace("-", "").isalnum():
            raise ValueError(f"bad icon name: {name!r}")
        return (self.folder / f"{name}.svg").read_text(encoding="utf-8")

    def requestImage(self, icon_id: str, size: QSize, requested: QSize) -> QImage:
        parts = icon_id.split("/")
        colour = parts[1] if len(parts) > 1 and len(parts[1]) == 6 else "f5f2ee"
        stroke = parts[2] if len(parts) > 2 else "1.75"
        side = max(8, max(requested.width(), requested.height()) or 24)
        image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        try:
            svg = self._svg(parts[0])
        except (OSError, ValueError):
            print(f"icon not found: {parts[0]}", file=sys.stderr)
            return image
        svg = svg.replace("currentColor", f"#{colour}").replace('stroke-width="2"', f'stroke-width="{stroke}"')
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, side, side))
        painter.end()
        return image


class BrandProvider(QQuickImageProvider):
    """image://brand/<part>: the Zamineo logo or one of its parts (tools/make_icon.py), from assets/brand."""

    def __init__(self, folder: Path):
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.folder = folder

    def requestImage(self, part: str, size: QSize, requested: QSize) -> QImage:
        side = max(16, requested.width(), requested.height()) if requested.width() > 0 else 256
        image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(str(self.folder / f"zamineo_{part}.svg")).render(painter, QRectF(0, 0, side, side))
        painter.end()
        return image


class Frame(QObject):
    """brand.paint(window, colour, light): the title bar of Windows follows the theme."""

    @Slot(QObject, str, bool)
    def paint(self, window, colour: str, light: bool) -> None:
        tint_title_bar(window, colour, light)


def install(engine, folder: Path | str | None = None) -> None:
    """Call once before loading a QML file: icons, logo, crisp text, title bar in the colour of the theme."""
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuick import QQuickWindow

    icons = IconProvider(folder)
    engine.addImageProvider("icon", icons)
    engine.addImageProvider("brand", BrandProvider(icons.folder.parent / "brand"))
    QQuickWindow.setTextRenderType(QQuickWindow.TextRenderType.NativeTextRendering)
    QGuiApplication.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    engine.brand_frame = Frame(engine)                       # kept alive with the engine
    engine.rootContext().setContextProperty("brand", engine.brand_frame)


def tint_title_bar(window, colour: str, light: bool = False) -> None:
    """Windows 11: paint the native title bar in the colour of the window. Older systems ignore it."""
    if sys.platform != "win32":
        return
    import ctypes

    r, g, b = (int(colour[i:i + 2], 16) for i in (0, 2, 4))
    hwnd = ctypes.c_void_p(int(window.winId()))
    dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
    for attribute, value in ((20, 0 if light else 1), (35, r | g << 8 | b << 16)):   # dark or light buttons, caption colour
        number = ctypes.c_int(value)
        dwm(hwnd, attribute, ctypes.byref(number), ctypes.sizeof(number))
