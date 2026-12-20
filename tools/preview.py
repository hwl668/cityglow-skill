"""Export the full-HD README animation and its legacy WebP fallback."""

import subprocess
from pathlib import Path

import imageio_ffmpeg
from PIL import Image


def check(dst, size, fps):
    with Image.open(dst) as im:
        if im.size != size or not im.is_animated or im.n_frames != 18 * fps:
            raise ValueError(f"Unexpected dimensions or frame count in {dst}")
        if im.format == "WEBP" and im.info.get("loop") != 0:
            raise ValueError(f"Expected an infinite loop in {dst}")
        # AVIF rounds presentation timestamps and durations independently.
        # Check each frame against its own time instead of summing 33 ms.
        for i in range(im.n_frames):
            im.seek(i)
            im.load()
            end = im.info["timestamp"] + im.info["duration"]
            if abs(end - (i + 1) * 1000 / fps) > 1:
                raise ValueError(f"Invalid frame timing in {dst} at frame {i}")
        print(dst, im.size, im.n_frames, end, "ms", dst.stat().st_size, "bytes")


def loop(src, dst):
    if dst.suffix == ".avif":
        size, fps = (1920, 1080), 30
        # Preserve the original BT.709 planes and sample every second frame.
        options = [
            "-vf", "fps=30:round=up",
            "-c:v", "libaom-av1", "-cpu-used", "6", "-row-mt", "1",
            "-threads", "12", "-tiles", "2x2", "-crf", "24", "-b:v", "0",
            "-g", "120", "-pix_fmt", "yuv420p", "-colorspace", "bt709",
            "-color_primaries", "bt709", "-color_trc", "bt709",
            "-movie_timescale", "30000",
        ]
    elif dst.suffix == ".webp":
        size, fps = (704, 396), 20
        options = [
            "-vf",
            "fps=20,scale=704:396:flags=lanczos:in_color_matrix=bt709:out_color_matrix=bt601,format=yuv420p",
            "-c:v", "libwebp_anim", "-quality", "33", "-compression_level", "4",
        ]
    else:
        raise ValueError(f"Unsupported preview format: {dst.suffix}")
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(src),
            "-an",
            *options,
            "-loop",
            "0",
            str(dst),
        ],
        check=True,
    )
    check(dst, size, fps)


if __name__ == "__main__":
    folder = Path(__file__).resolve().parents[1] / "examples"
    source = folder / "CityGlow-Tunxi.mp4"
    for extension in [".avif", ".webp"]:
        loop(source, source.with_suffix(extension))
