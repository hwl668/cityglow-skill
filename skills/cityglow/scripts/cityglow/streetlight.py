"""Street lamps sampled along the cached OSM polylines and a building-aware lens pass."""

from __future__ import annotations

import cv2 as cv
import geopandas as gpd
import numpy as np
import shapely as sh

from .layers import ROADS, project
from .optics import Field, blur, context, diffuse, sat


def fixtures(folder, frame, seed):
    g = gpd.read_parquet(
        folder / "osm.parquet", columns=["highway", "geometry", "tunnel", "location"]
    )
    g = g[
        g.highway.isin(ROADS)
        & g.tunnel.isin(["", "no"])
        & ~g.location.eq("underground")
        & g.geom_type.isin(["LineString", "MultiLineString"])
        & sh.intersects(g.geometry.values, frame.footprint(90))
    ]
    lines, ids = sh.get_parts(g.geometry.values, return_index=True)
    lum = g.highway.map(ROADS).to_numpy()[ids].astype(float) / 220.0
    rng = np.random.default_rng(seed + 1845)
    length = sh.length(lines)
    spacing = np.where(lum > 0.18, 27.0, 36.0) * rng.uniform(0.86, 1.17, len(lines))
    n = np.maximum(0, np.floor(length / spacing + rng.random(len(lines))).astype(int))
    # Interpolation at two adjacent distances also gives the local cross-street normal.
    track = np.repeat(np.arange(len(lines)), n)
    lamp = np.zeros((frame.height, frame.width, 3), "float32")
    if not len(track):
        return lamp
    j = np.arange(len(track)) - np.repeat(n.cumsum() - n, n)
    d = length[track] * (j + rng.uniform(0.06, 0.94, len(track))) / n[track]
    xy = project(sh.get_coordinates(sh.line_interpolate_point(lines[track], d)), ~frame.affine)
    along = (
        project(sh.get_coordinates(sh.line_interpolate_point(lines[track], d + 2)), ~frame.affine)
        - xy
    )
    size = np.maximum(np.linalg.norm(along, axis=1), 0.001)
    s = lum[track]
    shift = (2 + 3.8 * np.sqrt(s)) * rng.choice([-1.0, 1.0], len(track)) / (size * frame.mpp)
    u, v = xy[:, 0] - along[:, 1] * shift, xy[:, 1] + along[:, 0] * shift
    energy = (0.29 + 1.7 * rng.random(len(lines)) ** 2)[track] * np.power(s, 0.98)
    energy *= 0.06 + 3.15 * rng.random(len(track)) ** 4
    energy *= np.clip(s * 6, 0.04, 1)
    color = rng.random(len(track))
    for channel, mask in enumerate(
        [color < 0.77, (color >= 0.77) & (color < 0.967), color >= 0.967]
    ):
        xd, yd = np.floor(u).astype(int), np.floor(v).astype(int)
        for a, b in ((0, 0), (0, 1), (1, 0), (1, 1)):
            x, y = xd + a, yd + b
            ok = mask & (x >= 0) & (x < frame.width) & (y >= 0) & (y < frame.height)
            val = energy[ok] * (1 - abs(x[ok] - u[ok])) * (1 - abs(y[ok] - v[ok]))
            np.add.at(lamp[:, :, channel], (y[ok], x[ok]), val)
    return lamp


