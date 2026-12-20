"""Stage real OSM ways and polygons in metric GeoParquet once per area."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import geopandas as gpd
import osmium
import osmnx as ox
import pyogrio
from pyproj import Transformer
from shapely.geometry import box

from .net import digest, download, east_asia

TAGS = {
    "highway": True,
    "building": True,
    "waterway": True,
    "railway": True,
    "natural": ["water", "wetland", "wood", "scrub", "grassland", "heath", "bare_rock"],
    "water": True,
    "landuse": True,
    "leisure": ["park", "garden", "nature_reserve", "pitch", "stadium"],
    "amenity": ["university", "school", "hospital", "college", "marketplace", "parking"],
    "aeroway": ["apron", "runway", "taxiway", "terminal"],
    "shop": ["mall", "department_store"],
}
COLUMNS = [*TAGS, "tunnel", "bridge", "lanes", "name", "building:levels", "lit", "location"]


def osm_extract(pbf, bounds, folder):
    """Write a small XML snapshot with complete node and multipolygon references."""
    w, s, e, n = bounds
    ways = set()
    path = folder / "local.osm"
    source = osmium.FileProcessor(str(pbf)).with_locations()
    source = source.with_filter(osmium.filter.EntityFilter(osmium.osm.WAY | osmium.osm.RELATION))
    with osmium.BackReferenceWriter(str(path), str(pbf), overwrite=True) as out:
        for obj in source:
            if obj.is_way():
                if any(
                    p.location.valid() and w <= p.lon <= e and s <= p.lat <= n for p in obj.nodes
                ):
                    ways.add(obj.id)
                    if any(k in obj.tags for k in TAGS):
                        out.add_way(obj)
            elif (
                obj.tags.get("type") == "multipolygon"
                and any(k in obj.tags for k in TAGS)
                and any(m.ref in ways for m in obj.members if m.type == "w")
            ):
                out.add_relation(obj)
    print("  OSMnx ·", len(ways), "intersecting ways before tag filtering", flush=True)
    return ox.features_from_xml(path, tags=TAGS)


def audit(gdf):
    geom = gdf.geometry
    return {
        "count": len(geom),
        "null": int(geom.isna().sum()),
        "empty": int(geom.is_empty.sum()),
        "invalid": int((~geom.is_valid & geom.notna()).sum()),
        "z": int(geom.has_z.sum()),
        "m": int(geom.has_m.sum()),
        "types": {str(k): int(v) for k, v in geom.geom_type.value_counts().items()},
    }


def clean(gdf, crs, bounds):
    if gdf.crs is None:
        raise ValueError("No source CRS")
    before = audit(gdf)
    gdf = gdf.loc[gdf.geometry.notna() & ~gdf.geometry.is_empty].to_crs(4326)
    gdf = gdf.loc[gdf.geometry.intersects(box(*bounds))].to_crs(crs)
    invalid = ~gdf.geometry.is_valid
    if invalid.any():
        gdf.loc[invalid, "geometry"] = gdf.geometry[invalid].make_valid()
    gdf = gdf.loc[~gdf.geometry.is_empty & gdf.geometry.is_valid].copy()
    if not gdf.index.is_unique:
        raise ValueError("Repeated feature IDs")
    return gdf, {"read": before, "projected": audit(gdf)}


def save(gdf, dest):
    tmp = dest.with_suffix(".tmp.parquet")
    gdf.to_parquet(tmp, compression="zstd", schema_version="1.0.0")
    check = gpd.read_parquet(tmp, columns=["geometry"])
    if len(check) != len(gdf) or check.crs != gdf.crs:
        raise ValueError("GeoParquet verification failed")
    tmp.replace(dest)


def prepare_osm(raw, folder, crs, bounds, region=None, local=None):
    if local or region:
        if local:
            pbf = Path(local)
            source = pbf.name
        else:
            file = region + "-latest.osm.pbf"
            source = "https://download.geofabrik.de/asia/china/" + file
            pbf = raw / file
            if not pbf.exists():
                expected = download(source + ".md5", raw / (file + ".md5")).read_text().split()[0]
                download(source, pbf, expected)
        print("  OSM ·", pbf, flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            src = pbf
            if os.name == "nt" and not str(src).isascii():
                # libosmium on Windows requires a narrow path.
                src = Path(tmp) / "source.osm.pbf"
                shutil.copyfile(pbf, src)
            gdf = osm_extract(src, bounds, Path(tmp))
        meta = {
            "source": source,
            "sha256": digest(pbf),
            "parser": "osmium + OSMnx features_from_xml",
        }
    else:
        ox.settings.use_cache = True
        ox.settings.cache_folder = raw / "ox"
        ox.settings.http_user_agent = "CityGlow/1.0 local nightscape renderer"
        ox.settings.requests_timeout = 180
        gdf = ox.features_from_bbox(bounds, TAGS)
        meta = {"source": ox.settings.overpass_url, "parser": "OSMnx features_from_bbox"}
    gdf = gdf.loc[~gdf.geom_type.isin(["Point", "MultiPoint"])].copy()
    gdf = gdf.reindex(columns=COLUMNS + ["geometry"])
    for col in COLUMNS:
        gdf[col] = gdf[col].astype("string").fillna("")
    gdf, stats = clean(gdf, crs, bounds)
    meta.update(stats)
    meta["tags"] = {k: int((gdf[k] != "").sum()) for k in TAGS}
    if meta["tags"]["highway"] < 1:
        raise ValueError("No road features in selected area")
    save(gdf, folder / "osm.parquet")
    return meta


def prepare_roofs(raw, folder, crs, bounds, stem):
    shp = east_asia(raw, stem)
    info = pyogrio.read_info(shp)
    extent = Transformer.from_crs(4326, info["crs"], always_xy=True).transform_bounds(*bounds)
    local = gpd.read_file(shp, bbox=extent, columns=[], engine="pyogrio", fid_as_index=True)
    local.index.name = "fid"
    local, stats = clean(local, crs, bounds)
    save(local, folder / "roofs.parquet")
    return {
        "source": stem,
        "sha256": digest(shp),
        "source_crs": info["crs"],
        "features_in_file": info["features"],
        **stats,
    }
