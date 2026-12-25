"""The Zamineo logo: a Z made of a paper backdrop, with a person cut out of it. Drawn here as vector shapes.

Writes assets/brand: the whole icon, a calmer icon for small sizes, the four parts (the start screen moves them), app.ico and app_512.png.
"""
import io
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image                                                                          # noqa: E402
from PySide6.QtCore import QBuffer, QByteArray, QPointF, QRectF, Qt                             # noqa: E402
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QPainterPath, QPainterPathStroker  # noqa: E402
from PySide6.QtSvg import QSvgRenderer                                                          # noqa: E402

BRAND = Path(__file__).resolve().parents[1] / "assets" / "brand"
app = QGuiApplication(sys.argv[:1])


def poly(*pts):
    p = QPainterPath(QPointF(*pts[0]))
    for q in pts[1:]:
        p.lineTo(QPointF(*q))
    p.closeSubpath()
    return p


def grow(path, r):
    s = QPainterPathStroker()
    s.setWidth(2 * r)
    s.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    s.setCapStyle(Qt.PenCapStyle.RoundCap)
    return path.united(s.createStroke(path)).simplified()


def box(x, y, w, h, r=0.0):
    p = QPainterPath()
    p.addRoundedRect(QRectF(x, y, w, h), r, r)
    return p


def d(path):
    out, i = [], 0
    while i < path.elementCount():
        e = path.elementAt(i)
        if e.type == QPainterPath.ElementType.MoveToElement:
            out.append(f"M{e.x:.1f} {e.y:.1f}")
        elif e.type == QPainterPath.ElementType.LineToElement:
            out.append(f"L{e.x:.1f} {e.y:.1f}")
        else:
            a, b = path.elementAt(i + 1), path.elementAt(i + 2)
            out.append(f"C{e.x:.1f} {e.y:.1f} {a.x:.1f} {a.y:.1f} {b.x:.1f} {b.y:.1f}")
            i += 2
        i += 1
    return "".join(out) + "Z"


def shape(path, fill):
    return f'<path d="{d(path)}" fill="{fill}"/>'


def lin(i, x1, y1, x2, y2, *stops):
    return (f'<linearGradient id="{i}" gradientUnits="userSpaceOnUse" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">'
            + "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops) + "</linearGradient>")


def svg(body):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><defs>{DEFS}</defs>{body}</svg>'


DEFS = (lin("t", 16, 16, 496, 496, (0, "#1C1746"), (1, "#090918")) + lin("s", 370, 140, 150, 390, (0, "#4A28E2"), (.5, "#7B5EFF"), (1, "#35C6FF"))
        + lin("r", 0, 92, 0, 166, (0, "#D3C8FF"), (.42, "#9079FF"), (1, "#4325CC")) + lin("f", 94, 0, 418, 0, (0, "#35C6FF"), (1, "#86EBFF")))
head = QPainterPath()
head.addEllipse(QPointF(346, 236), 32, 32)
body = QPainterPath(QPointF(284, 338))
body.cubicTo(284, 298, 310, 280, 346, 280)
body.cubicTo(382, 280, 408, 298, 408, 338)
body.closeSubpath()
person = head.united(grow(body, 1))
whole = grow(poly((290, 140), (392, 140), (216, 384), (114, 384)), 12)
roll, floor = shape(box(94, 92, 324, 74, 37), "url(#r)"), shape(box(94, 350, 324, 70, 35), "url(#f)")
sheet = shape(whole.subtracted(grow(person, 13)).simplified(), "url(#s)")
tile = shape(box(16, 16, 480, 480, 112), "url(#t)")
FILES = dict(roll=svg(roll), sheet=svg(sheet), floor=svg(floor), person=svg(shape(person, "#FFFFFF")), mark=svg(sheet + floor + roll + shape(person, "#FFFFFF")),
             icon=svg(tile + sheet + floor + roll + shape(person, "#FFFFFF")), icon_small=svg(tile + shape(whole, "url(#s)") + floor + roll))


def draw(text, size):
    img = QImage(size * 4, size * 4, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(text.encode())).render(p)
    p.end()
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    img.save(buffer, "PNG")
    return Image.open(io.BytesIO(bytes(buffer.data()))).convert("RGBA").resize((size, size), Image.LANCZOS)


for name, text in FILES.items():
    (BRAND / f"zamineo_{name}.svg").write_text(text, "utf-8")
draw(FILES["icon"], 512).save(BRAND / "app_512.png")
sizes = [256, 128, 64, 48, 40, 32, 24, 20, 16]
frames = [draw(FILES["icon" if s > 32 else "icon_small"], s) for s in sizes]
frames[0].save(BRAND / "app.ico", format="ICO", sizes=[(s, s) for s in sizes], append_images=frames[1:])
for s in (55, 83, 110, 138):                                  # the corner of the Setup pages, for 100 to 250 % screens
    draw(FILES["icon"], s).save(BRAND / f"setup_{s}.png")
print("brand files written")
