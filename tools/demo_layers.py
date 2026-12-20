"""Prepare map-aligned layers for the Tunxi short. No edits to the source GIS cache."""

import sys
from pathlib import Path

import cv2 as cv
import geopandas as gpd
import numpy as np
import shapely as sh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "cityglow" / "scripts"))
from cityglow.geo import Frame
from cityglow.layers import ROADS, bake, project
from cityglow.net import digest
from cityglow.sources import read_json


def geometry(cache, out):
    meta = read_json(out / "Tunxi.json")
    near = read_json(out / "Tunxi-Sanjiangkou.json")
    folder = cache / "tunxi"
    for name, data in [("Tunxi", meta), ("Tunxi-Sanjiangkou", near)]:
        if digest(out / (name + ".png")) != data["image_sha256"]:
            raise ValueError("PNG and manifest do not match")
    for file, sha in meta["sources"]["files"].items():
        if digest(folder / file) != sha:
            raise ValueError("Cached data differs from rendered frame: " + file)
    frame = Frame(**meta["frame"])
    close = Frame(**near["frame"])
    p, _ = bake(folder, frame, meta["seed"])
    a0, b0 = (~frame.affine) @ (close.affine @ (0, 0))
    a1, b1 = (~frame.affine) @ (close.affine @ (close.width, close.height))
    inset = np.array([a0, b0, a1 - a0, b1 - b0]) / [
        frame.width,
        frame.height,
        frame.width,
        frame.height,
    ]
    return frame, p, folder, tuple(map(float, inset))


def circulation(folder, frame):
    g = gpd.read_parquet(folder / "osm.parquet")
    g = g[
        g.highway.isin(ROADS)
        & g.geom_type.isin(["LineString", "MultiLineString"])
        & g.tunnel.isin(["", "no"])
        & ~g.location.eq("underground")
        & sh.intersects(g.geometry.values, frame.footprint(70))
    ]

    # Shot anchors are taken from the mapped geometries rather than typed pixel positions.
    def anchor(label):
        street = g.loc[g.name == label, "geometry"]
        line = street.iloc[np.argmax(street.length.to_numpy())]
        return project(sh.get_coordinates(line.interpolate(0.5, normalized=True)), ~frame.affine)[0]

    marks = np.stack([anchor("镇海桥"), anchor("屯溪老街")])
    origin = marks[0]
    rng = np.random.default_rng(12345)
    lines, key = sh.get_parts(g.geometry.values, return_index=True)
    weights = g.highway.map(ROADS).to_numpy()[key].astype(float)
    pts, owner = sh.get_coordinates(lines, return_index=True)
    xy = project(pts, ~frame.affine)
    # Dijkstra times on shared OSM vertices. Disconnected streets turn on as local clusters.
    vert, idx = np.unique(xy.round(2), axis=0, return_inverse=True)
    idx = idx.ravel()
    road = np.flatnonzero(owner[1:] == owner[:-1])
    dist = np.linalg.norm(np.diff(xy, axis=0), axis=1)
    duration = dist[road] / (0.76 + 0.51 * np.sqrt(weights[owner[road]] / 175))
    net = coo_matrix((duration, (idx[road], idx[road + 1])), shape=(len(vert), len(vert))).tocsr()
    radial = np.linalg.norm(vert - origin, axis=1)
    roots = np.argsort(radial)[:10]
    arrival = dijkstra(net, indices=roots, directed=False, min_only=True)
    arrival = np.minimum(arrival + radial * 0.085, radial * 1.73 + 127)
    arrival = (0.42 * radial + 0.58 * arrival)[idx]
    layer = np.zeros((frame.height, frame.width, 3), "uint8")
    # Subdivide each segment so arrival times interpolate without jumping at long blocks.
    end = np.r_[0, np.cumsum(sh.get_num_coordinates(lines))]
    tracks = []
    for k in np.argsort(weights):
        a, b = end[k : k + 2]
        path = xy[a:b]
        power = weights[k]
        strength = int(min(255, 16 + 237 * (power / 193) ** 0.61))
        w = 2 if power >= 86 else 1
        if power < 28:
            w = 1
        for j in range(a, b - 1):
            n = max(1, int(dist[j] / 8))
            u = xy[j]
            dxy = xy[j + 1] - u
            for step in range(n):
                q = (step + 0.5) / n
                phase = (1 - q) * arrival[j] + q * arrival[j + 1]
                code = int(np.clip(phase / 3650 * 255, 1, 255))
                start = tuple(np.rint((u + dxy * (step / n)) * 16).astype(int))
                stop = tuple(np.rint((u + dxy * ((step + 1) / n)) * 16).astype(int))
                cv.line(
                    layer,
                    start,
                    stop,
                    (strength, round(code * strength / 255), 0),
                    w,
                    cv.LINE_AA,
                    4,
                )
        if power >= 45 and np.sum(dist[a : b - 1]) > 35:
            run = np.r_[0, dist[a : b - 1].cumsum()]
            total = run[-1]
            # Sample moving lamps at constant arc length with a periodic 18 s path.
            count = max(1, round(total / 142))
            cycles = int(np.clip(round(425 / total), 1, 5))
            for _ in range(count):
                tracks.append(
                    (
                        path,
                        run,
                        cycles * rng.choice([-1, 1]),
                        rng.random(),
                        rng.uniform(0.26, 1.15),
                        rng.random(),
                    )
                )
    layer[:, :, 2] = cv.GaussianBlur(layer[:, :, 0], (0, 0), 4.7)
    return layer, marks, tracks


def terrain(planes):
    dem = cv.GaussianBlur(np.asarray(planes["dem"], dtype="float32"), (0, 0), 4.5)
    dx = cv.Sobel(dem, cv.CV_32F, 1, 0)
    dy = cv.Sobel(dem, cv.CV_32F, 0, 1)
    hill = np.clip(124 + dx * 9 - dy * 8, 0, 255).astype("uint8")
    iso = np.clip(255 - abs(np.mod(dem + 5.5, 11) - 5.5) * 465, 0, 255)
    iso = (iso * np.minimum(1, np.hypot(dx, dy) * 0.38)).astype("uint8")
    water = np.uint8((planes["zone"] == 1) | (planes["cover"] == 80)) * 255
    shore = cv.morphologyEx(water, cv.MORPH_GRADIENT, np.ones((3, 3), "uint8"))
    return cv.merge([hill, iso, water, shore])


def motion(tracks, fps):
    paths = []
    times = np.arange(18 * fps) / (18 * fps)
    for xy, run, cycles, phase, gain, colour in tracks:
        q = np.mod(phase + times * cycles, 1)
        x, y = [np.interp(q * run[-1], run, v) for v in xy.T]
        visible = np.minimum(1, np.minimum(q, 1 - q) * 14) * gain
        paths.append(np.stack([x, y, visible, np.full_like(x, colour)], axis=-1))
    return np.ascontiguousarray(np.stack(paths, axis=1), np.float32)
