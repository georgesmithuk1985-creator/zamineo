"""Library and folders, with real files in a temporary folder (PRINTIVO_HOME), never the owner's library."""
import gc
import json
import os
import sqlite3
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from printivo_studio.core import paths, store as store_module
from printivo_studio.core.store import Store, StoreError


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("PRINTIVO_HOME", str(tmp_path / "home"))
    s = Store()
    yield s
    s.close()


@pytest.fixture
def picture(tmp_path):
    import cv2
    file = tmp_path / "استودیو من.png"                       # Persian names must work
    file.write_bytes(cv2.imencode(".png", np.full((90, 160, 3), 77, np.uint8))[1].tobytes())
    return file


def key_of(info) -> str:
    return info.value.key


def test_folders_and_settings_file(store, tmp_path, monkeypatch):
    root = tmp_path / "home" / "data"
    assert paths.data_root() == root and store.path == root / "library.db"
    assert {"projects", "backgrounds", "exports", "logs"} <= {p.name for p in root.iterdir()}
    assert paths.get_config("data_root") == str(root)         # the first choice is written down
    other = paths.set_data_root(tmp_path / "other")
    assert paths.data_root() == other
    paths.config_path().write_text("{broken", "utf-8")
    assert paths.load_config() == {} and (paths.config_dir() / "config.damaged.json").exists()
    monkeypatch.setenv("PRINTIVO_MODELS", str(tmp_path / "m"))
    assert paths.models_dir() == tmp_path / "m"
    for bad in ("../x", "a/b", "", "a" * 65, "C:"):
        with pytest.raises(ValueError):
            paths.project_dir(bad)


def test_project_life_and_safe_delete(store, tmp_path):
    source = tmp_path / "IMG_1.MOV"
    source.write_bytes(b"original")
    p = store.create_project("Test", source, info={"frames": 60}, processing_height=1080)
    p = store.update_project(p["id"], look={"a": 1}, full_alpha=True, status="ready")
    assert (p["info"], p["look"], p["full_alpha"], p["processing_height"]) == ({"frames": 60}, {"a": 1}, True, 1080)
    folder = store.project_folder(p["id"])
    (folder / "x.bin").write_bytes(b"1")
    store.add_job(p["id"], "full")
    store.replace_issues(p["id"], [{"frame": 3, "end_frame": 5, "kind": "flicker", "severity": 0.5}])
    store.add_correction(p["id"], 1, 2, "add", [{"mode": "add"}])
    export = store.add_export(p["id"], tmp_path / "out.mp4", size=10, width=1, height=1, fps="30", codec="h264", duration=2.0)
    store.delete_project(p["id"])
    assert not folder.exists() and source.read_bytes() == b"original"
    assert store.list_projects() == [] and store.list_jobs() == [] and store.list_issues(p["id"]) == []
    assert store.get_export(export["id"])["project_name"] == "Test"           # the finished video stays in the list
    with pytest.raises(StoreError) as e:
        store.get_project(p["id"])
    assert key_of(e) == "err_not_found"


def test_delete_refuses_a_folder_that_points_elsewhere(store, tmp_path):
    p = store.create_project("Test", tmp_path / "a.mov")
    folder, outside = store.project_folder(p["id"]), tmp_path / "precious"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    for item in folder.iterdir():
        item.rmdir()
    folder.rmdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(folder), str(outside)], check=True, capture_output=True)
    with pytest.raises(StoreError) as e:
        store.delete_project(p["id"])
    assert key_of(e) == "err_unsafe_delete" and (outside / "keep.txt").exists()
    os.rmdir(folder)                                          # removes the junction only


def test_delete_refuses_when_the_source_is_inside(store):
    p = store.create_project("Test", "x.mov")
    inside = store.project_folder(p["id"]) / "source.mov"
    inside.write_bytes(b"video")
    store.update_project(p["id"], source_path=str(inside))
    with pytest.raises(StoreError) as e:
        store.delete_project(p["id"])
    assert key_of(e) == "err_unsafe_delete" and inside.exists()


def test_backgrounds(store, picture, tmp_path):
    before = picture.read_bytes()
    b = store.import_background(picture, name="My room")
    assert (b["width"], b["height"], b["kind"], b["category"]) == (160, 90, "image", "my")
    assert Path(b["file"]).parent == store.root / "backgrounds" and Path(b["thumb"]).stat().st_size > 100
    assert store.update_background(b["id"], favorite=True, blur=0.4)["favorite"] is True
    assert [x["id"] for x in store.list_backgrounds(favorites=True)] == [b["id"]]
    p = store.create_project("Test", "x.mov", background_id=b["id"])
    store.remove_background(b["id"])
    assert not Path(b["file"]).exists() and picture.read_bytes() == before     # only our copy is gone
    assert store.get_project(p["id"])["background_id"] is None
    for bad, key in ((tmp_path / "a.txt", "err_background_type"), (tmp_path / "no.png", "err_file_missing")):
        with pytest.raises(StoreError) as e:
            store.import_background(bad)
        assert key_of(e) == key
    fake = tmp_path / "fake.jpg"
    fake.write_bytes(b"not a picture")
    with pytest.raises(StoreError) as e:
        store.import_background(fake)
    assert key_of(e) == "err_picture_unreadable" and not list((store.root / "backgrounds").iterdir())


