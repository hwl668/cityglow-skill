"""Optional waterfront night exposure. Light locations follow surveyed lines and banks."""

import cv2 as cv
import geopandas as gpd
import numpy as np
import shapely as sh

from .layers import paths
from .optics import blur, diffuse, sat


def promenade(folder, frame):
    g = gpd.read_parquet(
        folder / "osm.parquet", columns=["name", "highway", "bridge", "geometry", "tunnel"]
    )
    g = g[
        g.geom_type.isin(["LineString", "MultiLineString"])
        & g.tunnel.isin(["", "no"])
        & sh.intersects(g.geometry.values, frame.footprint(100))
        & (g.highway != "")
    ]
    bridge = ~g.bridge.isin(["", "no"])
    foot = g.highway.isin(["pedestrian", "footway", "path", "steps"])
    river = g.name.str.contains("滨江|沿江|滨河|沿河|河街|河畔|Riverside|Riverfront")
    out = np.zeros((frame.height, frame.width), np.uint8)
    for take, value, width in [
        (river, 107, 4.8),
        (foot & g.name.ne(""), 163, 4.1),
        (bridge, 186, 6.4),
        (foot & bridge, 255, 4.8),
    ]:
        lines = paths(sh.get_parts(g.geometry.values[take]), ~frame.affine)
        if lines:
            cv.polylines(
                out, lines, False, value, max(1, int(width / frame.mpp)), cv.LINE_AA, shift=4
            )
    return out


def river_light(image, p, field, water, alpha, day, density, style):
    rand, m = field.noise, field.mpp
    road = p["promenade"].astype("float32") / 255
    built = (p["cover"] == 50).astype("float32")
    lot = rand(140, 17)
    district = rand(141, 97)
    spark = rand(142)
    blink = rand(143, 6)
    # Overlapping warm lamps along the public waterfront, including named footbridges.
    plaza = diffuse(road, min(13, 19 / m), 2)
    shop = sat(plaza * 16) * (1 - water)
    pools = blur(road, max(0.61, min(8, 3.6 / m)))
    bright = (road**1.5 + pools * 0.58) * (0.3 + lot * 1.48) * (0.44 + 2.12 * spark**4)
    bright *= (0.3 + 1.73 * district) * (0.8 + 0.37 * style["roads"]) * (1 - 0.76 * alpha)
    bright += shop * (0.014 + 2.7 * blink**8) * (0.1 + 0.8 * spark**3) * (0.34 + 1.45 * lot)
    if m < 1.6:
        # At metre-scale resolution resolve a darker deck between the bridge parapets.
        close = min(1.0, (1.6 - m) / 0.55)
        deck = road * sat(p["bridge"].astype("float32") / 255) * water
        edge_bulb = abs(deck - cv.erode(deck, np.ones((3, 3), np.uint8)))
        rails = edge_bulb * (1.1 + blink**3 * 4.8)
        bright = bright * (1 - 0.86 * deck * close) + rails * close
        bright += shop * close * (0.012 + 1.1 * lot**8) * (0.13 + 1.7 * blink**3)
        bright = bright * (1 - 0.5 * close) + blur(bright, 0.77) * (0.5 * close)
    # Broken pools of light along populated banks, with lower contrast over open water.
    bank = (p["zone"] == 1).astype("float32")
    edge = abs(bank - blur(bank, min(8, max(0.95, 5.0 / m))))
    quay = sat(diffuse(built, min(26, 60 / m), 4) * 1.85 + 0.6 * shop) * density
    bright += (
        edge
        * quay
        * (0.32 + 2.8 * district**2)
        * (0.24 + 1.32 * lot)
        * (0.04 + 1.1 * blink**2 + 3 * spark**10)
    )
    warm = np.array([1.0, 0.39, 0.081], "float32")
    image += bright[:, :, None] * warm
    # Compounds behind the shopfronts catch light in small groups.
    edge_lit = sat(blur(alpha, min(5, 6 / m)) * 1.7)
    group = rand(145, 58)
    fringe = (1 - alpha) * (1 - water) * built * density * (0.18 + edge_lit)
    glints = fringe * (0.40 + 1.4 * group) * (0.01 + 0.89 * blink**7) * (0.31 + 4.8 * spark**6)
    if m < 1.6:
        close = min(1.0, (1.6 - m) / 0.55)
        glints = glints * (1 - 0.43 * close) + blur(glints, 0.65) * 0.74 * close
    image += cv.merge((glints * (0.31 + group), glints * 0.72, glints * (1.47 - group * 1.21)))
    # Satellite albedo resolves the tree cover and roof groups omitted from the footprint data.
    contrast = np.maximum(0, day + 1.65 * (day - blur(day, min(9, 19 / m))))
    ambient = (
        (0.0045 + 0.010 * built) * contrast**1.6 * (0.33 + 1.3 * lot) * (1 - water) * (1 - alpha)
    )
    image += ambient[:, :, None] * np.array([0.66, 0.81, 1.25], "float32")
    # Only light emitted beside water can scatter onto it. Ripples perturb the diffuse return.
    lit = np.minimum(5, image)
    spill = diffuse(lit, min(29, 43 / m), 4) * 0.059 + diffuse(lit, min(10, 11 / m), 2) * 0.22
    ripple = (0.38 + 1.11 * rand(144, 8)) * (0.55 + spark * 0.91)
    image += spill * (ripple * water)[:, :, None]
