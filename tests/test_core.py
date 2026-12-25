"""Fast checks for the parts that do not need an AI model."""
import subprocess, sys
from fractions import Fraction
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from printivo_studio.media.probe import probe
from printivo_studio.media.video_io import VideoWriter, read_frames
from printivo_studio.pipeline.composite import Compositor, CompositeSettings, estimate_foreground
from printivo_studio.pipeline.metrics import reference_metrics, stability


def make_clip(path, extra=()):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=2", "-f", "lavfi",
                    "-i", "sine=440:d=2:r=48000", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", *extra, str(path)], check=True)


def test_roundtrip_keeps_frames_audio_and_source(tmp_path):
    src, out = tmp_path / "a.mp4", tmp_path / "b.mp4"
    make_clip(src)
    before = src.read_bytes()
    i = probe(src)
    with VideoWriter(out, i.width, i.height, i.nominal_fps, audio_from=i) as w:
        for f in read_frames(i, i.width, i.height):
            w.write(f)
    o = probe(out)
    assert w.frames == o.frame_count == 60
    assert o.audio_codec == "aac" and abs(o.duration - i.duration) < 0.04
    assert src.read_bytes() == before


def test_rotation_is_applied(tmp_path):
    src, rot = tmp_path / "a.mp4", tmp_path / "r.mp4"
    make_clip(src)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", str(src), "-c", "copy", str(rot)], check=True)
    i = probe(rot)
    assert (i.width, i.height) == (180, 320)
    assert next(read_frames(i, i.width, i.height, max_frames=1)).shape == (320, 180, 3)


def test_foreground_removes_old_background():
    # Soft edge as wide as real hair: about 4 % of the frame height.
    a = np.tile(np.clip((np.arange(400, dtype=np.float32) - 180) / 22, 0, 1), (540, 1))
    true = np.full((540, 400, 3), (.8, .2, .1), np.float32)
    img = true * a[..., None] + np.float32([.1, .9, .1]) * (1 - a[..., None])
    f = estimate_foreground(img, a)
    m = (a > .3) & (a < .95)
    assert np.abs(f - true)[m].mean() < .35 * np.abs(img - true)[m].mean()
    assert np.array_equal(f[a >= .999], img[a >= .999])


def test_opaque_presenter_is_untouched_without_grading():
    rng = np.random.default_rng(0)
    frame = rng.integers(0, 255, (90, 160, 3), np.uint8)
    c = Compositor(np.zeros((90, 160, 3), np.uint8), 160, 90, CompositeSettings(color_match=0, light_wrap=0))
    assert np.array_equal(c(frame, np.ones((90, 160), np.float32)), frame)


def test_metrics_zero_for_perfect_and_flicker_detected():
    a = np.zeros((6, 90, 160), np.uint8); a[:, 20:70, 40:120] = 255
    g = np.random.default_rng(1).integers(0, 255, (90, 160), np.uint8); gs = np.stack([g] * 6)
    assert reference_metrics(a, a)["MAD"] == 0
    b = a.copy(); b[::2, 20:70, 114:120] = 0
    assert stability(b, gs)["edge_flicker"] > stability(a, gs)["edge_flicker"] + 1
    assert reference_metrics(b, a)["dtSSD"] > 0


def test_nothing_changes_the_presenter_at_the_start():
    """Owner's rule: whatever changes how the presenter looks is off until it is switched on."""
    from printivo_studio.pipeline.renderer import Look
    look = Look()
    assert [getattr(look, k) for k in ("color_match", "relight", "exposure", "temperature", "shadow", "light_wrap", "edge_shift", "fg_x", "fg_y")] == [0] * 9
    assert look.fg_scale == 1


def test_computer_stays_awake_only_while_work_is_running():
    import ctypes
    from printivo_studio.core.flow import keep_awake
    state = lambda: ctypes.windll.kernel32.SetThreadExecutionState(0x80000000) & 1          # returns the state before the call
    assert keep_awake(True) and state() == 1
    assert keep_awake(True) and keep_awake(False) and state() == 0


def test_settings_and_projects_of_the_old_name_are_kept(tmp_path, monkeypatch):
    from printivo_studio.core import paths
    monkeypatch.delenv("PRINTIVO_HOME", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert paths.config_dir() == tmp_path / ".zamineo"                                                # a new computer
    (tmp_path / ".printivo-ai-studio").mkdir()
    assert paths.config_dir() == tmp_path / ".printivo-ai-studio"                                     # used before version 1.2
    (tmp_path / ".zamineo").mkdir()
    assert paths.config_dir() == tmp_path / ".zamineo"
    monkeypatch.setattr(paths, "OLD_DATA", "Old Data")
    assert paths.default_data_root() == tmp_path / "Documents" / "Zamineo Data"
    old = tmp_path / "Documents" / "Old Data"
    old.mkdir(parents=True)
    assert paths.default_data_root() == tmp_path / "Documents" / "Zamineo Data"                       # an empty folder is no library
    (old / "library.db").write_bytes(b"")
    assert paths.default_data_root() == old


def test_portable_program_keeps_everything_beside_itself_and_can_be_moved(tmp_path, monkeypatch):
    import shutil
    from printivo_studio.core import paths
    monkeypatch.delenv("PRINTIVO_HOME", raising=False)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    first = tmp_path / "پوشه اول"
    first.mkdir()
    monkeypatch.setattr(sys, "executable", str(first / "Zamineo.exe"))
    assert not paths.is_portable() and paths.config_dir().parent == Path.home()                       # the installed program is unchanged
    (first / "portable.txt").write_text("x", "utf-8")
    assert paths.ensure_data_folders() == first / "Data" and paths.library_path() == first / "Data" / "library.db"
    assert paths.config_path() == first / "Data" / "settings" / "config.json" and paths.get_config("data_root") == "Data"
    second = tmp_path / "second place"
    shutil.move(first, second)
    monkeypatch.setattr(sys, "executable", str(second / "Zamineo.exe"))
    assert paths.data_root() == second / "Data" and paths.data_root_available()
    other = paths.set_data_root(tmp_path / "big drive")                                               # a folder elsewhere stays an absolute path
    assert paths.data_root() == other == Path(paths.get_config("data_root"))
