"""The library: one SQLite file with projects, backgrounds, jobs, issues, corrections, exports, usage and settings.

- Rollback journal, not WAL: the data folder may live on an exFAT USB disk.
- One connection per thread. Writes are short BEGIN IMMEDIATE transactions, so the window and the worker process can
  use the file at the same time.
- Every method takes and returns plain values and dicts.
- Errors the user can see are StoreError with a stable text key (providers/messages.py).
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
import weakref
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable, Iterator

import cv2
import numpy as np

from . import paths

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
VIDEO_TYPES = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}
THUMB_WIDTH = 480
MY_BACKGROUNDS = "my"

BUILTIN_CATEGORIES = (
    ("black_orange", "استودیوی لوکس چاپ سه‌بعدی مشکی و نارنجی", "Black and orange luxury 3D printing studio"),
    ("white_blue", "استودیوی فناوری مدرن سفید و آبی", "White and blue modern technology studio"),
    ("wooden_shelf", "استودیوی سینمایی با قفسه چوبی", "Cinematic wooden shelf studio"),
    ("black_purple", "استودیوی فناوری مشکی و بنفش", "Black and purple technology studio"),
    ("printivo_flagship", "استودیوی سه‌بعدی ویژه Printivo", "Premium Printivo 3D flagship studio"),
    (MY_BACKGROUNDS, "پس‌زمینه‌های من", "My backgrounds"),
)

# Position in this tuple + 1 = PRAGMA user_version. Never edit an entry that was shipped; append a new one.
MIGRATIONS = ("""
CREATE TABLE categories (
  id TEXT PRIMARY KEY, name_fa TEXT NOT NULL, name_en TEXT NOT NULL, builtin INTEGER NOT NULL DEFAULT 0,
  sort INTEGER NOT NULL DEFAULT 100);
CREATE TABLE backgrounds (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, name_fa TEXT, category TEXT NOT NULL REFERENCES categories(id),
  file TEXT NOT NULL, thumb TEXT, kind TEXT NOT NULL CHECK (kind IN ('image','video')),
  favorite INTEGER NOT NULL DEFAULT 0, builtin INTEGER NOT NULL DEFAULT 0,
  width INTEGER NOT NULL DEFAULT 0, height INTEGER NOT NULL DEFAULT 0,
  scale REAL NOT NULL DEFAULT 1, x REAL NOT NULL DEFAULT 0, y REAL NOT NULL DEFAULT 0, blur REAL NOT NULL DEFAULT 0,
  license TEXT NOT NULL DEFAULT '', created REAL NOT NULL);
CREATE TABLE projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, source_path TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'new', info_json TEXT NOT NULL DEFAULT '{}', look_json TEXT NOT NULL DEFAULT '{}',
  engine TEXT, processing_height INTEGER, background_id TEXT REFERENCES backgrounds(id) ON DELETE SET NULL,
  qc_json TEXT NOT NULL DEFAULT '{}', pack_json TEXT NOT NULL DEFAULT '{}', full_alpha INTEGER NOT NULL DEFAULT 0,
  preview_start INTEGER NOT NULL DEFAULT 0, preview_frames INTEGER NOT NULL DEFAULT 0);
CREATE TABLE jobs (
  id TEXT PRIMARY KEY, project TEXT REFERENCES projects(id) ON DELETE CASCADE, kind TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued', params_json TEXT NOT NULL DEFAULT '{}',
  result_json TEXT NOT NULL DEFAULT '{}', progress REAL NOT NULL DEFAULT 0,
  created REAL NOT NULL, started REAL, finished REAL, error TEXT);
CREATE INDEX jobs_status ON jobs(status, created);
CREATE TABLE issues (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  frame INTEGER NOT NULL, end_frame INTEGER NOT NULL, kind TEXT NOT NULL, severity TEXT NOT NULL,
  measured_json TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'open', created REAL NOT NULL);
CREATE INDEX issues_project ON issues(project, frame);
CREATE TABLE corrections (
  id INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  frame INTEGER NOT NULL, end_frame INTEGER NOT NULL, mode TEXT NOT NULL,
  data_json TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL);
