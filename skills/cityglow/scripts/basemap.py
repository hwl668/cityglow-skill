"""Find and inspect Sentinel-2 TCI candidates before spending time rendering a city."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import rasterio as rio
import requests
from cityglow.daylight import png
from cityglow.geo import Frame, locate, parse_size
from cityglow.net import HEADERS, digest
from cityglow.rasters import sentinel_url, subset
from cityglow.sources import read_json, write_json
from PIL import Image
from render import HERE, PRESETS
from shapely.geometry import box, shape

ENDPOINT = "https://earth-search.aws.element84.com/v1/search"


def rank(items, bounds, threshold):
    area = box(*bounds)
    valid = []
    for item in items:
        if not item.get("geometry"):
            continue
        key = item["id"]
        props = item["properties"]
        cloud = props.get("eo:cloud_cover")
        visual = item.get("assets", {}).get("visual", {})
        if cloud is None or not 0 <= cloud <= threshold or not visual.get("href"):
            continue
        try:
            url = sentinel_url(key)
        except (ValueError, IndexError):
            continue
        if url != visual["href"]:
            continue
        fraction = area.intersection(shape(item["geometry"])).area / area.area
        if fraction <= 0:
            continue
        valid.append(
            {
                "id": key,
                "date": props["datetime"][:10],
                "scene_cloud_pct": cloud,
                "coverage_pct": round(100 * fraction, 5),
                "full_frame": fraction >= 0.999999,
                "resolution_m": visual.get("gsd", props.get("gsd")),
                "tci": url,
                "thumbnail": item["assets"].get("thumbnail", {}).get("href"),
                "metadata": f"https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/{key}",
            }
        )
    return sorted(
        valid,
        key=lambda x: (
            not x["full_frame"],
            -x["coverage_pct"],
            x["scene_cloud_pct"],
            -int(x["date"].replace("-", "")),
        ),
    )


def search(frame, dates, cloud, top, cache, offline):
    bounds = frame.bounds("custom")
    params = {
        "collections": "sentinel-2-l2a",
        "bbox": ",".join(map(str, bounds)),
        "limit": 80,
        "query": json.dumps({"eo:cloud_cover": {"lte": cloud}}, separators=(",", ":")),
    }
    if dates:
        params["datetime"] = f"{dates[0]}T00:00:00Z/{dates[1]}T23:59:59Z"
    fingerprint = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:20]
    index = cache / "search" / (fingerprint + ".json")
    if offline:
        if not index.exists():
            raise FileNotFoundError("No cached STAC result for these exact search filters")
        payload = read_json(index)
        if isinstance(payload.get("matched"), int):
            payload["has_more"] = payload["matched"] > payload["examined"]
    else:
        response = requests.get(ENDPOINT, params=params, headers=HEADERS, timeout=(15, 45))
        response.raise_for_status()
        data = response.json()
        payload = {
            "request": response.url,
            "params": params,
            "retrieved_utc": datetime.now(UTC).isoformat(),
            "matched": data.get("numberMatched"),
            "examined": len(data["features"]),
            "has_more": (
                data["numberMatched"] > len(data["features"])
                if isinstance(data.get("numberMatched"), int)
                else any(x.get("rel") == "next" for x in data.get("links", []))
            ),
            "candidates": rank(data["features"], bounds, cloud),
        }
        index.parent.mkdir(parents=True, exist_ok=True)
        write_json(index, payload)
    return {
        **payload,
        "frame": asdict(frame),
        "bounds_wgs84": bounds,
        "candidates": payload["candidates"][:top],
    }


def inspect(item, bounds, cache, dest, offline):
    key = item["id"]
    if not key.isascii() or not key.replace("_", "").isalnum() or sentinel_url(key) != item["tci"]:
        raise ValueError("Unexpected STAC item")
    tif = dest / (key + ".tif")
    view = dest / (key + ".png")
    if offline and not tif.exists():
        raise FileNotFoundError(f"No cached chip {tif}. Omit --inspect or fetch online first.")
    if not offline:
        subset(item["tci"], key, bounds, cache, tif)
    with rio.open(tif) as geo:
        if geo.tags().get("source") != item["tci"]:
            raise ValueError("Mismatched source in cached chip")
        data = geo.read()
        item["nonblack_chip_pct"] = round(float(np.any(data != 0, axis=0).mean()) * 100, 3)
        item["chip_size"] = [geo.width, geo.height]
    png(
        Image.fromarray(np.moveaxis(data, 0, 2)),
        view,
        "Contains modified Copernicus Sentinel data ("
        + item["date"][:4]
        + ") · Sentinel-2 L2A / Element 84\n"
        + item["tci"],
    )
    item.update(
        geotiff=tif.relative_to(dest.parent).as_posix(),
        native_png=view.relative_to(dest.parent).as_posix(),
        sha256=digest(tif),
    )
    print("   ", view, "·", item["chip_size"], "· nonblack", item["nonblack_chip_pct"], "%")


def main():
    p = argparse.ArgumentParser(
        description="Search Earth Search STAC. No OSM download or night render."
    )
    group = p.add_mutually_exclusive_group()
    group.add_argument("--preset", choices=sorted(PRESETS))
    group.add_argument("--city")
    p.add_argument("--center", nargs=2, type=float, metavar=("LAT", "LON"))
    p.add_argument("--radius", type=float)
    p.add_argument("--resolution")
    p.add_argument("--angle", type=float)
    p.add_argument("--dates", nargs=2, type=date.fromisoformat, metavar=("FROM", "TO"))
    p.add_argument("--max-cloud", type=float, default=8.0)
    p.add_argument("--top", type=int, default=6)
    p.add_argument(
        "--inspect", type=int, default=0, help="Download the first N native chips for inspection"
    )
    p.add_argument("--cache", type=Path, default=Path(".cityglow/cache"))
    p.add_argument("--output", type=Path, default=Path("basemaps"))
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    if not (args.preset or args.city or args.center):
        p.error("Provide --preset, --city or --center")
    if (
        not 0 <= args.max_cloud <= 100
        or not 1 <= args.top <= 80
        or not 0 <= args.inspect <= args.top
    ):
        p.error("max-cloud 0–100, top 1–80, inspect 0–top")
    if args.dates and args.dates[0] > args.dates[1]:
        p.error("Start date after end date")
    config = read_json(HERE / "configs" / (PRESETS[args.preset] + ".json")) if args.preset else {}
    args.cache.mkdir(exist_ok=True, parents=True)
    name, lat, lon = locate(
        args.city or config.get("city", "custom"),
        args.center or config.get("center"),
        args.cache,
        args.offline,
    )
    w, h = parse_size(args.resolution or config.get("resolution", "4k"))
    radius = (
        args.radius
        if args.radius is not None
        else config.get("radius", 4.62 if name == "tunxi" else 15.0)
    )
    frame = Frame(
        lat,
        lon,
        w,
        h,
        float(radius),
        float(args.angle if args.angle is not None else config.get("angle", 0)),
    )
    results = search(frame, args.dates, args.max_cloud, args.top, args.cache, args.offline)
    args.output.mkdir(exist_ok=True, parents=True)
    listing = args.output / "candidates.json"
    bounds = results["bounds_wgs84"]
    token = hashlib.sha256(json.dumps(bounds).encode()).hexdigest()[:12]
    dest = args.output / token
    write_json(listing, results)
    print("WGS84", bounds, "·", results["examined"], "features examined ·", listing)
    for rank_no, item in enumerate(results["candidates"], 1):
        print(
            f"{rank_no}. {item['id']} · {item['date']} · scene cloud {item['scene_cloud_pct']:.5f}% · AOI coverage {item['coverage_pct']:.3f}%"
        )
        print("   ", item["tci"])
        if rank_no <= args.inspect:
            dest.mkdir(exist_ok=True)
            inspect(item, bounds, args.cache, dest, args.offline)
            write_json(listing, results)
    if not results["candidates"]:
        print("No matching imagery. Broaden the dates or raise --max-cloud.")
    if results["has_more"]:
        print("First page only. Narrow the date interval for a more complete comparison.")


if __name__ == "__main__":
    main()
