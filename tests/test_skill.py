"""Local STAC, camera framing, source attribution and native detail regression checks."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import rasterio as rio
from basemap import rank, search
from cityglow.daylight import daylight
from cityglow.geo import Frame
from cityglow.net import digest
from cityglow.rasters import sentinel_url
from cityglow.review import crop_box
from PIL import Image
from shapely.geometry import box, mapping


def item(day, coverage, cloud):
    key = f"S2C_50RPT_202601{day:02d}_0_L2A"
    return {
        "id": key,
        "properties": {"datetime": f"2026-01-{day:02d}T03:20:00Z", "eo:cloud_cover": cloud},
        "geometry": mapping(box(0, 0, coverage, 1)),
        "assets": {"visual": {"href": sentinel_url(key), "gsd": 10}},
    }


class Workflow(unittest.TestCase):
    def test_coverage_before_cloud(self):
        ranked = rank(
            [item(5, 0.05, 0.001), item(15, 1, 0.2), item(10, 1, 1.2), item(20, 1, 33)],
            (0, 0, 1, 1),
            8,
        )
        self.assertEqual([i["date"][-2:] for i in ranked], ["15", "10", "05"])
        self.assertFalse(ranked[-1]["full_frame"])
        self.assertEqual(ranked[-1]["coverage_pct"], 5.0)

    def test_search_is_bounded_and_offline(self):
        f = Frame(29.71, 118.31, 1440, 960, 4.62, 0)
        with tempfile.TemporaryDirectory() as work, patch("basemap.requests.get") as get:
            d = Path(work)
            get.return_value.url = "https://earth-search.aws.element84.com/v1/search"
            get.return_value.json.return_value = {
                "features": [],
                "numberMatched": 0,
                "links": [{"rel": "next"}],
            }
            first = search(f, None, 8.0, 6, d, False)
            self.assertFalse(first["has_more"])
            self.assertEqual(first["examined"], 0)
            search(f, None, 8.0, 4, d, True)
            with self.assertRaises(FileNotFoundError):
                search(f, None, 14.0, 3, d, True)
            get.assert_called_once()

    def test_native_detail_edges(self):
        rgb = np.zeros((1080, 1920, 3), np.uint8)
        self.assertEqual(crop_box(rgb, {}, (1, 1)), (640, 360, 1920, 1080))
        self.assertEqual(crop_box(rgb, {}, (0, 0)), (0, 0, 1280, 720))

    def test_rgb_chip_is_lossless(self):
        with tempfile.TemporaryDirectory() as work:
            d = Path(work)
            frame = Frame(29.71, 118.31, 128, 128, 0.64, 0)
            data = np.random.default_rng(2).integers(1, 255, (3, 128, 128), np.uint8)
            tif = d / "rgb_scene.tif"
            with rio.open(
                tif,
                "w",
                driver="GTiff",
                width=128,
                height=128,
                count=3,
                dtype="uint8",
                crs=frame.crs,
                transform=frame.affine,
            ) as f:
                f.write(data)
            out = d / "night.png"
            Image.new("RGB", (128, 128)).save(out)
            src = {
                "files": {tif.name: digest(tif)},
                "credits": ["Test"],
                "rasters": {tif.name: "local fixture"},
            }
            result = daylight(d, frame, out, src)
            with Image.open(d / result["sources"][0]["native_png"]) as image:
                np.testing.assert_array_equal(np.asarray(image), np.moveaxis(data, 0, 2))
            with Image.open(d / result["comparison"]) as image:
                self.assertEqual(image.size, (262, 128))

    def test_cli_rejects_untrusted_scene_id(self):
        cmd = [
            sys.executable,
            str(Path(__file__).resolve().parents[1] / "skills/cityglow/scripts/render.py"),
            "--preset",
            "tunxi",
            "--scene-id",
            "../bad",
            "--offline",
        ]
        result = subprocess.run(
            cmd, check=False, capture_output=True, env={**os.environ, "PYTHONUTF8": "1"}
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"Invalid --scene-id", result.stderr)