CREATE INDEX corrections_project ON corrections(project, frame);
CREATE TABLE exports (
  id TEXT PRIMARY KEY, project TEXT REFERENCES projects(id) ON DELETE SET NULL, project_name TEXT NOT NULL,
  path TEXT NOT NULL, thumb TEXT, size INTEGER NOT NULL DEFAULT 0, width INTEGER, height INTEGER, fps TEXT,
  codec TEXT, duration REAL, options_json TEXT NOT NULL DEFAULT '{}', verified INTEGER NOT NULL DEFAULT 0,
  checks_json TEXT NOT NULL DEFAULT '[]', created REAL NOT NULL);
CREATE TABLE usage (
  id INTEGER PRIMARY KEY AUTOINCREMENT, created REAL NOT NULL, updated REAL NOT NULL, month TEXT NOT NULL,
  provider TEXT NOT NULL, engine TEXT NOT NULL, kind TEXT NOT NULL, project TEXT,
  idem_key TEXT NOT NULL, state TEXT NOT NULL
    CHECK (state IN ('quoted','approved','submitted','finished','failed','unknown')),
  paid INTEGER NOT NULL DEFAULT 1, estimate_usd REAL, actual_usd REAL, cost_note TEXT NOT NULL DEFAULT 'estimate',
  token_hash TEXT, request_id TEXT, request_json TEXT NOT NULL DEFAULT '{}', detail_json TEXT NOT NULL DEFAULT '{}',
  error TEXT);
CREATE UNIQUE INDEX usage_one_active ON usage(idem_key) WHERE state IN ('approved','submitted','unknown');
CREATE INDEX usage_month ON usage(month, state);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
""",)


class StoreError(Exception):
    """`key` + `params` select a text from providers/messages.py. The message itself is for the log only."""

    def __init__(self, key: str, detail: str = "", **params):
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail, self.params = key, detail, params


def new_id() -> str:
    return uuid.uuid4().hex[:16]


def _inside(path: Path, folder: Path) -> bool:
    return folder.resolve() in path.resolve().parents


def _columns(values: dict, allowed: set[str], json_keys: dict[str, str]) -> dict:
    out = {}
    for key, value in values.items():
        if key in json_keys:
            out[json_keys[key]] = json.dumps(value, ensure_ascii=False)
        elif key in allowed:
            out[key] = int(value) if isinstance(value, bool) else str(value) if isinstance(value, Path) else value
        else:
            raise KeyError(f"Unknown field: {key}")
    return out


class _Connection(sqlite3.Connection):
    """Closes itself together with its thread: Qt's pool threads come and go."""

    def __del__(self):
        self.close()


