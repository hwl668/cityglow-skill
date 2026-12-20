"""Tile-local radiometry. Light transport is evaluated before display encoding."""

from __future__ import annotations

import math

import cv2 as cv
import numpy as np


def sat(x):
    return np.clip(x, 0.0, 1.0)


def blur(x, sigma):
    return cv.GaussianBlur(x, (0, 0), max(0.12, sigma), borderType=cv.BORDER_REFLECT)


def diffuse(x, sigma, step):
    """Work on a shared pyramid lattice. Interior tiles always begin on this lattice."""
    h, w = x.shape[:2]
    if step == 1:
        return blur(x, sigma)
    low = cv.resize(x, (w // step, h // step), interpolation=cv.INTER_AREA)
    return cv.resize(blur(low, sigma / step), (w, h), interpolation=cv.INTER_LINEAR)


def hashnoise(x, y, seed):
    # Spatial hash, so that the random field has no tile-size or execution-order dependence.
    a = (
        x.astype(np.uint32)[None, :] * np.uint32(0x9E3779B9)
        + y.astype(np.uint32)[:, None] * np.uint32(0x85EBCA77)
        + np.uint32(seed % 2**32)
    )
    a ^= a >> 16
    a *= np.uint32(0x7FEB352D)
    a ^= a >> 15
    a *= np.uint32(0x846CA68B)
    a ^= a >> 16
    return (a >> 8).astype(np.float32) * (1 / 16777216)


class Field:
    def __init__(self, x, y, w, h, seed, mpp):
        self.x = np.arange(x, x + w, dtype=np.int32)
        self.y = np.arange(y, y + h, dtype=np.int32)
        self.seed = seed
        self.mpp = mpp

    def noise(self, stream, metres=0):
        seed = self.seed + stream * 32771
        step = max(1, round(metres / self.mpp))
        if step == 1:
            return hashnoise(self.x, self.y, seed)
        x, y = self.x, self.y
        x0, y0 = x[0] // step - 2, y[0] // step - 2
        small = hashnoise(np.arange(x0, x[-1] // step + 4), np.arange(y0, y[-1] // step + 4), seed)
        u, v = np.meshgrid(
            (x - x0 * step).astype("float32") / step, (y - y0 * step).astype("float32") / step
        )
        return sat(cv.remap(small, u, v, cv.INTER_CUBIC))


def context(p, frame):
    """An area light meter derived from built land, roof density and local road activity."""
    size = max(1, frame.width // 8), max(1, frame.height // 8)

    def pool(plane):
        return cv.resize(plane, size, interpolation=cv.INTER_AREA).astype("float32") / 255

    roof = pool(p["roof"][:, :, 0])
    built = pool((p["cover"] == 50).astype("uint8") * 255)
    road = pool(p["road"]) + pool(p["minor"]) * 0.5
    land = pool(np.isin(p["zone"], [3, 4, 5, 6]).astype("uint8") * 255)
    a = 0.45 * built + 0.67 * roof + 0.22 * land + 1.45 * road
    a = 0.43 * blur(a, max(1, 160 / frame.mpp / 8)) + 0.57 * blur(a, max(2, 670 / frame.mpp / 8))
    return sat(a * 1.07)


def synthesize(p, frame, field, density, style):
    mpp = frame.mpp
    scale = np.clip(9 / mpp, 0.52, 2.8).item()
    noise = field.noise

    def plane(k):
        return p[k].astype("float32") * (1 / 255)

    z, c = p["zone"], p["cover"]
    water = blur(((z == 1) | (c == 80)).astype("float32"), 0.54)
    park = blur(((z == 2) | (c == 10) | (c == 90)).astype("float32"), 0.72)
    green = sat(park + 0.45 * (c == 40).astype("float32"))
    commercial = blur((z == 5).astype("float32"), 1.2 * scale)
    factory = blur((z == 4).astype("float32"), 1.2 * scale)
    campus = blur((z == 6).astype("float32"), 1.2 * scale)
    r, g, b = cv.split(plane("rgb"))
    day = 0.28 * r + 0.57 * g + 0.15 * b
    detail = day - blur(day, 1.9 * scale)
    ridge = sat(0.22 + day * 0.66 + detail * 3)
    metal = sat((b - r) * 3.2 + 0.15)
    live = (1 - water) * (1 - 0.92 * green)
    roof, gain, tint = cv.split(plane("roof"))
    edge = plane("edge")
    warm = sat((tint - 0.46 * roof) * 3.2 + 0.38 + 0.83 * (noise(7, 190) - 0.5) - factory * 0.29)
    block = noise(21, 210)
    patch = noise(11, 55)
    # Towers share the colour of their block but have different occupancy and shopfronts.
    cluster = noise(12, 530)
    activity = (
        (0.012 + 1.67 * density**2.55) * (0.18 + 2.50 * block**2.65) * (0.22 + 2.0 * cluster**2.2)
    )
    # Brighter mixed-use streets and the commercial side of an interchange.
    main = plane("road")
    nearby = sat(diffuse(main, 3.1 * scale, 2) * 6.5)
    artery = sat(diffuse(main, 9 * scale, 4) * 8.5)
    activity *= 0.73 + 0.95 * artery + 2.8 * nearby
    activity *= 1 + 1.8 * commercial - 0.15 * factory - 0.33 * campus
    facade = gain * gain * (0.16 * roof + 1.58 * edge) * (0.42 + 1.3 * ridge)
    echo = (c == 50).astype("float32") * (0.033 + 0.62 * np.maximum(detail, 0)) * (1 - 0.65 * roof)
    windows = noise(1)
    bulbs = 0.009 + 0.33 * windows**5 + 1.35 * windows**24
    lights = (facade + echo) * bulbs * activity * (0.08 + 2.7 * patch**3) * live
    # Blue cladding on wide roofs and a few compact, very bright white industrial lots.
    yard = sat((day - 0.39) * 2.2) * (0.09 + 0.91 * edge) * live
    lights += (
        yard
        * (0.005 + 4.3 * noise(15, 146) ** 12)
        * (0.31 + metal * 0.57)
        * (0.12 + 0.88 * density)
    )
    lights *= 8.1
    # Large roofs have broad, connected reflections instead of single-pixel flecks.
    lights += (
        (gain**3) * (0.38 + edge) * (0.28 + ridge) * live * noise(16, 120) ** 7 * activity * 21
    )
    # Bright, roof-aligned pools from large retail premises and station halls.
    halls = ridge**3 * (0.18 + 0.82 * edge) * (gain + 0.4 * echo) * live
    halls *= noise(46, 170) ** 12 * activity * (0.7 + 2.1 * commercial)
    lights += 13 * halls
    lights *= style["buildings"]
    blue = sat(0.96 * metal + 0.11 + factory * 0.05 + noise(18, 83) * 0.25)
    warm = sat(warm + 0.22 * nearby + 0.1 * noise(57, 720) - 0.055)
    red = lights * (0.84 - 0.75 * blue + warm * (0.48 + 0.75 * blue))
    grn = lights * (0.96 - 0.45 * blue - 0.3 * warm)
    blu = lights * (1 + blue * 0.37 - warm * (0.855 + 0.37 * blue))
    # Rare signs and very cold light patches are tied to occupied structures.
    signs = sat((noise(8, 95) - 0.984) * 49) * lights
    red += signs * 1.4
    blu *= 1 - sat(signs) * 0.65
    grn *= 1 - sat(signs) * 0.56
    del yard, echo, facade, lights, bulbs, gain, tint, blue, warm
    # Curved carriageways and ramps are emitted along their actual OSM centre lines.
    major, minor, rail = main, plane("minor"), plane("rail")
    bridge = blur(plane("bridge"), 0.85)
    through = sat(1 - water + bridge * 1.85)
    main = blur(major, 0.33 * scale)
    core = 9.7 * main**2.21
    hotspots = sat(diffuse(major, 2.1 * scale, 1) * 3.2) ** 3
    core *= 0.0012 + 1.54 * density**2.47 + 0.13 * bridge + 0.032 * main**2
    traffic = noise(28, 85)
    bulbs = noise(20)
    pulse = (0.24 + 2.44 * traffic**2.4) * (0.39 + 1.05 * bulbs**2 + 2.2 * bulbs**11)
    core *= pulse * (0.12 + 2.45 * noise(27, 770) ** 2.35) * through
    # Isolated lamp pools, exits and stop lines are much hotter than the carriageway.
    core *= (0.48 + 1.2 * ridge) * (0.42 + 1.15 * noise(43, 1600))
    core += hotspots * (0.11 + 1.5 * noise(30) ** 8) * (0.02 + density**2) * through
    pools = noise(36, 85) ** 5
    core += (
        (nearby**3.6) * (0.003 + 9 * pools * (0.17 + noise(32) ** 4 * 4.5)) * density**2.1 * through
    )
    core += cv.dilate(main, None) ** 2 * through * (0.005 + density) * pools**2 * 7
    side = (
        1.90 * minor**1.65 * (0.013 + 1.18 * density**1.6) * (0.015 + 4.2 * noise(35) ** 5) * live
    )
    roads = (core + side) * scale**0.65 * style["roads"]
    copper = 0.70 * noise(33, 440) + 0.18 * noise(34) + 0.12 * traffic
    red += roads
    grn += roads * (0.157 + 0.44 * copper) + side * 0.12
    blu += roads * (0.021 + 0.16 * copper**2) + side * 0.21
    # Tracks themselves are dark. Occasional cool fixtures pick out rail yards.
    points = rail * noise(39) ** 32 * live * density * 0.26
    red += points * 0.73
    grn += points * 0.81
    blu += points
    radiance = cv.merge((red, grn, blu))
    # Surface texture, with subdued relief, sediment and rooftop reflections.
    elev = blur(p["dem"].astype("float32"), max(0.65, scale))
    slope = cv.Sobel(elev, cv.CV_32F, 1, 0) - cv.Sobel(elev, cv.CV_32F, 0, 1)
    relief = np.clip(slope * (0.9 / mpp), -2.4, 2.4)
    surface = (day * 35 + detail * 47 + relief * 3.5) * (1 - 0.29 * water)
    surface *= (0.67 + 0.61 * density) * (1 - 0.30 * rail)
    surface += 3.3 * edge + 2.5 * roof + 1.9 * water * noise(58, 1800)
    surface = np.maximum(0, surface)
    base = cv.merge(
        (
            5 + surface * 0.93 - 2.5 * water,
            8 + surface * 0.97 - 0.5 * water,
            16 + surface * (1.32 + 0.21 * metal) + 6 * water,
        )
    )
    return radiance, base


def expose(light, base, frame, field, style):
    scale = min(2.35, max(0.72, 9 / frame.mpp))
    # Approximate the aperture PSF and atmospheric scattering on a Gaussian pyramid.
    hot = np.minimum(light, 12)
    small = diffuse(hot, 0.72 * scale, 1)
    medium = diffuse(hot, 2.2 * scale, 2)
    wide = diffuse(hot, 6.5 * scale, 4)
    veil = diffuse(hot, 18 * scale, 8)
    light = 0.56 * light + 0.44 * small
    light += style["bloom"] * (0.12 * small + 0.076 * medium + 0.039 * wide + 0.014 * veil)
    exposure = style["exposure"] / (1 + 0.48 * veil[:, :, 0])
    # A soft lens falloff is fixed to the entire frame, not the individual tile.
    dx = field.x.astype("float32") / frame.width - 0.5
    dy = field.y.astype("float32") / frame.height - 0.5
    vignette = 1 - 0.95 * (dx[None, :] ** 2 + dy[:, None] ** 2)
    light *= (exposure * vignette)[:, :, None]
    mapped = np.minimum(1.0, 1.048 * (light / (light + 1)) ** 0.62)
    ambient = base * (0.67 + 0.33 * vignette[:, :, None])
    display = ambient + (255 - ambient) * mapped
    # Mild local contrast after the shoulder, with a cap to avoid hard black outlines.
    sharp = np.clip(display - blur(display, 1.08), -24, 56)
    display += 0.19 * sharp
    grain = (field.noise(53) + field.noise(54) - 1) * style["grain"]
    display += grain[:, :, None] * (1 + sat(display * 0.01))
    return np.clip(display + 0.5, 0, 255).astype("uint8")


def render(planes, frame, seed, style, tile=1024):
    """The compact integer maps are mmap'ed, only one haloed HDR tile lives in RAM."""
    tile = max(128, int(tile) // 16 * 16)
    halo = 16 * math.ceil((76 * min(2.35, max(0.72, 9 / frame.mpp)) + 16) / 16)
    out = np.empty((frame.height, frame.width, 3), np.uint8)
    meter = context(planes, frame)
    for y in range(0, frame.height, tile):
        for x in range(0, frame.width, tile):
            h = min(tile, frame.height - y)
            w = min(tile, frame.width - x)
            x0, y0 = max(0, x - halo), max(0, y - halo)
            x1, y1 = min(frame.width, x + w + halo), min(frame.height, y + h + halo)
            # Reflect only at the physical edge. Round up to the pyramid stride.
            dh, dw = (-(y1 - y0)) % 8, (-(x1 - x0)) % 8
            data = {k: v[y0:y1, x0:x1] for k, v in planes.items()}
            if dh or dw:
                data = {
                    k: cv.copyMakeBorder(v, 0, dh, 0, dw, cv.BORDER_REFLECT)
                    for k, v in data.items()
                }
            field = Field(x0, y0, x1 - x0 + dw, y1 - y0 + dh, seed, frame.mpp)
            u, v = np.meshgrid(
                (field.x.astype("float32") + 0.5) * (meter.shape[1] / frame.width) - 0.5,
                (field.y.astype("float32") + 0.5) * (meter.shape[0] / frame.height) - 0.5,
            )
            density = cv.remap(meter, u, v, cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
            light, base = synthesize(data, frame, field, density, style)
            display = expose(light, base, frame, field, style)
            out[y : y + h, x : x + w] = display[y - y0 : y - y0 + h, x - x0 : x - x0 + w]
    return out