def illuminate(p, field, density, style):
    m = field.mpp
    rand = field.noise
    zone, cover = p["zone"], p["cover"]
    water = blur(((zone == 1) | (cover == 80)).astype("float32"), 0.58)
    park = blur(((zone == 2) | (cover == 10) | (cover == 90)).astype("float32"), 0.74)
    bluegreen = (1 - water) * (1 - 0.87 * park)
    main = p["road"].astype("float32") / 255
    minor = p["minor"].astype("float32") / 255
    rail = p["rail"].astype("float32") / 255
    bridge = sat(blur(p["bridge"].astype("float32") / 255, 1) * 2.8)
    through = sat(1 - water + bridge)
    day = cv.cvtColor(p["rgb"], cv.COLOR_RGB2GRAY).astype("float32") / 255
    detail = day - blur(day, min(9.0, 19 / m))
    slope = p["dem"].astype("float32")
    slope = np.clip(
        (cv.Sobel(slope, cv.CV_32F, 1, 0) - cv.Sobel(slope, cv.CV_32F, 0, 1)) * 0.11 / m,
        -0.55,
        0.55,
    )
    block = rand(71, 252)
    patch = rand(72, 55)
    coarse = rand(73, 730)
    micro = rand(74)
    lot = rand(75, 14)
    # Integrated central-city brightness is independent of the number of pixels per roof.
    density = sat(1.38 * density + 0.12 * (cover == 50).astype("float32"))
    district = (0.038 + 1.19 * density**1.75) * (0.56 + 0.72 * coarse)
    if "promenade" in p:
        density = sat(1.3 * density**0.86)
        district = (0.052 + 1.3 * density**1.66) * (0.65 + 0.60 * coarse)
    trade = blur((zone == 5).astype("float32"), min(7.0, 18 / m))
    streetPower = 0.019 + 1.24 * density**1.86 + 0.09 * bridge
    streetPower *= (0.31 + 1.65 * block**1.8) * (0.55 + 0.95 * coarse) * through * style["roads"]
    near = sat(diffuse(main, min(10.0, 28 / m), 2) * max(4.0, 24 / m))
    refuge = blur(main, max(0.55, 3.9 / m))
    # Broad amber asphalt, a sharp core and nonuniform lamp spacing.
    stripe = (0.35 + 0.95 * lot) * (0.37 + 1.42 * micro**2) * (0.39 + 1.26 * patch)
    run = (main**2.08 * 1.8 + refuge**1.72 * max(0.56, 3.9 / m) ** 1.5 * 2.65) * stripe
    line = (
        1.7 * run + 0.76 * minor**1.75 * stripe + nearby_bounce(near, day, patch, lot, trade)
    ) * streetPower
    warm, cold, tail = cv.split(blur(p["fixtures"], max(0.47, 1.8 / m)))
    scale = min(12.0, max(0.55, 5.2 / m) ** 1.25)
    lamps = streetPower * (0.85 + 1.4 * patch) * scale * 4.3
    c = rand(78, 370)
    r = line + lamps * (warm + 0.65 * cold + tail)
    g = (0.25 + 0.36 * c) * line + lamps * (0.47 * warm + 0.78 * cold + 0.045 * tail)
    b = (0.044 + 0.145 * c**2) * line + lamps * (0.105 * warm + cold + 0.012 * tail)
    # Open-space lights live in actual built fabric and paved service areas.
    built = (cover == 50).astype("float32")
    apron = sat(0.38 * built + 0.65 * trade + 0.47 * near + 0.1 * minor)
    apron *= sat(day * 1.34 + detail * 2 + 0.3) * bluegreen * district
    dots = (0.0018 + 0.49 * micro**29 + 0.36 * lot**12) * (0.14 + 1.7 * patch**3)
    windows = apron * dots
    rolling = rail * rand(79) ** 21 * bluegreen * district * 0.53
    r += windows * (0.35 + block) + rolling * 0.64
    g += windows * (0.59 + 0.29 * block) + rolling * 0.85
    b += windows * (1.2 - 0.84 * block) + rolling
    # Low-luminance ground. A dark contact band separates buildings from pavement.
    surface = np.maximum(0.0, day + detail * 0.77 + 0.21 * slope)
    substrate = (0.00064 + 0.022 * surface**1.6) * (0.51 + 1.5 * district) * (0.55 + 0.65 * lot)
    substrate *= (1 - 0.67 * water) * (1 - 0.49 * rail)
    r += substrate * 0.65
    g += substrate * 0.82
    b += substrate * 1.47
    R, G, B, alpha = cv.split(p["architecture"])
    proximity = blur(alpha, min(6.0, max(1.0, 7 / m)))
    occ = 1 - 0.62 * proximity
    # Pools of reflected light by shopfronts and entrances.
    foyer = sat(proximity * 2) * bluegreen * (0.14 + 0.86 * built)
    rim = foyer * (0.001 + lot**9 * (0.07 + 1.93 * micro**5)) * (0.8 + trade * 2.2 + near * 3.1)
    rim *= district * style["buildings"]
    temperature = rand(82, 110)
    road = cv.merge(
        (
            (r + rim * (0.58 + 0.64 * temperature)) * occ,
            (g + rim * 0.77) * occ,
            (b + rim * (1.1 - 0.9 * temperature)) * occ,
        )
    )
    # Keep commercial roofs distinct even where the ground is brightest.
    light = (0.45 + 0.98 * patch) * (0.78 + 1.8 * trade + 1.5 * near) * district
    light *= style["buildings"] * (1 - water) * (1 - 0.57 * park)
    gain = light * 3.42 + 0.13 * (1 - water)
    R *= gain
    G *= gain
    B *= gain
    # Roof reflections, biased toward the adjacent boulevard.
    spec = (
        (0.005 + 0.022 * day + 0.04 * near) * alpha * (0.43 + 1.12 * block) * district * bluegreen
    )
    R += spec * (0.46 + near * 0.72)
    G += spec * 0.79
    B += spec * (1.23 - 0.3 * near)
    atrium = rand(89, 116) ** 8 * (0.09 + rand(90, 37) ** 2.5)
    hall = atrium * alpha * (0.13 + 2.75 * trade + 0.61 * near) * light * bluegreen
    # At facade scales broad saturated skylights would wash out vents and ridges.
    if m < 1.6:
        detail = min(1.0, (1.6 - m) / 0.55)
        hall *= 1 - detail * 0.95 + detail * 0.96 * lot**5
    R += hall * (0.28 + 1.24 * temperature)
    G += hall * (0.63 + 0.23 * temperature)
    B += hall * (1.32 - 0.98 * temperature)
    image = road * (1 - alpha)[:, :, None] + cv.merge((R, G, B))
    if "promenade" in p:
        from .waterfront import river_light

        river_light(image, p, field, water, alpha, day, density, style)
    return image, water


