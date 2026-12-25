"""Starts worker processes one after another and turns their messages into Qt signals. The queue itself is stored in
the library, so it survives a restart."""
from __future__ import annotations

import json
import logging
import os
import sys
import uuid
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal

from ..core import paths

log = logging.getLogger("printivo.runner")


def worker_command(*args: str) -> tuple[str, list[str]]:
    if paths.is_frozen():
        return str(paths.app_dir() / "ZamineoWorker.exe"), list(args)
    return sys.executable, ["-m", "printivo_studio", *args]


def _process(parent) -> QProcess:
    # Qt hides the console window of a helper by itself when the app has none.
    p = QProcess(parent)
    env = QProcessEnvironment.systemEnvironment()
    env.insert("PYTHONIOENCODING", "utf-8")
    p.setProcessEnvironment(env)
    return p


class LineReader:
    def __init__(self):
        self.rest = b""

    def feed(self, data: bytes):
        *lines, self.rest = (self.rest + data).split(b"\n")
        for line in lines:
            try:
                yield json.loads(line)
            except ValueError:
                log.warning("unreadable worker line: %r", line[:200])


class JobRunner(QObject):
    message = Signal(str, dict)                 # job id, worker message
    ended = Signal(str, str)                    # job id, "done" | "cancelled" | "failed"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc: QProcess | None = None
        self.job_id = ""
        self.control: Path | None = None
        self.outcome = ""

    @property
    def busy(self) -> bool:
        return self.proc is not None

    def start(self, job_id: str, data: dict, folder: Path) -> None:
        assert not self.busy
        folder.mkdir(parents=True, exist_ok=True)
        file = folder / f"job_{job_id}.json"
        file.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        self.control = Path(str(file) + ".control")
        self.control.write_text("run", "utf-8")
        self.job_id, self.outcome, self.reader = job_id, "", LineReader()
        program, args = worker_command("--worker", str(file))
        self.proc = _process(self)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.readyReadStandardError.connect(self._errors)
        self.proc.finished.connect(self._finished)
        self.proc.errorOccurred.connect(self._failed_to_start)
        self.proc.start(program, args)

    def command(self, word: str) -> None:
        if self.control:
            self.control.write_text(word, "utf-8")

    SAVING = 25_000                              # ms; the stable engine needs 1 to 3 s to save its place, the one with finer edges up to 15 s

    def stop_now(self) -> str:
        """App is closing: the worker finishes the pictures it is working on and saves its place, then it ends. Says how it ended."""
        if self.proc:
            self.proc.finished.disconnect(self._finished)
            self.command("cancel")
            if not self.proc.waitForFinished(self.SAVING):
                log.warning("the worker did not end in time; the pictures since the last saved piece are made again")
                self.proc.kill()
                self.proc.waitForFinished(3000)
            self._read()                                 # it may have finished the whole job in the meantime
        return self.outcome

    def _read(self) -> None:
        for d in self.reader.feed(bytes(self.proc.readAllStandardOutput())):
            if d.get("type") in ("done", "cancelled", "error"):
                self.outcome = {"error": "failed"}.get(d["type"], d["type"])
            self.message.emit(self.job_id, d)

    def _errors(self) -> None:
        text = bytes(self.proc.readAllStandardError()).decode("utf-8", "replace").strip()
        if text:
            log.info("worker: %s", text[-1500:])

    def _failed_to_start(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self.message.emit(self.job_id, {"type": "error", "key": "err_worker", "detail": self.proc.errorString()})
            self.outcome = "failed"
            self._finished()

    def _finished(self, *_):
        if self.proc is None:
            return
        self._read()
        if not self.outcome:                         # crash without a message
            self.message.emit(self.job_id, {"type": "error", "key": "err_worker", "detail": f"exit {self.proc.exitCode()}"})
            self.outcome = "failed"
        for f in (self.control, Path(str(self.control)[:-8])):
            f.unlink(missing_ok=True)
        self.proc.deleteLater()
        self.proc, job, outcome = None, self.job_id, self.outcome
        self.ended.emit(job, outcome)


class StillRunner(QObject):
    """Newest request wins; the helper is stopped after a few quiet minutes to free memory."""
    ready = Signal(dict)
    failed = Signal(str)

    def __init__(self, out_dir: Path, log_dir: Path, parent=None):
        super().__init__(parent)
        self.out, self.log_dir = out_dir, log_dir
        self.proc: QProcess | None = None
        self.waiting: dict | None = None
        self.running = False
        self.idle = QTimer(self, interval=240_000, singleShot=True)
        self.idle.timeout.connect(self.stop)
        self.files: list[Path] = []

    def request(self, data: dict) -> None:
        self.waiting = data
        self._next()

    def _next(self) -> None:
        if self.running or self.waiting is None:
            return
        if self.proc is None:
            self.reader = LineReader()
            self.proc = _process(self)
            self.proc.readyReadStandardOutput.connect(self._read)
            self.proc.readyReadStandardError.connect(lambda: log.info("still: %s", bytes(self.proc.readAllStandardError()).decode("utf-8", "replace")[-800:]))
            self.proc.finished.connect(self._ended)
            program, args = worker_command("--still", str(self.log_dir))
            self.proc.start(program, args)
        self.out.mkdir(parents=True, exist_ok=True)
        data, self.waiting = dict(self.waiting), None
        data["id"] = uuid.uuid4().hex[:10]
        data["out"] = str(self.out / f"still_{data['id']}.jpg")
        self.running = True
        self.proc.write((json.dumps(data) + "\n").encode())
        self.idle.start()

    def _read(self) -> None:
        for d in self.reader.feed(bytes(self.proc.readAllStandardOutput())):
            self.running = False
            if d["type"] == "still":
                self.files.append(Path(d["path"]))
                while len(self.files) > 3:                       # the view may still show the newest ones
                    self.files.pop(0).unlink(missing_ok=True)
                self.ready.emit(d)
            else:
                self.failed.emit(d.get("detail", ""))
        self._next()

    def _ended(self, *_):
        if self.proc:
            self.proc.deleteLater()
        self.proc, was_running, self.running = None, self.running, False
        if was_running:
            self.failed.emit("still helper ended")

    def stop(self) -> None:
        if self.proc:
            self.proc.finished.disconnect(self._ended)
            self.proc.write(b'{"quit": true}\n')
            if not self.proc.waitForFinished(1500):
                self.proc.kill()
                self.proc.waitForFinished(1500)
            self.proc.deleteLater()
        self.proc, self.running, self.waiting = None, False, None


def clean_stills(folder: Path) -> None:
    for f in folder.glob("still_*.jpg"):
        try:
            os.unlink(f)
        except OSError:
            pass
