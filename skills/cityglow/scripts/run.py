"""CityGlow bootstrap. Use the active compatible Python or an isolated uv environment."""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEEDED = (
    "osmnx",
    "osmium",
    "pyogrio",
    "pyarrow",
    "geopandas",
    "rasterio",
    "cv2",
    "numpy",
    "PIL",
    "scipy",
    "pyproj",
    "requests",
    "shapely",
)


def main(args):
    missing = [x for x in NEEDED if importlib.util.find_spec(x) is None]
    native = sys.version_info[:2] == (3, 12) and not missing
    uv = shutil.which("uv")
    if args == ["--doctor"]:
        print("Python", sys.version.split()[0], "·", sys.executable)
        print("uv", uv or "unavailable")
        print("C++17 compiler", shutil.which("g++") or "not found (use --basic)")
        print("Missing in current environment", ", ".join(missing) or "none")
        print(
            "Runner",
            "active Python 3.12"
            if native
            else "isolated uv (requires packages in cache or network)"
            if uv
            else "install Python 3.12 and requirements.txt",
        )
        return int(not native and not uv)
    if native:
        cmd = [sys.executable]
    elif uv:
        cmd = [
            uv,
            "run",
            "--no-project",
            "--python",
            "3.12",
            "--with-requirements",
            str(HERE / "requirements.txt"),
        ]
        # In offline mode uv must not fetch a missing interpreter or dependency.
        if "--offline" in args:
            cmd += ["--offline"]
        cmd += ["python"]
    else:
        sys.exit(
            "Use Python 3.12 with pip install -r scripts/requirements.txt or install uv, then retry."
        )
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    mode = "render.py"
    if args[:1] == ["search"]:
        mode = "basemap.py"
        args = args[1:]
    return subprocess.call([*cmd, str(HERE / mode), *args], env=env)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main(sys.argv[1:]))
