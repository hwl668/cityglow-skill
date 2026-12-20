"""Geometry inputs for the optional supersampled architectural renderer."""

from __future__ import annotations

import ctypes
import hashlib
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2 as cv
import geopandas as gpd
import numpy as np
import shapely as sh

from .layers import project


def library():
    """Compile the bundled source, never load code from the geographic data cache."""
    src = Path(__file__).with_name("buildings.cpp").resolve()
    prefix = hashlib.sha256(src.read_bytes()).hexdigest()[:16]
    suffix = ".dll" if sys.platform == "win32" else ".so"
    root = src.parent / "__pycache__"
    root.mkdir(exist_ok=True)
    path = root / ("building-" + prefix + suffix)
    if not path.exists():
        compiler = shutil.which("g++")
        if not compiler:
            raise RuntimeError("Architecture mode needs g++ (MinGW-w64 on Windows) on PATH")
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            obj = Path(tmp) / ("lib" + suffix)
            options = ["-static", "-fopenmp"] if os.name == "nt" else ["-fPIC"]
            shutil.copyfile(src, Path(tmp) / src.name)
            subprocess.run(
                [
                    compiler,
                    "-std=c++17",
                    "-shared",
                    "-O3",
                    "-ffast-math",
                    *options,
                    src.name,
                    "-o",
                    obj.name,
                ],
                cwd=tmp,
                check=True,
            )
            obj.replace(path)
    dll = ctypes.CDLL(str(path))
    arch = dll.architecture
    arr = np.ctypeslib.ndpointer
    i = ctypes.c_int
    f = ctypes.c_float
    arch.argtypes = [
        arr(np.float32, ndim=3, flags="C_CONTIGUOUS"),
        i,
        i,
        f,
        f,
        i,
        arr(np.float32, ndim=2, flags="C_CONTIGUOUS"),
        arr(np.int32, ndim=2, flags="C_CONTIGUOUS"),
        arr(np.float32, ndim=2, flags="C_CONTIGUOUS"),
        i,
    ]
    arch.restype = None
    return arch


def footprints(folder, frame):
    g = gpd.read_parquet(
        folder / "osm.parquet", columns=["building", "building:levels", "geometry"]
    )
    region = frame.footprint(110)
    g = g.loc[
        (~g.building.isin(["", "no", "construction", "ruins"]))
        & sh.intersects(g.geometry.values, region)
    ]
    primary, idx = sh.get_parts(g.geometry.values, return_index=True)
    keep = sh.get_type_id(primary) == 3
    primary = primary[keep]
    levels = (
        g["building:levels"]
        .str.extract(r"(\d+)", expand=False)
        .fillna("0")
        .astype("float32")
        .to_numpy()[idx[keep]]
    )
    if (folder / "roofs.parquet").exists():
        extra = gpd.read_parquet(folder / "roofs.parquet")
        mask = sh.intersects(extra.geometry.values, region)
        other = sh.get_parts(sh.get_parts(extra.geometry.values[mask]))
        other = other[sh.get_type_id(other) == 3]
        # Prefer surveyed OSM outlines. Suppress duplicate inferred footprints,
        # including those in open inner courts of an OSM building.
        if len(primary) and len(other):
            shells = sh.polygons(sh.get_exterior_ring(primary))
            drop = np.zeros(len(other), bool)
            hits, _ = sh.STRtree(shells).query(sh.point_on_surface(other), predicate="within")
            drop[hits] = True
            other = other[~drop]
        levels = np.r_[levels, np.zeros(len(other), np.float32)]
        primary = np.concatenate([primary, other])
    area = sh.area(primary)
    keep = (area > max(18, 0.45 * frame.mpp**2)) & (area < 220000)
    return sh.orient_polygons(primary[keep]), levels[keep], area[keep]


