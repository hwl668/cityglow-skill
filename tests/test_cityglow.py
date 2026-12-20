"""Network-free regression tests for GIS conventions and imaging invariants."""

import tempfile
import unittest
from pathlib import Path

import cv2 as cv
import geopandas as gpd
import numpy as np
from cityglow.geo import PLACES, Frame, locate, parse_size
from cityglow.layers import transport, zones
from cityglow.optics import Field, render
from cityglow.rasters import grid, sentinel_url
from cityglow.vectors import COLUMNS
from pyproj import Transformer
from shapely.geometry import LineString, Polygon

STYLE = {"exposure": 1.0, "roads": 1.0, "buildings": 1.0, "grain": 1.8, "bloom": 1.0}
cv.setNumThreads(2)


class FrameTest(unittest.TestCase):
    def test_dimensions_and_presets(self):
        self.assertEqual(parse_size("1080P"), (1920, 1080))
        self.assertEqual(parse_size("4K"), (3840, 2160))
        self.assertEqual(parse_size("8K"), (7680, 4320))
        self.assertEqual(locate("屯溪", None, Path("."), True)[0], "tunxi")
        self.assertEqual(parse_size("4096"), (4096, 4096))
        self.assertEqual(parse_size("1080×1920"), (1080, 1920))
        for name, p in PLACES.items():
            radius = 5 if name == "tunxi" else 15
            f = Frame(*p["center"], 4096, 4096, radius, 0)
            self.assertEqual(f.bounds(name), p["bbox"])

    def test_clockwise_metric_rotation(self):
        f = Frame(31.82, 117.27, 1200, 800, 6, 90)
        center = Transformer.from_crs(4326, f.crs, always_xy=True).transform(f.lon, f.lat)
        np.testing.assert_allclose(f.affine @ (600, 400), center)
        np.testing.assert_allclose(
            (~f.affine) @ (center[0] + 100, center[1]), (600, 410), atol=1e-6
        )
        self.assertAlmostEqual(f.footprint().area, 96e6)

    def test_offline_requires_known_place_or_explicit_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                locate("Some city", None, Path(tmp), True)
            self.assertEqual(locate("合肥", [38.8, 115.5], Path(tmp), True)[0], "custom")

    def test_sources(self):
        self.assertEqual(
            list(grid((-1.1, -0.1, -0.2, 0.4), 1)),
            [("S01", "W002"), ("S01", "W001"), ("N00", "W002"), ("N00", "W001")],
        )
        self.assertIn("/50/S/NA/2026/10/", sentinel_url(PLACES["hefei"]["sentinel"]))

    def test_water_hole_and_tunnel(self):
        f = Frame(31.82, 117.27, 256, 256, 1.28, 0)
        ring = lambda a, b: [f.affine @ p for p in [(a, a), (a, b), (b, b), (b, a)]]
        shapes = [
            Polygon(ring(40, 216), [ring(100, 156)]),
            LineString([f.affine @ (0, 100), f.affine @ (256, 100)]),
            LineString([f.affine @ (0, 130), f.affine @ (256, 130)]),
        ]
        g = gpd.GeoDataFrame({col: ["", "", ""] for col in COLUMNS}, geometry=shapes, crs=f.crs)
        g["natural"] = ["water", "", ""]
        g["highway"] = ["", "trunk", "primary"]
        g["bridge"] = ["", "yes", ""]
        g["tunnel"] = ["", "", "yes"]
        layer = zones(g, f)
        self.assertEqual(layer[90, 90], 1)
        self.assertEqual(layer[128, 128], 0)
        road, _, _, bridge = transport(g, f, 42)
        self.assertGreater(road[100, 128], 0)
        self.assertGreater(bridge[100, 128], 0)
        self.assertEqual(road[130, 128], 0)


class LensTest(unittest.TestCase):
    def setUp(self):
        frame = self.frame = Frame(31.81, 117.29, 503, 355, 2.515, 0)
        rng = np.random.default_rng(7)
        hw = frame.height, frame.width
        self.data = d = {
            k: np.zeros(hw, np.uint8)
            for k in ("zone", "cover", "edge", "road", "bridge", "minor", "rail")
        }
        d["roof"] = rng.integers(0, 255, (*hw, 3), dtype=np.uint8)
        d["rgb"] = rng.integers(5, 175, (*hw, 3), dtype=np.uint8)
        d["edge"][:] = 150
        d["cover"][:] = 50
        d["dem"] = rng.integers(0, 35, hw, dtype=np.int16)
        d["road"][::23] = 195
        d["minor"][:, ::11] = 55
        d["zone"][:, :130] = 1
        d["zone"][:, 240:310] = 5

    def test_field_crop(self):
        a = Field(0, 0, 512, 384, 42, 6.25)
        b = Field(192, 64, 256, 256, 42, 6.25)
        for scale in (0, 55, 1600):
            np.testing.assert_allclose(
                a.noise(7, scale)[64:320, 192:448], b.noise(7, scale), atol=1e-5
            )

    def test_seams_reproducibility_and_water(self):
        a = render(self.data, self.frame, 314159, STYLE, tile=1024)
        b = render(self.data, self.frame, 314159, STYLE, tile=192)
        delta = cv.absdiff(a, b)
        print(f" max tile difference {delta.max()}, mean {delta.mean():.7f}")
        self.assertLessEqual(delta.max(), 1)
        self.assertLess(delta.mean(), 0.001)
        self.assertLess(a[:, :95].mean(), a[:, 245:300].mean() * 0.5)
        np.testing.assert_array_equal(a, render(self.data, self.frame, 314159, STYLE, tile=1024))
        other = render(self.data, self.frame, 314160, STYLE, tile=1024)
        self.assertGreater(cv.absdiff(a, other).mean(), 2)


if __name__ == "__main__":
    unittest.main()
