"""pyopencl keeps a folder of built programs with a lock file. A helper that is ended while it builds leaves the lock behind, and from then
on every job waits a minute and draws without the graphics card. So the folder must be switched off before pyopencl is loaded."""
import subprocess
import sys

import pytest

pytest.importorskip("pyopencl")


@pytest.mark.parametrize("module", ["pipeline.render_cl", "engines.smooth_cl", "live.blend"])
def test_no_cache_folder(module):
    code = f"import printivo_studio.{module}, printivo_studio.pipeline.render_cl, pyopencl; print(pyopencl._PYOPENCL_NO_CACHE)"
    if module == "engines.smooth_cl":                         # loads it itself, through pick_device
        code = f"import printivo_studio.{module}; from printivo_studio.pipeline.render_cl import pick_device; pick_device(); import pyopencl; print(pyopencl._PYOPENCL_NO_CACHE)"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60).stdout.strip() == "True"