def roof_hints(frame, p):
    """Suggest coarse, unverified roof slabs on bright built surfaces with no vector coverage."""
    # Work at ~2.6 m sampling. Sentinel-2's native information content remains 10 m.
    scale = min(1.0, frame.mpp / 2.6)
    w, h = round(frame.width * scale), round(frame.height * scale)
    m = frame.mpp * frame.width / max(1, w)
    if m > 6 or min(w, h) < 8:
        return np.empty(0, dtype=object)

    def shrink(a):
        return cv.resize(a, (w, h), interpolation=cv.INTER_AREA)

    day = shrink(cv.cvtColor(p["rgb"], cv.COLOR_RGB2GRAY)).astype("float32") / 255.0
    developed = shrink(np.uint8(p["cover"] == 50) * 255) > 60
    occupied = shrink(p["roof"][:, :, 0]) > 3
    road = (shrink(p["road"]) > 2) | (shrink(p["minor"]) > 2)
    buffer = np.ones((5, 5), np.uint8)
    avoid = cv.dilate(np.uint8(occupied | road), buffer) > 0
    avoid |= shrink(np.uint8(np.isin(p["zone"], [1, 2, 7])) * 255) > 12
    # Detect local highlights on a natural urban background. Reject large continuous yards.
    contrast = day - cv.GaussianBlur(day, (0, 0), 18 / m)
    region = (day > 0.252) & (contrast > 0.039) & developed & ~avoid
    loops, _ = cv.findContours(np.uint8(region), cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    boxes = []
    for loop in loops:
        area = cv.contourArea(loop) * m * m
        if not 67 < area < 3900:
            continue
        (cx, cy), (a, b), deg = cv.minAreaRect(loop)
        if min(a, b) * m < 5 or max(a, b) * m > 120 or area < 0.52 * a * b * m * m:
            continue
        # Inscribe a slab within the highlight. Require the entire slab to avoid mapped objects.
        if a < b:
            a, b, deg = b, a, deg + 90
        box = cv.boxPoints(((cx, cy), (0.91 * a, min(24 / m, 0.86 * b)), deg))
        x0, y0 = np.maximum(0, box.min(axis=0).astype(int))
        x1, y1 = box.max(axis=0).astype(int) + 2
        rows = avoid[y0:y1, x0:x1]
        if rows.any():
            mask = np.zeros_like(rows, np.uint8)
            cv.fillConvexPoly(mask, np.rint(box - [x0, y0]).astype(np.int32), 1)
            if np.any(rows & mask):
                continue
        boxes.append(box)
    if not boxes:
        return np.empty(0, dtype=object)
    xy = (np.array(boxes, dtype="float64") + 0.5) * [frame.width / w, frame.height / h]
    t = frame.affine
    xy = xy @ np.array([[t.a, t.d], [t.b, t.e]]) + [t.c, t.f]
    return sh.orient_polygons(sh.polygons(xy))


def mesh(folder, frame, planes, seed, hints=False):
    shapes, levels, area = footprints(folder, frame)
    n = len(shapes)
    if hints:
        extras = roof_hints(frame, planes)
        shapes = np.r_[shapes, extras]
        levels = np.r_[levels, np.zeros(len(extras))]
        area = np.r_[area, sh.area(extras)]
    if not len(shapes):
        return None
    # Project all vertices once. Ring boundaries are retained explicitly.
    rings, owner = sh.get_rings(shapes, return_index=True)
    points = project(sh.get_coordinates(rings), ~frame.affine).astype("float32")
    offsets = np.r_[0, sh.get_num_coordinates(rings).cumsum()]
    spans = np.column_stack((offsets[:-1], offsets[1:])).astype("int32")
    first = np.r_[0, np.bincount(owner).cumsum()]
    start = offsets[first[:-1]]
    lo = np.minimum.reduceat(points, start, axis=0)
    hi = np.maximum.reduceat(points, start, axis=0)
    # Longest wall sets the local axes of a roof. Clip each procedural
    # pattern to the original polygon, even when the outline is concave.
    segments = np.diff(points, axis=0, append=points[-1:])
    segments[offsets[1:] - 1] = 0
    lengths = segments[:, 0] ** 2 + segments[:, 1] ** 2
    group = np.repeat(np.arange(len(shapes)), np.diff(offsets[first]))
    longest = np.maximum.reduceat(lengths, start)
    hits = np.flatnonzero(longest[group] == lengths)
    best = hits[np.r_[True, np.diff(group[hits]) != 0]]
    axis = segments[best] / np.sqrt(np.maximum(1e-8, longest[:, None]))
    center = (hi + lo) * 0.5
    dims = []
    for basis in [axis, np.column_stack((-axis[:, 1], axis[:, 0]))]:
        u = ((points - center[group]) * basis[group]).sum(axis=1)
        dims.append((np.maximum.reduceat(u, start) - np.minimum.reduceat(u, start)) * frame.mpp)
    length, width = dims
    change = width > length
    axis[change] = np.column_stack((-axis[change, 1], axis[change, 0]))
    length, width = np.maximum(length, width), np.minimum(length, width)
    x, y = center.round().astype(int).T
    x = x.clip(0, frame.width - 1)
    y = y.clip(0, frame.height - 1)
    kind = planes["zone"][y, x]
    # Use coarse DSM relief only as a height prior, never as a measured building height.
    scale = max(1, int(30 / frame.mpp))
    thumb = cv.resize(
        planes["dem"].astype("float32"),
        (max(1, frame.width // scale), max(1, frame.height // scale)),
        interpolation=cv.INTER_AREA,
    )
    residual = thumb - cv.erode(thumb, np.ones((15, 15), np.uint8))
    relief = np.clip(
        residual[
            (y // scale).clip(0, thumb.shape[0] - 1), (x // scale).clip(0, thumb.shape[1] - 1)
        ],
        0,
        54,
    )
    rng = np.random.default_rng(seed + 2147)
    groupX, groupY = np.floor(center.T * frame.mpp / 170)
    cluster = np.mod(np.sin(groupX * 0.751 + groupY * 57.23) * 4382.0, 1.0)
    base = 8 + np.minimum(28, area**0.43) * 0.84 + relief * 0.98
    h = base * (0.72 + cluster * 0.77) * rng.uniform(0.8, 1.15, len(area))
    h = np.where((kind == 4) | (kind == 6) | (width > 43), h * 0.39 + 3, h)
    h = np.where((kind == 5) & (width < 52), h * 1.37, h)
    h = np.where(area < 115, np.minimum(10, h), h)
    h = np.where(levels > 0, levels * 3.25, np.clip(h, 4, 115))
    h = np.minimum(h, 260)
    h[n:] = np.clip(h[n:] * 0.50, 5, 28)
    # Density / activity falloff applies to both ground and building light in the lens pass.
    gain = (0.47 + 0.76 * cluster) * np.where(kind == 5, 1.54, 1.0) * np.where(kind == 4, 0.75, 1.0)
    gain[n:] *= 0.63
    albedo = (
        0.27 + 0.7 * rng.random(len(area)) + 0.39 * np.mean(planes["rgb"][y, x], axis=1) / 255.0
    )
    ids = rng.integers(0, 2**24, len(area))
    data = np.column_stack(
        (lo, hi, center, axis, length, width, h, kind, gain, albedo, ids, first[:-1], first[1:])
    ).astype("float32")
    assert data.shape == (len(shapes), 17) and np.isfinite(data).all() and len(rings) < 2**24
    return (
        points,
        spans,
        np.ascontiguousarray(data[np.argsort(h, kind="stable")]),
        int((levels > 0).sum()),
        len(shapes) - n,
    )


def architecture(folder, frame, planes, seed, angle=0, samples=3, hints=False):
    if not 0 <= angle <= 28 or samples not in (2, 3, 4, 5):
        raise ValueError("Expected 0–28° roof displacement and 2–5 samples per axis")
    renderer = library()
    geometry = mesh(folder, frame, planes, seed, hints)
    overlay = np.zeros((frame.height, frame.width, 4), np.float32)
    if geometry is None:
        return overlay, {"polygons": 0, "known_levels": 0}
    points, rings, data, known, supplemental = geometry
    print(
        f"  {len(data)} roof polygons · {known} with levels · {samples}×{samples} samples",
        flush=True,
    )
    renderer(
        overlay,
        frame.width,
        frame.height,
        frame.mpp,
        math.tan(math.radians(angle)),
        samples,
        points,
        rings,
        data,
        len(data),
    )
    return overlay, {
        "polygons": len(data),
        "satellite_hints": supplemental,
        "known_levels": known,
        "oblique_degrees": angle,
        "samples": samples,
    }