class Store:
    def __init__(self, path: str | Path | None = None):
        """Without a path the library in data_root() is used (folders are created)."""
        if path is None:
            path = paths.ensure_data_folders() / "library.db"
        self.path = Path(path)
        self.root = self.path.parent
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._all: weakref.WeakSet[_Connection] = weakref.WeakSet()
        self._guard = threading.Lock()
        self._migrate()

    # --- connection ------------------------------------------------------------------------------------------------
    def _db(self) -> sqlite3.Connection:
        db = getattr(self._local, "db", None)
        if db is None:
            # isolation_level=None: transactions are opened only by _write(). close() may run in another thread.
            db = sqlite3.connect(self.path, timeout=20, isolation_level=None, check_same_thread=False,
                                 factory=_Connection)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=FULL")
            self._local.db = db
            with self._guard:
                self._all.add(db)
        return db

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        db = self._db()
        if db.in_transaction:          # nested call inside one unit of work
            yield db
            return
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")

    def transaction(self):
        """`with store.transaction():` groups several calls into one unit of work. Keep it short."""
        return self._write()

    def close(self) -> None:
        with self._guard:
            for db in list(self._all):
                db.close()
            self._all.clear()
        self._local = threading.local()

    def _migrate(self) -> None:
        try:
            db = self._db()
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > len(MIGRATIONS):
                raise StoreError("err_library_newer", f"library version {version}")
            if 0 < version < len(MIGRATIONS):
                backup = self.path.with_name(f"library.before-v{len(MIGRATIONS)}.db")
                target = sqlite3.connect(backup)
                try:
                    db.backup(target)
                finally:
                    target.close()
            with self._write():
                version = db.execute("PRAGMA user_version").fetchone()[0]     # another process may have been first
                for number in range(version, len(MIGRATIONS)):
                    for statement in MIGRATIONS[number].split(";\n"):
                        if statement.strip():
                            db.execute(statement)
                    db.execute(f"PRAGMA user_version={number + 1}")
                for sort, (key, fa, en) in enumerate(BUILTIN_CATEGORIES):
                    db.execute("INSERT INTO categories(id,name_fa,name_en,builtin,sort) VALUES(?,?,?,1,?) "
                               "ON CONFLICT(id) DO UPDATE SET name_fa=excluded.name_fa, name_en=excluded.name_en, "
                               "builtin=1, sort=excluded.sort", (key, fa, en, sort))
        except (sqlite3.DatabaseError, StoreError) as exc:
            self.close()
            if isinstance(exc, StoreError):
                raise
            raise StoreError("err_library_damaged", str(exc)) from exc

    # --- small helpers ---------------------------------------------------------------------------------------------
    def _rows(self, sql: str, args: Iterable = ()) -> list[sqlite3.Row]:
        return self._db().execute(sql, tuple(args)).fetchall()

    def _row(self, sql: str, args: Iterable = ()) -> sqlite3.Row | None:
        return self._db().execute(sql, tuple(args)).fetchone()

    def _insert(self, table: str, values: dict) -> int:
        names = ",".join(values)
        with self._write() as db:
            return db.execute(f"INSERT INTO {table}({names}) VALUES({','.join('?' * len(values))})",
                              tuple(values.values())).lastrowid

    def _update(self, table: str, row_id, values: dict) -> None:
        if not values:
            return
        sets = ",".join(f"{k}=?" for k in values)
        with self._write() as db:
            if db.execute(f"UPDATE {table} SET {sets} WHERE id=?", (*values.values(), row_id)).rowcount == 0:
                raise StoreError("err_not_found", f"{table} {row_id}")

    def _to_db_path(self, path: str | Path | None) -> str | None:
        """Files below the data folder are stored relative to it, so the library survives a new drive letter."""
        if path is None:
            return None
        path = Path(path)
        try:
            return path.resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return str(path)

    def _from_db_path(self, text: str | None) -> str | None:
        return None if not text else text if Path(text).is_absolute() else str(self.root / text)

    # --- projects --------------------------------------------------------------------------------------------------
    _PROJECT = {"name", "source_path", "status", "engine", "processing_height", "background_id", "full_alpha",
                "preview_start", "preview_frames"}
    _PROJECT_JSON = {"info": "info_json", "look": "look_json", "qc": "qc_json", "pack": "pack_json"}

    def _project(self, row: sqlite3.Row) -> dict:
        d = dict(row)
        for key, column in self._PROJECT_JSON.items():
            d[key] = json.loads(d.pop(column))
        d["full_alpha"] = bool(d["full_alpha"])
        return d

    def project_folder(self, project_id: str, create: bool = False) -> Path:
        folder = self.root / "projects" / paths.project_dir(project_id).name       # project_dir checks the id
        if create:
            for sub in ("alpha", "corrections"):
                (folder / sub).mkdir(parents=True, exist_ok=True)
        return folder

    def create_project(self, name: str, source_path: str | Path, **fields) -> dict:
        now, project_id = time.time(), new_id()
        values = {"id": project_id, "name": name.strip() or Path(source_path).stem, "source_path": str(source_path),
                  "created": now, "updated": now, **_columns(fields, self._PROJECT, self._PROJECT_JSON)}
        self.project_folder(project_id, create=True)
        self._insert("projects", values)
        return self.get_project(project_id)

    def get_project(self, project_id: str) -> dict:
        row = self._row("SELECT * FROM projects WHERE id=?", (project_id,))
        if row is None:
            raise StoreError("err_not_found", f"project {project_id}")
        return self._project(row)

    def list_projects(self) -> list[dict]:
        return [self._project(r) for r in self._rows("SELECT * FROM projects ORDER BY updated DESC, rowid DESC")]

    def update_project(self, project_id: str, **fields) -> dict:
        """Fields: name, source_path, status, engine, processing_height, background_id, full_alpha, preview_start,
        preview_frames, info, look, qc, pack (the last four are dicts and are replaced as a whole)."""
        self._update("projects", project_id,
                     {**_columns(fields, self._PROJECT, self._PROJECT_JSON), "updated": time.time()})
        return self.get_project(project_id)

    def delete_project(self, project_id: str) -> None:
        """Removes our own project folder and the library entry. The source video is never touched."""
        project = self.get_project(project_id)
        base = (self.root / "projects").resolve()
        folder = self.project_folder(project_id)
        if folder.exists():
            real = folder.resolve()
            if real.parent != base or real.name != project_id or folder.is_symlink() or os.path.isjunction(folder):
                raise StoreError("err_unsafe_delete", f"{real} is not directly inside {base}")
            if _inside(Path(project["source_path"]), real):
                raise StoreError("err_unsafe_delete", "the source video is inside the project folder")
            try:
                shutil.rmtree(real)
            except OSError as exc:
                raise StoreError("err_folder_in_use", str(exc)) from exc
        with self._write() as db:
            db.execute("DELETE FROM projects WHERE id=?", (project_id,))

    # --- categories and backgrounds --------------------------------------------------------------------------------
    def list_categories(self, language: str = "en") -> list[dict]:
        rows = self._rows("SELECT c.*, COUNT(b.id) AS count FROM categories c LEFT JOIN backgrounds b "
                          "ON b.category=c.id GROUP BY c.id ORDER BY c.sort, c.rowid")
        return [{**dict(r), "builtin": bool(r["builtin"]), "name": r["name_fa" if language == "fa" else "name_en"]}
                for r in rows]

    def add_category(self, name: str) -> dict:
        name = name.strip()
        if not name:
            raise StoreError("err_empty_name")
        for row in self._rows("SELECT * FROM categories"):
            if name.casefold() in (row["name_fa"].casefold(), row["name_en"].casefold()):
                raise StoreError("err_category_exists", name=name)
        key = new_id()
        self._insert("categories", {"id": key, "name_fa": name, "name_en": name})
        return {"id": key, "name_fa": name, "name_en": name, "name": name, "builtin": False, "count": 0}

    def rename_category(self, category_id: str, name: str) -> None:
        self._own_category(category_id)
        if not name.strip():
            raise StoreError("err_empty_name")
        self._update("categories", category_id, {"name_fa": name.strip(), "name_en": name.strip()})

    def remove_category(self, category_id: str) -> None:
        """The pictures in it move to "My backgrounds"."""
        self._own_category(category_id)
        with self._write() as db:
            db.execute("UPDATE backgrounds SET category=? WHERE category=?", (MY_BACKGROUNDS, category_id))
            db.execute("DELETE FROM categories WHERE id=?", (category_id,))

    def _own_category(self, category_id: str) -> None:
        row = self._row("SELECT builtin FROM categories WHERE id=?", (category_id,))
        if row is None:
            raise StoreError("err_not_found", f"category {category_id}")
        if row["builtin"]:
            raise StoreError("err_builtin")

    def _background(self, row: sqlite3.Row) -> dict:
        d = dict(row)
        d["file"], d["thumb"] = self._from_db_path(d["file"]), self._from_db_path(d["thumb"])
        d["favorite"], d["builtin"] = bool(d["favorite"]), bool(d["builtin"])
        return d

    def get_background(self, background_id: str) -> dict:
        row = self._row("SELECT * FROM backgrounds WHERE id=?", (background_id,))
        if row is None:
            raise StoreError("err_not_found", f"background {background_id}")
        return self._background(row)

    def list_backgrounds(self, category: str | None = None, favorites: bool = False) -> list[dict]:
        where, args = [], []
        if category:
            where.append("category=?")
            args.append(category)
        if favorites:
            where.append("favorite=1")
        sql = "SELECT * FROM backgrounds" + (" WHERE " + " AND ".join(where) if where else "")
        return [self._background(r) for r in self._rows(sql + " ORDER BY builtin DESC, created, rowid", args)]

    def import_background(self, source: str | Path, category: str = MY_BACKGROUNDS, name: str = "",
                          license: str = "") -> dict:
        """Copy the user's picture or video into the library and make a small preview. The original is only read."""
        source = Path(source)
        suffix = source.suffix.lower()
        kind = "image" if suffix in IMAGE_TYPES else "video" if suffix in VIDEO_TYPES else None
        if kind is None:
            raise StoreError("err_background_type", name=source.name)
        if not source.is_file():
            raise StoreError("err_file_missing", name=source.name)
        if self._row("SELECT 1 FROM categories WHERE id=?", (category,)) is None:
            raise StoreError("err_not_found", f"category {category}")
        size, thumb = read_picture(source, kind)            # checks the file before anything is copied
        folder = self.root / "backgrounds"
        folder.mkdir(parents=True, exist_ok=True)
        background_id = new_id()
        target, thumb_file = folder / f"{background_id}{suffix}", folder / f"{background_id}.thumb.jpg"
        part = target.with_name(target.name + ".part")
        try:
            shutil.copyfile(source, part)
            if part.stat().st_size != source.stat().st_size:
                raise OSError("The copy is incomplete.")
            os.replace(part, target)
            thumb_file.write_bytes(thumb)
            self._insert("backgrounds", {
                "id": background_id, "name": name.strip() or source.stem, "category": category,
                "file": self._to_db_path(target), "thumb": self._to_db_path(thumb_file), "kind": kind,
                "width": size[0], "height": size[1], "license": license, "created": time.time()})
        except OSError as exc:
            for f in (part, target, thumb_file):
                f.unlink(missing_ok=True)
            raise StoreError("err_copy_failed", str(exc), name=source.name) from exc
        return self.get_background(background_id)

    def register_builtin_background(self, background_id: str, file: str | Path, category: str, name_en: str,
                                    name_fa: str, license: str) -> dict:
        """Add or refresh a picture that ships with the app. It is used in place; only its preview goes to the
        library. The user's own choices (favorite, position, category) stay."""
        file = Path(file)
        kind = "image" if file.suffix.lower() in IMAGE_TYPES else "video"
        old = self._row("SELECT * FROM backgrounds WHERE id=?", (background_id,))
        if old and self._from_db_path(old["file"]) == str(file) and Path(self._from_db_path(old["thumb"])).is_file():
            return self._background(old)
        size, thumb = read_picture(file, kind)
        thumb_file = self.root / "backgrounds" / f"{background_id}.thumb.jpg"
        thumb_file.parent.mkdir(parents=True, exist_ok=True)
        thumb_file.write_bytes(thumb)
        with self._write() as db:
            db.execute(
                "INSERT INTO backgrounds(id,name,name_fa,category,file,thumb,kind,builtin,width,height,license,created)"
                " VALUES(?,?,?,?,?,?,?,1,?,?,?,?) ON CONFLICT(id) DO UPDATE SET file=excluded.file, "
                "thumb=excluded.thumb, kind=excluded.kind, width=excluded.width, height=excluded.height, "
                "license=excluded.license, builtin=1",
                (background_id, name_en, name_fa, category, self._to_db_path(file), self._to_db_path(thumb_file), kind,
                 *size, license, time.time()))
        return self.get_background(background_id)

    def update_background(self, background_id: str, **fields) -> dict:
        """Fields: name, category, favorite, scale, x, y, blur, license."""
        allowed = {"name", "category", "favorite", "scale", "x", "y", "blur", "license"}
        if "name" in fields:
            if not str(fields["name"]).strip():
                raise StoreError("err_empty_name")
            fields["name"] = str(fields["name"]).strip()
        try:
            values = _columns(fields, allowed, {})
            if "name" in values:
                values["name_fa"] = None                    # the user's own name replaces both languages
            self._update("backgrounds", background_id, values)
        except sqlite3.IntegrityError as exc:
            raise StoreError("err_not_found", str(exc)) from exc
        return self.get_background(background_id)

    def remove_background(self, background_id: str) -> None:
        """Deletes our copy, never the file the user imported it from. Built-in pictures cannot be removed."""
        item = self.get_background(background_id)
        if item["builtin"]:
            raise StoreError("err_builtin")
        folder = self.root / "backgrounds"
        with self._write() as db:
            db.execute("DELETE FROM backgrounds WHERE id=?", (background_id,))
        for file in (item["file"], item["thumb"]):
            if file and _inside(Path(file), folder):
                try:
                    Path(file).unlink(missing_ok=True)
                except OSError:                              # still open in a preview; an orphan file does no harm
                    pass

    # --- jobs ------------------------------------------------------------------------------------------------------
    _JOB_JSON = {"params": "params_json", "result": "result_json"}

    def _job(self, row: sqlite3.Row) -> dict:
        d = dict(row)
        for key, column in self._JOB_JSON.items():
            d[key] = json.loads(d.pop(column))
        return d

    def add_job(self, project: str | None, kind: str, params: dict | None = None, first: bool = False) -> dict:
        """first=True: before all waiting jobs (the second half of a job that is running now)."""
        job_id, created = new_id(), time.time()
        with self._write():
            if first:
                waiting = self.list_jobs(("queued",))
                created = min([created, *(j["created"] - 0.001 for j in waiting)])
            self._insert("jobs", {"id": job_id, "project": project, "kind": kind, "created": created,
                                  "params_json": json.dumps(params or {}, ensure_ascii=False)})
        return self.get_job(job_id)

    def get_job(self, job_id: str) -> dict:
        row = self._row("SELECT * FROM jobs WHERE id=?", (job_id,))
        if row is None:
            raise StoreError("err_not_found", f"job {job_id}")
        return self._job(row)

    def list_jobs(self, statuses: Iterable[str] = ("queued", "running", "paused")) -> list[dict]:
        statuses = tuple(statuses)
        return [self._job(r) for r in self._rows(
            f"SELECT * FROM jobs WHERE status IN ({','.join('?' * len(statuses))}) ORDER BY created, rowid", statuses)]

    def next_job(self) -> dict | None:
        """Take the oldest waiting job and mark it running, in one step."""
        with self._write() as db:
            row = db.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY created, rowid LIMIT 1").fetchone()
            if row is None:
                return None
            db.execute("UPDATE jobs SET status='running', started=? WHERE id=?", (time.time(), row["id"]))
        return self.get_job(row["id"])

    def update_job(self, job_id: str, **fields) -> dict:
        """Fields: status, progress, error, params, result. started and finished follow the status."""
        values = _columns(fields, {"status", "progress", "error"}, self._JOB_JSON)
        status = fields.get("status")
        if status == "running":
            values["started"] = time.time()
        elif status in ("done", "failed", "cancelled"):
            values["finished"] = time.time()
        self._update("jobs", job_id, values)
        return self.get_job(job_id)

    def requeue_interrupted_jobs(self) -> int:
        """Call once at start-up, before a worker runs: jobs that were running when the app died wait again."""
        with self._write() as db:
            return db.execute("UPDATE jobs SET status='queued' WHERE status IN ('running','paused')").rowcount

    def move_job(self, job_id: str, steps: int) -> bool:
        """Change places with the waiting job before (-1) or behind (+1) it."""
        with self._write() as db:
            waiting = self.list_jobs(("queued",))
            i = next((k for k, j in enumerate(waiting) if j["id"] == job_id), None)
            if i is None or not steps or not 0 <= i + steps < len(waiting):
                return False
            waiting.insert(i + steps, waiting.pop(i))
            start = min(j["created"] for j in waiting)
            for k, j in enumerate(waiting):                                   # clear steps: two jobs may have been added in the same moment
                db.execute("UPDATE jobs SET created=? WHERE id=?", (start + k * 1e-3, j["id"]))
        return True

    def remove_job(self, job_id: str) -> None:
        with self._write() as db:
            db.execute("DELETE FROM jobs WHERE id=? AND status!='running'", (job_id,))

    # --- quality issues --------------------------------------------------------------------------------------------
    def replace_issues(self, project_id: str, issues: Iterable[dict], keep_ignored: bool = True) -> list[dict]:
        """issues: {frame, end_frame, kind, severity, measured:{...}}. An issue the user ignored stays ignored."""
        with self._write() as db:
            ignored = {(r["kind"], r["frame"], r["end_frame"]) for r in db.execute(
                "SELECT kind, frame, end_frame FROM issues WHERE project=? AND status='ignored'", (project_id,))}
            db.execute("DELETE FROM issues WHERE project=?", (project_id,))
            for i in issues:
                key = (i["kind"], int(i["frame"]), int(i.get("end_frame", i["frame"])))
                status = "ignored" if keep_ignored and key in ignored else i.get("status", "open")
                db.execute("INSERT INTO issues(project,frame,end_frame,kind,severity,measured_json,status,created) "
                           "VALUES(?,?,?,?,?,?,?,?)",
                           (project_id, key[1], key[2], key[0], i["severity"],
                            json.dumps(i.get("measured", {}), ensure_ascii=False), status, time.time()))
        return self.list_issues(project_id)

    def list_issues(self, project_id: str) -> list[dict]:
        rows = self._rows("SELECT * FROM issues WHERE project=? ORDER BY frame, id", (project_id,))
        return [{**{k: r[k] for k in r.keys() if k != "measured_json"}, "measured": json.loads(r["measured_json"])}
                for r in rows]

    def set_issue_status(self, issue_id: int, status: str) -> None:
        if status not in ("open", "fixed", "ignored"):
            raise ValueError(status)
        self._update("issues", issue_id, {"status": status})

    # --- corrections -----------------------------------------------------------------------------------------------
    def add_correction(self, project_id: str, frame: int, end_frame: int, mode: str, data: dict | list) -> dict:
        row_id = self._insert("corrections", {
            "project": project_id, "frame": frame, "end_frame": end_frame, "mode": mode,
            "data_json": json.dumps(data, ensure_ascii=False), "created": time.time()})
        return next(c for c in self.list_corrections(project_id) if c["id"] == row_id)

    def list_corrections(self, project_id: str) -> list[dict]:
        rows = self._rows("SELECT * FROM corrections WHERE project=? ORDER BY id", (project_id,))
        return [{**{k: r[k] for k in r.keys() if k != "data_json"}, "data": json.loads(r["data_json"])} for r in rows]

    def remove_correction(self, correction_id: int) -> None:
        with self._write() as db:
            db.execute("DELETE FROM corrections WHERE id=?", (correction_id,))

    # --- exports ---------------------------------------------------------------------------------------------------
    _EXPORT = {"path", "thumb", "size", "width", "height", "fps", "codec", "duration", "verified"}
    _EXPORT_JSON = {"options": "options_json", "checks": "checks_json"}

    def _export(self, row: sqlite3.Row) -> dict:
        d = dict(row)
        for key, column in self._EXPORT_JSON.items():
            d[key] = json.loads(d.pop(column))
        d["thumb"], d["verified"] = self._from_db_path(d["thumb"]), bool(d["verified"])
        d["exists"] = Path(d["path"]).is_file()
        return d

    def add_export(self, project_id: str, path: str | Path, **fields) -> dict:
        export_id, name = new_id(), self.get_project(project_id)["name"]
        values = _columns({"path": path, **fields}, self._EXPORT, self._EXPORT_JSON)
        if values.get("thumb"):
            values["thumb"] = self._to_db_path(values["thumb"])
        self._insert("exports", {"id": export_id, "project": project_id, "project_name": name,
                                 "created": time.time(), **values})
        return self.get_export(export_id)

    def get_export(self, export_id: str) -> dict:
        row = self._row("SELECT * FROM exports WHERE id=?", (export_id,))
        if row is None:
            raise StoreError("err_not_found", f"export {export_id}")
        return self._export(row)

    def list_exports(self) -> list[dict]:
        return [self._export(r) for r in self._rows("SELECT * FROM exports ORDER BY created DESC, rowid DESC")]

    def update_export(self, export_id: str, **fields) -> dict:
        self._update("exports", export_id, _columns(fields, self._EXPORT, self._EXPORT_JSON))
        return self.get_export(export_id)

    def remove_export(self, export_id: str) -> None:
        """Removes the list entry only. The finished video file stays on the disk."""
        with self._write() as db:
            db.execute("DELETE FROM exports WHERE id=?", (export_id,))

    # --- usage ledger (rules live in providers/budget.py) ----------------------------------------------------------
    _USAGE_JSON = {"request": "request_json", "detail": "detail_json"}
    _USAGE = {"month", "provider", "engine", "kind", "project", "idem_key", "state", "paid", "estimate_usd",
              "actual_usd", "cost_note", "token_hash", "request_id", "error"}

    def _usage(self, row: sqlite3.Row) -> dict:
        d = dict(row)
        for key, column in self._USAGE_JSON.items():
            d[key] = json.loads(d.pop(column))
        d["paid"] = bool(d["paid"])
        return d

    def add_usage(self, **fields) -> dict:
        now = time.time()
        values = {"created": now, "updated": now, "month": time.strftime("%Y-%m", time.localtime(now)),
                  **_columns(fields, self._USAGE, self._USAGE_JSON)}
        return self.get_usage(self._insert("usage", values))

    def get_usage(self, usage_id: int) -> dict:
        row = self._row("SELECT * FROM usage WHERE id=?", (usage_id,))
        if row is None:
            raise StoreError("err_not_found", f"usage {usage_id}")
        return self._usage(row)

    def list_usage(self, month: str | None = None, states: Iterable[str] = (), idem_key: str | None = None,
                   limit: int = 500) -> list[dict]:
        where, args, states = [], [], tuple(states)
        if month:
            where.append("month=?")
            args.append(month)
        if states:
            where.append(f"state IN ({','.join('?' * len(states))})")
            args += states
        if idem_key:
            where.append("idem_key=?")
            args.append(idem_key)
        sql = "SELECT * FROM usage" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?"
        return [self._usage(r) for r in self._rows(sql, (*args, limit))]

    def update_usage(self, usage_id: int, expect_state: str | None = None, **fields) -> bool:
        """With expect_state the change happens only when the row still has that state (True = changed)."""
        values = {**_columns(fields, self._USAGE, self._USAGE_JSON), "updated": time.time()}
        sets = ",".join(f"{k}=?" for k in values)
        sql, args = f"UPDATE usage SET {sets} WHERE id=?", [*values.values(), usage_id]
        if expect_state:
            sql += " AND state=?"
            args.append(expect_state)
        with self._write() as db:
            return db.execute(sql, args).rowcount == 1

    def delete_quote(self, usage_id: int) -> None:
        """Only a price question that nobody approved can disappear from the ledger."""
        with self._write() as db:
            db.execute("DELETE FROM usage WHERE id=? AND state='quoted'", (usage_id,))

    def drop_old_quotes(self, older_than_s: float) -> None:
        with self._write() as db:
            db.execute("DELETE FROM usage WHERE state='quoted' AND created<?", (time.time() - older_than_s,))

    # --- settings --------------------------------------------------------------------------------------------------
    def get_setting(self, key: str, default=None):
        row = self._row("SELECT value FROM settings WHERE key=?", (key,))
        return default if row is None else json.loads(row["value"])

    def set_setting(self, key: str, value) -> None:
        with self._write() as db:
            db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (key, json.dumps(value, ensure_ascii=False)))

    def all_settings(self) -> dict:
        return {r["key"]: json.loads(r["value"]) for r in self._rows("SELECT key, value FROM settings")}


