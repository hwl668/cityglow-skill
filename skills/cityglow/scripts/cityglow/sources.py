"""Local scene cache, acquisition and data provenance."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import pyproj
import rasterio as rio
import shapely

from .geo import PLACES
from .net import digest
from .rasters import prepare_rasters
from .vectors import prepare_osm, prepare_roofs

OSM_CREDIT = "© OpenStreetMap contributors · ODbL · https://www.openstreetmap.org/copyright"
EA_CREDIT = "Qian Shi et al. (2023), East Asian buildings, CC BY 4.0 · https://doi.org/10.5281/zenodo.8174931"
COVER_CREDIT = (
    "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) "
    "processed by ESA WorldCover consortium · CC BY 4.0 · https://doi.org/10.5281/zenodo.7254221"
)
DEM_CREDIT = (
    "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and "
    "Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved."
)


def read_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


def write_json(p, data):
    p = Path(p)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(p)


def versions():
    pkgs = [
        "osmnx",
        "osmium",
        "geopandas",
        "pyogrio",
        "rasterio",
        "shapely",
        "pyproj",
        "numpy",
        "opencv-python-headless",
    ]
    return {
        **{k: importlib.metadata.version(k) for k in pkgs},
        "GDAL (Rasterio)": rio.__gdal_version__,
        "GEOS": shapely.geos_version_string,
        "PROJ": pyproj.proj_version_str,
    }


def scene(cache, name, frame, local=None, offline=False, strict=False, verify=False, scene_id=None):
    bounds = frame.bounds(name)
    spec = PLACES.get(name, {})
    preset = spec.get("bbox") == bounds
    query = [bounds, frame.crs.to_epsg(), digest(local) if local else None]
    if scene_id and not (preset and scene_id == spec.get("sentinel")):
        # Pin to a new cache entry. Never silently return a different acquisition.
        preset = False
        bounds = frame.bounds("custom")
        query = [bounds, frame.crs.to_epsg(), query[2], scene_id]
    unique = hashlib.sha256(json.dumps(query).encode()).hexdigest()[:16]
    folder = cache / (name if preset and not local else "area-" + unique)
    raw = cache / "raw"
    raw.mkdir(exist_ok=True, parents=True)
    folder.mkdir(exist_ok=True, parents=True)
    index = folder / "sources.json"
    if index.exists():
        info = read_json(index)
        if offline or not info["warnings"]:
            for file, sha in info["files"].items():
                if not (folder / file).exists() or verify and digest(folder / file) != sha:
                    raise OSError(f"Missing or damaged input {file} in {folder}")
            if strict and info["warnings"]:
                raise RuntimeError(str(info["warnings"]))
            return folder, info
    if offline and not index.exists():
        raise FileNotFoundError(f"Scene not staged in {folder}. Run once without --offline.")
    print(f"Prepare {folder} · {frame.crs.to_string()}", flush=True)
    credits = [OSM_CREDIT]
    info = {
        "bounds_wgs84": bounds,
        "crs": frame.crs.to_string(),
        "credits": credits,
        "prepared_utc": datetime.now(UTC).isoformat(),
        "warnings": [],
        "files": {},
        "versions": versions(),
        "rasters": {},
        "geometry": "Intersects WGS84 extent, project to local UTM. Keep full features. "
        "Make valid only if invalid, no grid snapping. No spatial join. "
        "OSM keys: (element,id). East Asia keys: source fid. Render overlaps in raster space.",
    }
    if not (folder / "osm.json").exists() or not (folder / "osm.parquet").exists():
        meta = prepare_osm(raw, folder, frame.crs, bounds, spec.get("region"), local)
        write_json(folder / "osm.json", meta)
    info["osm"] = read_json(folder / "osm.json")

    def warning(where, exc):
        if strict:
            raise exc
        msg = f"{where}: {type(exc).__name__} {exc}"
        print("  WARNING ·", msg, flush=True)
        info["warnings"].append(msg)

    if spec.get("roofs"):
        try:
            if not (folder / "roofs.json").exists() or not (folder / "roofs.parquet").exists():
                meta = prepare_roofs(raw, folder, frame.crs, bounds, spec["roofs"])
                write_json(folder / "roofs.json", meta)
            info["roofs"] = read_json(folder / "roofs.json")
            credits.append(EA_CREDIT)
        except (OSError, ValueError, RuntimeError, KeyError, zipfile.BadZipFile) as err:
            warning("East Asian buildings", err)
    for kind in ("rgb", "cover", "dem"):
        try:
            entries = prepare_rasters(
                kind, folder, cache, bounds, scene_id or (spec.get("sentinel") if preset else None)
            )
            info["rasters"].update(entries)
        except (OSError, ValueError, RuntimeError, KeyError, rio.errors.RasterioError) as err:
            if kind == "rgb" and scene_id:
                raise
            warning(kind, err)
    for fn in sorted(folder.iterdir()):
        if fn.suffix in {".tif", ".parquet"} and ".tmp." not in fn.name:
            info["files"][fn.name] = digest(fn)
            if fn.suffix == ".tif" and fn.name not in info["rasters"]:
                with rio.open(fn) as src:
                    info["rasters"][fn.name] = src.tags().get("source", "")
    years = sorted({k.split("_")[3][:4] for k in info["rasters"] if k.startswith("rgb_S2")})
    if years:
        credits.append(
            "Contains modified Copernicus Sentinel data ("
            + ", ".join(years)
            + ") · Sentinel-2 L2A TCI / Element 84"
        )
    if any(k.startswith("cover_") for k in info["rasters"]):
        credits.append(COVER_CREDIT)
    if any(k.startswith("dem_") for k in info["rasters"]):
        credits.append(DEM_CREDIT)
    write_json(index, info)
    return folder, info
