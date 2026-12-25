"""Shared tools of the interface tests: every action is a real mouse click in the real program, every result is checked
in the controller, on the disk or in the picture, and written to <shots>/results.json."""
import json
import time

from PySide6.QtCore import QPoint
from PySide6.QtTest import QTest


class Kit:
    def __init__(self, ui, shots, part):
        self.ui, self.a, self.part, self.file, self.rows = ui, ui.app, part, shots / f"results_{part}.json", []

    def v(self, name):
        return self.a.property(name)

    def record(self, control, action, ok, detail="", effect=True):
        """effect=False: the control was pressed without an error, but nothing measured what it did."""
        self.rows.append(dict(part=self.part, language=self.v("language"), control=control, action=action, ok=bool(ok), effect=effect, detail=str(detail)[:200]))
        print("PASS" if ok else "FAIL", "|", control, "|", action, "|", str(detail)[:160], flush=True)
        self.file.write_text(json.dumps(self.rows, ensure_ascii=False, indent=1), "utf-8")

    def until(self, cond, limit=10.0):
        end = time.time() + limit
        while time.time() < end:
            try:
                if cond():
                    return True
            except (KeyError, IndexError, TypeError, AttributeError, RuntimeError):
                pass
            yield 0.05
        return False

    def reveal(self, item):
        """Scroll until the control is inside the visible part, as a person would: first its own list, then the panel around that list."""
        from PySide6.QtCore import QPointF
        moved, p = False, item.parentItem()
        while p is not None:
            if p.property("contentY") is not None and p.property("contentHeight") is not None:
                y, room = item.mapToItem(p, QPointF(0, 0)).y(), max(0.0, p.property("contentHeight") - p.height())
                if room > 0 and not (0 <= y and y + item.height() <= p.height() - 6):
                    p.setProperty("contentY", max(0.0, min(p.property("contentY") + y - 60, room)))
                    moved = True
            p = p.parentItem()
        return moved

    def travel(self, item):
        """Move the mouse to the control step by step, as a hand does: an open tip closes on the way."""
        try:
            b = self.ui.centre(item)
        except RuntimeError:
            return
        a = getattr(self, "mouse", None) or QPoint(b.x(), b.y() + 80)
        for i in range(1, 7):
            QTest.mouseMove(self.ui.window, QPoint(a.x() + (b.x() - a.x()) * i // 6, a.y() + (b.y() - a.y()) * i // 6))
            yield 0.03
        self.mouse = b
        yield 0.1

    def press(self, name, action, cond=None, limit=8.0, detail=None, **kw):
        """Click the control `name`, wait for `cond`, record the result."""
        item = None

        def there():
            nonlocal item
            item = self.ui.find(name=name, **kw)
            return item is not None
        if not (yield from self.until(there, 5)):
            return self.record(name, action, False, "control not on the screen")
        yield 0.25                                                        # let sliding pages come to rest
        if self.reveal(item):
            yield 0.3
        yield from self.travel(self.ui.find(name=name, **kw) or item)
        item = self.ui.find(name=name, **kw)
        if item is None:
            return self.record(name, action, False, "control went away before the click")
        reason = item.property("blockedReason")
        if reason:
            return self.record(name, action, False, f"blocked: {reason}")
        seen = len(self.ui.toasts)
        try:
            self.ui.click(self.ui.find(name=name, **kw) or item)
        except (LookupError, RuntimeError) as exc:
            return self.record(name, action, False, exc)
        ok = True if cond is None else (yield from self.until(cond, limit))
        new = "; ".join(t for _, t in self.ui.toasts[seen:])
        try:
            extra = str(detail()) if detail else ""
        except Exception as exc:
            extra = repr(exc)
        self.record(name, action, ok, " ".join(x for x in (extra, new) if x), effect=cond is not None or bool(new))
        return ok

    def slide(self, name, value_of, to=0.8, limit=4.0, action="drag"):
        """Drag a slider and check that its value changed."""
        item = self.ui.find(name=name)
        if item is None:
            return self.record(name, action, False, "control not on the screen")
        if self.reveal(item):
            yield 0.3
        old = value_of()
        self.ui.click(item, at=(to, 0.5))
        ok = yield from self.until(lambda: value_of() != old, limit)
        self.record(name, action, ok, f"{old} -> {value_of()}")

    def type(self, name, text):
        from PySide6.QtTest import QTest
        item = self.ui.find(name=name)
        yield 0.25
        if self.reveal(item):
            yield 0.3
        yield from self.travel(item)
        self.ui.click(item)
        yield 0.1
        item.setProperty("text", "")
        for ch in text:
            QTest.keyClick(self.ui.window, ch) if ch.isascii() else item.setProperty("text", (item.property("text") or "") + ch)
        yield 0.15
        self.record(name, "type into the field", item.property("text") == text, "" if "key" in name or "token" in name else item.property("text"))

    def job(self, limit=300):
        """Wait until the running job (and its follow-up) is over."""
        yield from self.until(lambda: self.v("job").get("active"), 10)
        done = yield from self.until(lambda: not self.v("job").get("active") and not self.v("queue"), limit)
        yield 0.3
        return done
