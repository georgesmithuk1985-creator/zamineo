"""The pictures of the Store package: python msix_images.py <folder>. Twice the nominal size, so they stay sharp on fine screens."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRectF, Qt                    # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer                   # noqa: E402

BRAND = Path(__file__).resolve().parents[1] / "assets" / "brand"
# name: width, height, share of the height that the logo takes, drawing
SIZES = {"StoreLogo": (100, 100, 1.0, "zamineo_icon"), "Square44x44Logo": (88, 88, 1.0, "zamineo_icon_small"), "Square71x71Logo": (142, 142, 0.72, "zamineo_icon"),
         "Square150x150Logo": (300, 300, 0.6, "zamineo_icon"), "Square310x310Logo": (620, 620, 0.5, "zamineo_icon"), "Wide310x150Logo": (620, 300, 0.6, "zamineo_icon")}


def draw(name: str, width: int, height: int, share: float, colour: str = "") -> QImage:
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor(colour) if colour else Qt.GlobalColor.transparent)
    side = height * share
    p = QPainter(image)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    QSvgRenderer(str(BRAND / f"{name}.svg")).render(p, QRectF((width - side) / 2, (height - side) / 2, side, side))
    p.end()
    return image


if __name__ == "__main__":
    app = QGuiApplication([])
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for file, (w, h, share, drawing) in SIZES.items():
        if not draw(drawing, w, h, share).save(str(out / f"{file}.png")):
            sys.exit(f"{file} could not be written")
