"""Start of the program: the window by default, or one of the helper processes."""
import logging
import os
import sys


def use_own_ffmpeg() -> None:
    """The installed program brings its own FFmpeg, so it never depends on what is on the computer."""
    if getattr(sys, "frozen", False):
        folder = os.path.join(os.path.dirname(sys.executable), "ffmpeg")
        os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")


def leave(code: int) -> None:
    """The end of a helper program. Everything is written and closed by now. An ordinary exit still waits for the drivers of
    camera and graphics card, sometimes for ever; the system takes the memory back in any case."""
    logging.shutdown()
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.TerminateProcess(ctypes.c_void_p(k.GetCurrentProcess()), code)
    os._exit(code)


def main() -> int:
    use_own_ffmpeg()
    args = sys.argv[1:]
    if args[:1] == ["--worker"]:
        from printivo_studio.core.worker import main as worker
        code = worker(args[1])
        leave(code)
    if args[:1] == ["--still"]:
        from printivo_studio.core.still import main as still
        code = still(args[1])
        leave(code)
    if args[:1] == ["--live"]:
        from printivo_studio.live.session import main as live
        code = live(args[1], args[2])
        leave(code)
    if args[:1] == ["--selfcheck"]:
        from printivo_studio.ui.selfcheck import main as check
        return check(*args[1:3])
    from printivo_studio.ui.quick import quick_process
    quick_process()                                   # first of all: loading the window is what a busy computer slows down most
    from printivo_studio.ui.app import main as window
    code = window(args)
    leave(code)


if __name__ == "__main__":
    sys.exit(main())
