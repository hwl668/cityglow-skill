"""Metric framing. All CLI centres are (latitude, longitude), GIS arrays are xy."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from affine import Affine
from pyproj import CRS, Transformer
from shapely.geometry import Point, Polygon, box

PLACES = {
    "hefei": {
        "center": (31.807, 117.270),
        "bbox": (117.036, 31.596, 117.501, 31.9998),
        "region": "anhui",
        "roofs": "China/Anhui/Hefei",
        "sentinel": "S2B_50SNA_20261007_0_L2A",
    },
    "tunxi": {
        "center": (29.711, 118.307),
        "bbox": (118.213, 29.64, 118.404, 29.783),
        "region": "anhui",
        "roofs": "China/Anhui/Huangshan",
        "sentinel": "S2C_50RPT_20260115_0_L2A",
    },
    "tianjin": {
        "center": (39.139, 117.196),
        "bbox": (117.003, 39.0002, 117.399, 39.295),
        "region": "tianjin",
        "roofs": "China/Tianjin/Tianjin",
        "sentinel": "S2A_50SNJ_20261007_0_L2A",
    },
}
ALIASES = {
    "屯溪": "tunxi",
    "屯溪区": "tunxi",
    "黄山市屯溪": "tunxi",
    "黄山市屯溪区": "tunxi",
    "合肥": "hefei",
    "合肥市": "hefei",
    "天津": "tianjin",
    "天津市": "tianjin",
}
SIZES = {"1080p": (1920, 1080), "4k": (3840, 2160), "8k": (7680, 4320)}


def parse_size(text):
    text = str(text).lower().replace("×", "x")
    if text in SIZES:
        return SIZES[text]
    if text.isdigit():
        return int(text), int(text)
    w, h = text.split("x")
    return int(w), int(h)


def locate(city, center, cache, offline):
    name = ALIASES.get(city, city.lower().strip())
    if center is not None:
        lat, lon = map(float, center)
        name = next(
            (k for k, p in PLACES.items() if box(*p["bbox"]).covers(Point(lon, lat))), "custom"
        )
    elif name in PLACES:
        lat, lon = PLACES[name]["center"]
    else:
        import osmnx as ox

        db = cache / "geocode.json"
        places = json.loads(db.read_text(encoding="utf-8")) if db.exists() else {}
        if name not in places:
            if offline:
                raise ValueError("Uncached city name. Set --center LAT LON or prepare online.")
            ox.settings.http_user_agent = "CityGlow/1.0 local nightscape renderer"
            ox.settings.cache_folder = cache / "ox"
            places[name] = ox.geocode(city)
            db.write_text(json.dumps(places, ensure_ascii=False, indent=2), encoding="utf-8")
        lat, lon = places[name]
    if not (-79 <= lat <= 83 and -179 < lon < 179):
        raise ValueError("Centre outside supported UTM area, use latitude then longitude.")
    return name, float(lat), float(lon)


@dataclass(frozen=True)
class Frame:
    lat: float
    lon: float
    width: int
    height: int
    radius: float
    angle: float

    def __post_init__(self):
        if not (0.3 <= self.radius <= 80 and math.isfinite(self.angle)):
            raise ValueError("Half the long side must be 0.3–80 km. Angle must be finite.")
        if not (min(self.width, self.height) >= 128 and max(self.width, self.height) <= 16384):
            raise ValueError("Each dimension must be 128–16384 pixels.")

    @property
    def crs(self):
        return CRS.from_epsg((32600 if self.lat >= 0 else 32700) + int((180 + self.lon) // 6) + 1)

    @property
    def mpp(self):
        return 2000 * self.radius / max(self.width, self.height)

    @property
    def affine(self):
        x, y = Transformer.from_crs(4326, self.crs, always_xy=True).transform(self.lon, self.lat)
        return (
            Affine.translation(x, y)
            @ Affine.rotation(self.angle)
            @ Affine.scale(self.mpp, -self.mpp)
            @ Affine.translation(-self.width / 2, -self.height / 2)
        )

    def footprint(self, pad_m=0):
        t, p = self.affine, pad_m / self.mpp
        return Polygon(
            [
                t @ (i, j)
                for i, j in (
                    (-p, -p),
                    (self.width + p, -p),
                    (self.width + p, self.height + p),
                    (-p, self.height + p),
                )
            ]
        )

    def bounds(self, name):
        tr = Transformer.from_crs(self.crs, 4326, always_xy=True)
        border = self.footprint(150).segmentize(1000)
        x, y = tr.transform(*border.exterior.xy)
        bounds = (min(x), min(y), max(x), max(y))
        if name in PLACES and box(*PLACES[name]["bbox"]).covers(box(*bounds)):
            return PLACES[name]["bbox"]
        return tuple(round(v, 5) for v in bounds)
