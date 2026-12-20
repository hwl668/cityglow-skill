"""Map source data to co-registered, compact, reusable sensor planes."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict
from itertools import pairwise

import cv2 as cv
import geopandas as gpd
import numpy as np
import rasterio as rio
import shapely as sh
from rasterio.warp import Resampling, reproject

# Road light current, in relative units. Integrated widths are adjusted in optics.py.
ROADS = {
    "motorway": 223,
    "trunk": 244,
    "primary": 166,
    "secondary": 103,
    "tertiary": 51,
    "motorway_link": 119,
    "trunk_link": 116,
    "primary_link": 86,
    "secondary_link": 52,
    "tertiary_link": 31,
    "unclassified": 28,
    "residential": 33,
    "living_street": 23,
    "service": 19,
    "pedestrian": 45,
    "busway": 35,
    "footway": 8,
    "cycleway": 5,
}


def raster_layer(folder, kind, frame):
    shape = (3 if kind == "rgb" else 1, frame.height, frame.width)
    layer = np.zeros(shape, "float32" if kind == "dem" else "uint8")
    for path in sorted(folder.glob(kind + "_*.tif")):
        if ".tmp." in path.name:
            continue
        with rio.open(path, driver="GTiff") as src:
            if not src.crs or src.count != shape[0]:
                raise ValueError(f"Unexpected metadata in {path.name}")
            reproject(
                source=rio.band(src, list(range(1, src.count + 1))),
                destination=layer,
                dst_crs=frame.crs,
                dst_transform=frame.affine,
                resampling=Resampling.nearest if kind == "cover" else Resampling.bilinear,
                src_nodata=src.nodata if kind == "dem" else 0,
                init_dest_nodata=False,
                num_threads=3,
            )
    if kind == "dem":
        # In metres. Keep a common level at water instead of lighting elevation tile edges.
        return np.clip(layer[0], -500, 9000).astype("int16")
    return layer[0] if kind == "cover" else layer.transpose(1, 2, 0).copy()


def project(xy, t):
    x, y = xy.T
    return np.column_stack([x * t.a + y * t.b + (t.c - 0.5), x * t.d + y * t.e + (t.f - 0.5)])


def paths(geoms, t):
    lengths = sh.get_num_coordinates(geoms)
    if not len(lengths):
        return []
    pts = np.rint(project(sh.get_coordinates(geoms), t) * 16).astype(np.int32)
    return np.split(pts, np.cumsum(lengths[:-1]))


def zones(osm, frame):
    """Class IDs encode water, green, residential, industrial, business, campus and rail."""
    t = ~frame.affine
    area = np.zeros((frame.height, frame.width), np.uint8)
    g = osm.loc[osm.geom_type.isin(["Polygon", "MultiPolygon"])]
    groups = [
        (
            3,
            g.landuse.eq("residential")
            | g.building.isin(["residential", "apartments", "house", "dormitory"]),
        ),
        (
            4,
            g.landuse.isin(["industrial", "quarry"]) | g.building.isin(["industrial", "warehouse"]),
        ),
        (
            6,
            g.amenity.isin(["school", "university", "college"])
            | g.building.isin(["school", "university"]),
        ),
        (
            5,
            g.landuse.isin(["commercial", "retail"])
            | g.shop.ne("")
            | g.building.isin(["commercial", "office", "retail", "hotel"])
            | g.amenity.eq("hospital"),
        ),
        (7, g.landuse.eq("railway") | g.railway.isin(["yard", "platform"])),
        (
            2,
            g.leisure.isin(["park", "garden", "nature_reserve", "pitch"])
            | g.landuse.isin(["forest", "grass", "meadow", "cemetery", "farmland", "flowerbed"])
            | g.natural.isin(["wood", "grassland", "scrub", "wetland", "heath"]),
        ),
        (
            1,
            g.natural.eq("water")
            | g.water.ne("")
            | g.waterway.eq("riverbank")
            | g.landuse.isin(["basin", "reservoir"]),
        ),
    ]
    for code, take in groups:
        polygons = sh.get_parts(g.geometry.values[take])
        rings, idx = sh.get_rings(polygons, return_index=True)
        contours = paths(rings, t)
        if not len(contours):
            continue
        breaks = np.r_[0, np.flatnonzero(np.diff(idx)) + 1, len(idx)]
        for a, b in pairwise(breaks):
            cv.fillPoly(area, contours[a:b], code, shift=4)
    return area


def transport(osm, frame, seed):
    t = ~frame.affine
    shape = frame.height, frame.width
    road, minor, track, bridge = [np.zeros(shape, np.uint8) for _ in range(4)]
    g = osm[
        osm.geom_type.isin(["LineString", "MultiLineString"])
        & ~osm.tunnel.isin(["yes", "culvert", "building_passage", "flooded"])
        & ~osm.location.eq("underground")
    ]
    ways, idx = sh.get_parts(g.geometry.values, return_index=True)
    values = g.highway.map(ROADS).fillna(0).to_numpy()[idx]
    is_rail = g.railway.isin(["rail", "narrow_gauge", "light_rail", "tram"]).to_numpy()[idx]
    is_bridge = (~g.bridge.isin(["", "no"])).to_numpy()[idx]
    lanes = g.lanes.str.extract(r"(\d+)", expand=False).fillna("2").to_numpy(dtype=np.float32)[idx]
    noise = np.random.default_rng(seed + 101).uniform(0.81, 1.16, len(idx))
    power = np.clip(values * noise * (1 + 0.055 * np.clip(lanes - 2, -1, 4)), 0, 255).astype(int)
    lines = paths(ways, t)
    for i in np.argsort(power, kind="stable"):
        if is_rail[i]:
            cv.polylines(track, [lines[i]], False, 255, 1, cv.LINE_AA, shift=4)
        if power[i] > 0:
            layer = road if values[i] >= 51 else minor
            value = int(power[i]) if layer is road else min(255, int(power[i]) * 5)
            cv.polylines(layer, [lines[i]], False, value, 1, cv.LINE_AA, shift=4)
            if is_bridge[i]:
                cv.polylines(
                    bridge,
                    [lines[i]],
                    False,
                    255,
                    max(1, round(13 / frame.mpp)),
                    cv.LINE_AA,
                    shift=4,
                )
    return road, minor, track, bridge


def buildings(folder, osm, frame, seed):
    """Rasterize each real roof with an independent gain and spectrum, then its perimeter."""
    source = folder / "roofs.parquet"
    arrays = []
    if source.exists():
        footprints = gpd.read_parquet(source)
        if footprints.crs != frame.crs:
            raise ValueError("Roof CRS mismatch")
        arrays.append(footprints.geometry.values)
    arrays.append(osm.loc[~osm.building.isin(["", "no", "construction", "ruins"])].geometry.values)
    shapes = sh.get_parts(sh.get_parts(np.concatenate(arrays)))
    areas = sh.area(shapes)
    keep = (areas > max(9, frame.mpp**2 * 0.10)) & (areas < 220000) & (sh.get_type_id(shapes) == 3)
    shapes, areas = shapes[keep], areas[keep]
    visible = sh.intersects(shapes, frame.footprint(100))
    shapes, areas = shapes[visible], areas[visible]
    rings = sh.get_exterior_ring(shapes)
    contours = paths(rings, ~frame.affine)
    rng = np.random.default_rng(seed + 103)
    # Correlated per-facade luminance. Most roofs are dim, a few are nearly saturated.
    gain = np.clip(rng.normal(0.415, 0.22, len(areas)), 0.015, 1)
    gain *= np.clip(np.sqrt(areas / 120), 0.4, 1)
    tone = rng.random(len(areas))
    values = np.column_stack((np.full(len(areas), 255), gain * 255, tone * 255)).astype(np.uint8)
    roof = np.zeros((frame.height, frame.width, 3), np.uint8)
    for poly, color in zip(contours, values.tolist()):
        cv.fillPoly(roof, [poly], color, lineType=cv.LINE_AA, shift=4)
    edge = np.zeros(roof.shape[:2], np.uint8)
    if contours:
        cv.polylines(edge, contours, True, 255, 1, cv.LINE_AA, shift=4)
    return roof, edge, len(contours)


def bake(folder, frame, seed, rebuild=False):
    """Raw layers are immutable and memory mapped. Postproduction can re-use them."""
    tic = time.perf_counter()
    files = sorted(
        f for f in (*folder.glob("*.tif"), *folder.glob("*.parquet")) if ".tmp." not in f.name
    )
    key = {
        "frame": asdict(frame),
        "seed": seed,
        "schema": 3,
        "inputs": [(f.name, f.stat().st_size, f.stat().st_mtime_ns) for f in files],
    }
    fingerprint = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:16]
    store = folder / "planes" / fingerprint
    store.mkdir(parents=True, exist_ok=True)
    index = store / "layers.json"
    if rebuild or not index.exists():
        if index.exists():
            index.unlink()
        layers = []

        def write(name, values):
            np.save(store / name, values, allow_pickle=False)
            layers.append(name)

        for name in ("rgb", "cover", "dem"):
            write(name, raster_layer(folder, name, frame))
        print(
            f"  Reprojected terrain and reflectance · {time.perf_counter() - tic:.1f}s", flush=True
        )
        osm = gpd.read_parquet(folder / "osm.parquet")
        if osm.crs != frame.crs:
            raise ValueError("OSM CRS mismatch")
        osm = osm.loc[sh.intersects(osm.geometry.values, frame.footprint(100))]
        write("zone", zones(osm, frame))
        for name, values in zip(("road", "minor", "rail", "bridge"), transport(osm, frame, seed)):
            write(name, values)
        print(f"  {len(osm):,} OSM features · {time.perf_counter() - tic:.1f}s", flush=True)
        roof, edge, n = buildings(folder, osm, frame, seed)
        write("roof", roof)
        write("edge", edge)
        print(
            f"  {n:,} roof polygons including overlaps · {time.perf_counter() - tic:.1f}s",
            flush=True,
        )
        key.update(layers=layers, osm_features=len(osm), roof_polygons=n)
        index.write_text(json.dumps(key, indent=2), encoding="utf-8")
    info = json.loads(index.read_text(encoding="utf-8"))
    planes = {
        k: np.load(store / (k + ".npy"), mmap_mode="r", allow_pickle=False) for k in info["layers"]
    }
    return planes, info
