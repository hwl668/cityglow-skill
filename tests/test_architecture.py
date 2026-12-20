"""Exercises the optional roof rasterizer across a tile boundary, using local geometry."""

import shutil
import tempfile
import unittest
from pathlib import Path

import cv2 as cv
import geopandas as gpd
import numpy as np
from cityglow.architecture import architecture, roof_hints
from cityglow.geo import Frame
from cityglow.streetlight import develop, fixtures
from cityglow.vectors import COLUMNS
from cityglow.waterfront import promenade
from shapely.geometry import LineString, Polygon


@unittest.skipUnless(shutil.which("g++"), "building tests need g++")
class ArchitectureTest(unittest.TestCase):
    def setUp(self):
        f = self.frame = Frame(29.709, 118.301, 511, 367, 0.511, 0)

        def ring(a, b):
            return [f.affine @ p for p in [(a, a), (a, b), (b, b), (b, a)]]

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        shell = Polygon(ring(116, 265), [ring(168, 220)])
        bridge = LineString([f.affine @ (26, 35), f.affine @ (135, 35)])
        g = gpd.GeoDataFrame({c: ["", ""] for c in COLUMNS}, geometry=[shell, bridge], crs=f.crs)
        g["building"] = ["yes", ""]
        g["building:levels"] = ["14", ""]
        g["name"] = ["", "镇海桥"]
        g["highway"] = ["", "footway"]
        g["bridge"] = ["", "yes"]
        g.to_parquet(self.folder / "osm.parquet")
        gpd.GeoDataFrame(geometry=[Polygon(ring(177, 186))], crs=f.crs).to_parquet(
            self.folder / "roofs.parquet"
        )
        p = self.p = {
            k: np.zeros((f.height, f.width), np.uint8)
            for k in ["zone", "cover", "road", "minor", "bridge", "rail", "dem"]
        }
        p["cover"][:] = 50
        p["zone"][:65, :] = 1
        p["rgb"] = np.full((f.height, f.width, 3), 100, np.uint8)
        p["roof"] = np.zeros_like(p["rgb"])

    def test_courtyard_depth_and_duplicate_roof(self):
        a, info = architecture(self.folder, self.frame, self.p, 1234)
        self.assertEqual((info["polygons"], info["known_levels"]), (1, 1))
        self.assertEqual(a[180, 180, 3], 0)
        self.assertEqual(a[192, 192, 3], 0)
        self.assertTrue(np.all(a[140, 120:260, 3] == 1))
        self.assertEqual(a[110, 192, 3], 0)
        tilted, _ = architecture(self.folder, self.frame, self.p, 1234, 24)
        self.assertEqual(tilted[110, 192, 3], 1)
        self.assertEqual(tilted[263, 192, 3], 1)
        self.assertTrue(np.isfinite(tilted).all())

    def test_supplemental_roofs_respect_exclusions(self):
        p, f = self.p, self.frame
        p["rgb"][:] = 30
        p["rgb"][90:102, 350:374] = 195
        self.assertEqual(len(roof_hints(f, p)), 1)
        for key in ["roof", "road", "zone"]:
            old = p[key].copy()
            p[key][89:103, 349:375] = 1 if key == "zone" else 255
            self.assertEqual(len(roof_hints(f, p)), 0)
            p[key] = old
        p["cover"][:] = 10
        self.assertEqual(len(roof_hints(f, p)), 0)

    def test_bridge_and_tiling(self):
        p, f = self.p, self.frame
        p["architecture"], _ = architecture(self.folder, f, p, 1234, 14)
        p["fixtures"] = fixtures(self.folder, f, 1234)
        p["promenade"] = promenade(self.folder, f)
        self.assertGreater(p["promenade"][35, 58], 180)
        style = {"roads": 1.0, "grain": 1.0, "buildings": 1.0, "exposure": 1.0, "bloom": 1.0}
        full = develop(p, f, 1234, style, 1024)
        tiled = develop(p, f, 1234, style, 192)
        self.assertGreater(full[35, 58].mean(), full[35, 245].mean() + 30)
        delta = cv.absdiff(full, tiled)
        self.assertLessEqual(delta.max(), 1)
        self.assertLess(delta.mean(), 0.001)
