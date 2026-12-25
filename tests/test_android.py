"""Films as Android phones save them. The program says "Android or iPhone", so both must be read with the right size, side up, time, colour and sound.
The clips are made with FFmpeg in the formats of these phones; they are not recordings of a real one."""
import subprocess

import numpy as np
import pytest

from printivo_studio.media.probe import NO_WINDOW, probe
from printivo_studio.media.video_io import conformed_count, read_frames

COLOURS = [("0xC03030", (192, 48, 48)), ("0x30A040", (48, 160, 64)), ("0x3050C0", (48, 80, 192)), ("0x808080", (128, 128, 128))]
LEFT_TO_RIGHT = "".join(f"color={c}:s=160x360:r=30:d=2[c{i}];" for i, (c, _) in enumerate(COLOURS)) + "[c0][c1][c2][c3]hstack=4,format=gbrp"
UNEVEN = "setpts='(N+0.3*sin(N*1.7))/30/TB'"                                                    # phones do not keep an even frame rate
KINDS = {
    "h264_709": ("scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv", ["-c:v", "libx264"]),
    "h264_601_full": ("scale=out_color_matrix=bt601:out_range=pc,format=yuvj420p,setparams=color_primaries=bt470bg:color_trc=smpte170m:colorspace=bt470bg:range=pc", ["-c:v", "libx264"]),
    "hevc_709": ("scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv", ["-c:v", "libx265", "-tag:v", "hvc1", "-x265-params", "log-level=error"]),
    "hevc_hdr10": ("libplacebo=colorspace=bt2020nc:color_primaries=bt2020:color_trc=smpte2084:range=tv:format=yuv420p10le", ["-c:v", "libx265", "-tag:v", "hvc1", "-x265-params", "log-level=error"]),
}


def film(folder, kind, upright):
    colour, codec = KINDS[kind]
    file = folder / "20261224_120000.mp4"
    run = lambda *a: subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True, creationflags=NO_WINDOW)
    run("-f", "lavfi", "-i", LEFT_TO_RIGHT + f",{UNEVEN},{colour}", "-f", "lavfi", "-i", "sine=f=440:r=48000:d=2", "-fps_mode", "passthrough", "-enc_time_base", "1/90000",
        "-video_track_timescale", "90000", *codec, "-preset", "ultrafast", "-crf", "12", "-c:a", "aac", "-ac", "2", str(file))
    if upright:                                                                                 # held upright: the picture lies on its side in the file, with a mark
        run("-display_rotation", "-90", "-i", str(file), "-c", "copy", str(folder / "upright.mp4"))
        file = folder / "upright.mp4"
    return probe(file)


@pytest.mark.parametrize("upright", [False, True])
@pytest.mark.parametrize("kind", KINDS)
def test_film_of_an_android_phone(tmp_path, kind, upright):
    info = film(tmp_path, kind, upright)
    assert (info.width, info.height) == ((360, 640) if upright else (640, 360)) and info.is_hdr == (kind == "hevc_hdr10")
    assert info.nominal_fps == 30 and abs(info.duration - 2) < 0.1 and info.audio_codec == "aac"
    frames = list(read_frames(info, info.width, info.height))
    assert abs(len(frames) - conformed_count(info)) <= 2
    for i, (_, wanted) in enumerate(COLOURS):
        at = 80 + 160 * i
        got = frames[30][at - 20:at + 20, 160:200] if upright else frames[30][160:200, at - 20:at + 20]
        off = np.abs(got.reshape(-1, 3).mean(0) - wanted).max()
        assert off < (30 if info.is_hdr else 5), (kind, i, got.reshape(-1, 3).mean(0).round(), wanted)
