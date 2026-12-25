"""The queue at its edges: pause at the last picture, camera switched on, window closed at the last step, project deleted while its job waits."""
import pytest
from test_cloud_bridge import env  # noqa: F401
from test_providers import clip  # noqa: F401

from printivo_studio.core.store import Store
from printivo_studio.media.probe import probe
from printivo_studio.ui import live as live_module
from printivo_studio.ui.controller import Controller


@pytest.fixture
def two(env, clip):  # noqa: F811
    """A window with two projects whose jobs wait; `said` collects what the runner is asked to do."""
    c = env().c
    c.said, runner = [], c.runner

    def start(job, data, folder):
        runner.job_id, runner.proc, runner.outcome = job, object(), ""
        c.said.append("start")
    runner.start, runner.command = start, c.said.append
    c.ids = [c.store.create_project(n, clip, info=Controller._facts(probe(clip)), background_id=c._v["backgrounds"][0]["id"])["id"] for n in ("one", "two")]
    c.jobs = [c.store.add_job(p, "full")["id"] for p in c.ids]
    yield c
    runner.proc = None


def finish(c, how="done"):
    job, c.runner.proc = c.runner.job_id, None
    c.runner.ended.emit(job, how)


@pytest.mark.parametrize("pause,again,held", [(False, False, False), (True, False, True), (True, True, False)])
def test_a_late_pause_holds_the_queue(two, pause, again, held):
    c = two
    c._next_job()
    if pause:
        c.pauseJob()
        assert c._v["job"]["pausing"]
    if again:
        c.resumeJob()
    finish(c)                                                                    # it was at its last picture and simply finishes
    assert c.runner.job_id == c.jobs[1] and c.said[-1] == ("pause" if held else "start")
    assert bool(c._v["job"].get("pausing")) is held


def test_a_late_pause_of_the_last_job_is_forgotten(two):
    c = two
    c.store.remove_job(c.jobs[1])
    c._next_job()
    c.pauseJob()
    finish(c)
    c.store.add_job(c.ids[1], "full")                                            # started minutes later
    c._next_job()
    assert c.said[-1] == "start" and not c._v["job"].get("pausing")


def test_a_job_started_beside_the_camera_begins_when_the_camera_is_off(two, monkeypatch):
    c = two
    monkeypatch.setattr(live_module.LiveBridge, "active", property(lambda self: True))
    c._next_job()
    assert c.said == [] and [j["status"] for j in c.store.list_jobs()] == ["queued", "queued"]
    monkeypatch.setattr(live_module.LiveBridge, "active", property(lambda self: False))
    c._next_job()
    assert c.said == ["start"] and c.runner.job_id == c.jobs[0]


@pytest.mark.parametrize("ended,stop,status", [("done", False, "done"), ("cancelled", True, "cancelled"), ("cancelled", False, "queued"), ("", False, "queued"), ("", True, "cancelled")])
def test_closing_the_window_remembers_how_the_job_ended(two, ended, stop, status):
    c = two
    c._next_job()
    if stop:
        c.cancelJob()
    c.runner.stop_now = lambda: ended
    c.shutdown()
    c.runner.proc = None
    again = Store()
    assert again.get_job(c.jobs[0])["status"] == status
    again.close()


def test_a_deleted_project_does_not_begin(two):
    c = two
    c._next_job()
    c.deleteProject(c.ids[1])
    assert [j["id"] for j in c.store.list_jobs()] == [c.jobs[0]] and len(c._v["queue"]) == 1
    finish(c)
    assert c.said == ["start"]
