"""Download only complete COG blocks touching a WGS84 rectangle; decode locally."""

from __future__ import annotations

import math
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import rasterio as rio
import requests
from rasterio.warp import transform_bounds
from rasterio.windows import Window, from_bounds
from shapely.geometry import box, shape

from .net import HEADERS, byte_range, ranges


def subset(url, key, bounds, cache, dest):
    if dest.exists():
        return dest
    folder = cache / "blocks" / key
    folder.mkdir(exist_ok=True, parents=True)
    header = folder / "header"
    if not header.exists():
        header.write_bytes(byte_range(url, 0, 131072)[0])
    # TIFF directory and native tile offsets fit in the COG prefix for these three products.
    with rio.open(header, driver="GTiff") as meta:
        if (
            not meta.crs
            or meta.count not in (1, 3)
            or meta.profile.get("interleave") == "band"
            and meta.count > 1
        ):
            raise ValueError("Unsupported COG metadata")
        iw = from_bounds(*transform_bounds(4326, meta.crs, *bounds), transform=meta.transform)
        x0, y0 = max(0, math.floor(iw.col_off) - 3), max(0, math.floor(iw.row_off) - 3)
        x1 = min(meta.width, math.ceil(iw.col_off + iw.width) + 3)
        y1 = min(meta.height, math.ceil(iw.row_off + iw.height) + 3)
        if x1 <= x0 or y1 <= y0:
            raise ValueError("No raster overlap")
        window = Window(x0, y0, x1 - x0, y1 - y0)
        chunks = []
        for (j, i), b in meta.block_windows(1):
            if not rio.windows.intersect(window, b):
                continue
            start = int(meta.get_tag_item(f"BLOCK_OFFSET_{i}_{j}", "TIFF", bidx=1) or 0)
            size = int(meta.get_tag_item(f"BLOCK_SIZE_{i}_{j}", "TIFF", bidx=1) or 0)
            if start and size:
                chunks.append((start, start + size))
    if not chunks:
        raise ValueError("Empty TIFF directory")
    missing = [
        (a, b)
        for a, b in chunks
        if not (folder / str(a)).is_file() or (folder / str(a)).stat().st_size != b - a
    ]
    # Adjacent small blocks (WorldCover) share a single request.
    runs = []
    for a, b in sorted(missing):
        if runs and a - runs[-1][1] < 64 and b - runs[-1][0] < 4_200_000:
            runs[-1] = runs[-1][0], b
        else:
            runs.append((a, b))
    print(
        f"  {key}: {len(chunks)} blocks, fetch {sum(b - a for a, b in runs) / 1e6:.1f} MB",
        flush=True,
    )
    for start, data in ranges(url, runs):
        for a, b in missing:
            if start <= a and b <= start + len(data):
                (folder / str(a)).write_bytes(data[a - start : b - start])
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        staged = Path(tmp) / "sparse.tif"
        with staged.open("wb") as f:
            f.write(header.read_bytes())
            for a, b in chunks:
                f.seek(a)
                f.write((folder / str(a)).read_bytes())
        with rio.open(staged, driver="GTiff") as src:
            pixels = src.read(window=window)
            temp = dest.with_suffix(".tmp.tif")
            with rio.open(
                temp,
                "w",
                driver="GTiff",
                width=window.width,
                height=window.height,
                count=src.count,
                crs=src.crs,
                transform=src.window_transform(window),
                dtype=src.dtypes[0],
                tiled=True,
                compress="deflate",
                nodata=src.nodata,
            ) as out:
                out.write(pixels)
                out.update_tags(source=url)
            temp.replace(dest)
    return dest


def sentinel_url(item):
    _platform, tile, date, *_ = item.split("_")
    return (
        "https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/"
        f"{int(tile[:2])}/{tile[2]}/{tile[3:]}/{date[:4]}/{int(date[4:6])}/{item}/TCI.tif"
    )


def find_sentinel(bounds):
    url = "https://earth-search.aws.element84.com/v1/search"
    params = {
        "collections": "sentinel-2-l2a",
        "bbox": ",".join(map(str, bounds)),
        "limit": 80,
        "query": '{"eo:cloud_cover":{"lt":8}}',
    }
    r = requests.get(url, params=params, headers=HEADERS, timeout=35)
    r.raise_for_status()
    target = box(*bounds)
    left = target
    candidates = [
        f
        for f in r.json()["features"]
        if urlparse(f["assets"]["visual"]["href"]).hostname
        == "sentinel-cogs.s3.us-west-2.amazonaws.com"
    ]
    for _ in range(6):
        if left.is_empty or not candidates:
            break

        def score(f, left=left):
            area = shape(f["geometry"]).intersection(left).area
            return area * (1 - 0.007 * f["properties"]["eo:cloud_cover"])

        best = max(candidates, key=score)
        if score(best) <= 0:
            break
        yield best["id"], best["assets"]["visual"]["href"]
        left = left.difference(shape(best["geometry"]))
        candidates.remove(best)


def grid(bounds, step):
    west, south, east, north = bounds
    for lat in range(math.floor(south / step) * step, math.ceil(north / step) * step, step):
        for lon in range(math.floor(west / step) * step, math.ceil(east / step) * step, step):
            yield (
                f"{'N' if lat >= 0 else 'S'}{abs(lat):02}",
                f"{'E' if lon >= 0 else 'W'}{abs(lon):03}",
            )


def raster_sources(kind, bounds, sentinel):
    if kind == "rgb":
        if sentinel:
            yield sentinel, sentinel_url(sentinel)
        else:
            yield from find_sentinel(bounds)
    elif kind == "dem":
        for y, x in grid(bounds, 1):
            name = f"Copernicus_DSM_COG_10_{y}_00_{x}_00_DEM"
            yield name, f"https://copernicus-dem-30m.s3.amazonaws.com/{name}/{name}.tif"
    elif kind == "cover":
        for y, x in grid(bounds, 3):
            name = f"ESA_WorldCover_10m_2021_v200_{y}{x}_Map"
            yield (
                name,
                f"https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/{name}.tif",
            )


def prepare_rasters(kind, folder, cache, bounds, sentinel):
    files = {}
    for key, url in raster_sources(kind, bounds, sentinel):
        path = folder / f"{kind}_{key}.tif"
        subset(url, key, bounds, cache, path)
        files[path.name] = url
    if not files:
        raise ValueError("No matching imagery")
    return files
