"""Encode the silent README loop from the continuous 60 fps version."""

import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import Image


def loop(src, dst):
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [
            ff,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(src),
            "-an",
            "-vf",
            "fps=20,scale=704:396:flags=lanczos:in_color_matrix=bt709:out_color_matrix=bt601,format=yuv420p",
            "-c:v",
            "libwebp_anim",
            "-quality",
            "33",
            "-compression_level",
            "4",
            "-loop",
            "0",
            str(dst),
        ],
        check=True,
    )
    with Image.open(dst) as im:
        assert im.is_animated and im.info["loop"] == 0 and im.n_frames == 360
        ms = 0
        for i in range(im.n_frames):
            im.seek(i)
            im.load()
            ms += im.info["duration"]
        print(dst, im.size, im.n_frames, ms, "ms", dst.stat().st_size, "bytes")
        if ms != 18000:
            raise RuntimeError("Unexpected duration")


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[1] / "examples"
    loop(folder / "CityGlow-Tunxi.mp4", folder / "CityGlow-Tunxi.webp")