def test_video_background_and_builtin(store, picture, tmp_path):
    clip = tmp_path / "loop.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=10:d=1", "-pix_fmt", "yuv420p", str(clip)], check=True)
    assert store.import_background(clip)["kind"] == "video"
    args = ("builtin1", picture, "white_blue", "Blue", "آبی", "CC0")
    store.register_builtin_background(*args)
    store.update_background("builtin1", favorite=True)
    b = store.register_builtin_background(*args)              # second start of the app
    assert b["builtin"] and b["favorite"] and b["file"] == str(picture)
    with pytest.raises(StoreError) as e:
        store.remove_background("builtin1")
    assert key_of(e) == "err_builtin" and picture.exists()


def test_categories(store, picture):
    assert [c["id"] for c in store.list_categories("en")][:2] == ["black_orange", "white_blue"]
    mine = store.add_category("  Garage ")
    b = store.import_background(picture, mine["id"])
    store.rename_category(mine["id"], "Workshop")
    row = next(c for c in store.list_categories("fa") if c["id"] == mine["id"])
    assert row["name"] == "Workshop" and row["count"] == 1
    for call, key in ((lambda: store.add_category("workshop"), "err_category_exists"), (lambda: store.add_category(" "), "err_empty_name"),
                      (lambda: store.remove_category("my"), "err_builtin")):
        with pytest.raises(StoreError) as e:
            call()
        assert key_of(e) == key
    store.remove_category(mine["id"])
    assert store.get_background(b["id"])["category"] == "my"


def test_job_queue_order_restart_and_priority(store):
    p = store.create_project("Test", "x.mov")["id"]
    a, b = store.add_job(p, "preview", {"start": 3}), store.add_job(p, "full")
    c = store.add_job(p, "preview", {"alpha_ready": True}, first=True)
    assert store.next_job()["id"] == c["id"]
    job = store.next_job()
    assert job["id"] == a["id"] and job["status"] == "running" and job["params"] == {"start": 3}
    store.remove_job(a["id"])                                 # a running job cannot disappear from the queue
    assert store.get_job(a["id"])
    store.update_job(c["id"], status="done")
    assert store.requeue_interrupted_jobs() == 1 and store.next_job()["id"] == a["id"]
    store.update_job(a["id"], status="failed", error="x")
    assert [j["id"] for j in store.list_jobs()] == [b["id"]]


def test_issues_keep_the_users_decision(store):
    p = store.create_project("Test", "x.mov")["id"]
    issue = {"frame": 3, "end_frame": 5, "kind": "flicker", "severity": 0.5, "metric": "f", "value": 2.0}
    first = store.replace_issues(p, [issue, {**issue, "frame": 50, "end_frame": 60}])
    store.set_issue_status(first[0]["id"], "ignored")
    again = store.replace_issues(p, [issue, {**issue, "frame": 50, "end_frame": 60}])
    assert [i["status"] for i in again] == ["ignored", "open"]


def test_two_programs_and_pool_threads(store):
    """The worker process and Qt's short-lived threads use the same file; connections of dead threads are closed."""
    code = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom printivo_studio.core.store import Store\ns = Store()\n"
            "for i in range(20): s.set_setting(f'child{i}', i)")
    child = subprocess.Popen([sys.executable, "-c", code, str(Path(paths.__file__).resolve().parents[2])])
    threads = [threading.Thread(target=store.set_setting, args=(f"t{i}", {"v": i})) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert child.wait(60) == 0
    settings = store.all_settings()
    assert all(settings[f"t{i}"] == {"v": i} and settings[f"child{i}"] == i for i in range(20))
    gc.collect()
    assert len(store._all) == 1


def test_transaction_rolls_back(store):
    with pytest.raises(RuntimeError):
        with store.transaction():
            store.set_setting("a", 1)
            store.create_project("x", "x.mov")
            raise RuntimeError
    assert store.get_setting("a") is None and store.list_projects() == []


def test_newer_and_damaged_library(tmp_path):
    file = tmp_path / "library.db"
    Store(file).close()
    db = sqlite3.connect(file)
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(store_module.MIGRATIONS)
    db.execute("PRAGMA user_version=99")
    db.commit()
    db.close()
    with pytest.raises(StoreError) as e:
        Store(file)
    assert key_of(e) == "err_library_newer"
    broken = tmp_path / "broken.db"
    broken.write_bytes(b"this is no database" * 100)
    with pytest.raises(StoreError) as e:
        Store(broken)
    assert key_of(e) == "err_library_damaged" and broken.read_bytes().startswith(b"this is no")


def test_library_can_move_with_its_folder(tmp_path, picture):
    """File paths inside the data folder are stored relative to it."""
    s = Store(tmp_path / "one" / "library.db")
    b = s.import_background(picture)
    s.close()
    os.rename(tmp_path / "one", tmp_path / "two")
    s = Store(tmp_path / "two" / "library.db")
    assert Path(s.get_background(b["id"])["file"]).is_file()
    s.close()