def nearby_bounce(near, day, patch, lot, trade):
    return near**2 * (0.015 + (0.35 + day + trade) * patch**4 * (0.06 + lot**5 * 2.8))


def photograph(rad, water, frame, field, style):
    scale = min(2.0, max(0.82, 5.2 / field.mpp))
    hot = np.minimum(rad, 11.0)
    pin = diffuse(hot, 0.64, 1)
    small = diffuse(hot, 1.48 * scale, 2)
    mid = diffuse(hot, 4.7 * scale, 4)
    air = diffuse(hot, 15.3 * scale, 8)
    hdr = (
        rad * 0.62
        + pin * 0.38
        + style["bloom"] * (pin * 0.17 + small * 0.116 + mid * 0.055 + air * 0.027)
    )
    x = field.x.astype("float32") / frame.width - 0.5
    y = field.y.astype("float32") / frame.height - 0.5
    filter_gain = 1 - 1.21 * (x[None, :] ** 2 + y[:, None] ** 2)
    hdr *= (style["exposure"] * filter_gain / (1 + 0.67 * air[:, :, 0]))[:, :, None]
    # Gradual shoulder retains the colour of bright windows and reflected sodium light.
    curve = sat(1.048 * (hdr / (hdr + 1.0)) ** 0.565)
    haze = field.noise(84, 950)
    offset = cv.merge((4.1 + 1.6 * haze, 7.0 + 2 * haze + water, 14.0 + 3.1 * haze + 5.8 * water))
    result = offset + (255 - offset) * curve
    result += 0.17 * np.clip(result - blur(result, 1.34), -30, 39)
    grain = field.noise(91) + field.noise(92) - 1
    result += grain[:, :, None] * style["grain"] * (0.78 + sat(result * 0.01))
    return np.clip(result + 0.5, 0, 255).astype("uint8")


def develop(planes, frame, seed, style, tile):
    # Same global lattice and generous halo as the original renderer.
    tile = max(128, int(tile) // 16 * 16)
    halo = 160
    result = np.empty((frame.height, frame.width, 3), np.uint8)
    meter = context(planes, frame)
    for y in range(0, frame.height, tile):
        for x in range(0, frame.width, tile):
            h, w = min(tile, frame.height - y), min(tile, frame.width - x)
            x0, y0 = max(0, x - halo), max(0, y - halo)
            x1, y1 = min(frame.width, x + w + halo), min(frame.height, y + h + halo)
            dh, dw = (-(y1 - y0)) % 8, (-(x1 - x0)) % 8
            p = {k: v[y0:y1, x0:x1] for k, v in planes.items() if k not in ("edge", "roof")}
            if dw or dh:
                p = {k: cv.copyMakeBorder(v, 0, dh, 0, dw, cv.BORDER_REFLECT) for k, v in p.items()}
            field = Field(x0, y0, x1 - x0 + dw, y1 - y0 + dh, seed, frame.mpp)
            u, v = np.meshgrid(
                (field.x.astype("float32") + 0.5) * (meter.shape[1] / frame.width) - 0.5,
                (field.y.astype("float32") + 0.5) * (meter.shape[0] / frame.height) - 0.5,
            )
            d = cv.remap(meter, u, v, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
            radiance, water = illuminate(p, field, d, style)
            display = photograph(radiance, water, frame, field, style)
            result[y : y + h, x : x + w] = display[y - y0 : y - y0 + h, x - x0 : x - x0 + w]
    return result