# --- pictures ---------------------------------------------------------------------------------------------------------
def read_picture(path: str | Path, kind: str) -> tuple[tuple[int, int], bytes]:
    """((width, height), preview JPEG). OpenCV cannot open Persian file names itself, hence imdecode/imencode."""
    path = Path(path)
    if kind == "image":
        try:
            picture = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
        except (cv2.error, OSError):
            picture = None
        if picture is None:
            raise StoreError("err_picture_unreadable", name=path.name)
        size = (picture.shape[1], picture.shape[0])
    else:
        picture, size = _video_frame(path)
    scale = min(1.0, THUMB_WIDTH / size[0])
    small = cv2.resize(picture, (max(1, round(size[0] * scale)), max(1, round(size[1] * scale))),
                       interpolation=cv2.INTER_AREA)
    ok, data = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise StoreError("err_picture_unreadable", name=path.name)
    return size, data.tobytes()


def _video_frame(path: Path) -> tuple[np.ndarray, tuple[int, int]]:
    from ..media.probe import probe
    from ..media.video_io import color_filter
    try:
        info = probe(path)
    except (ValueError, KeyError) as exc:
        raise StoreError("err_picture_unreadable", str(exc), name=path.name) from exc
    width = min(THUMB_WIDTH, info.width) // 2 * 2 or 2
    height = max(2, round(info.height * width / info.width / 2) * 2)
    start = min(1.0, info.duration / 4)
    run = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-threads", "2", "-ss", f"{start:.3f}", "-i", str(path), "-map", "0:v:0",
         "-vf", color_filter(info, width, height), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        capture_output=True, creationflags=NO_WINDOW)
    if run.returncode != 0 or len(run.stdout) != width * height * 3:
        raise StoreError("err_picture_unreadable", run.stderr.decode("utf-8", "replace")[-300:], name=path.name)
    return np.frombuffer(run.stdout, np.uint8).reshape(height, width, 3), (info.width, info.height)
