"""Export input evidence separately from the artistic rendering."""

import numpy as np
import rasterio as rio
from PIL import Image, PngImagePlugin

from .layers import raster_layer
from .net import digest


def png(view, dest, credit):
    tags = PngImagePlugin.PngInfo()
    tags.add_itxt("Description", credit)
    view.save(dest, pnginfo=tags, compress_level=4)


def daylight(folder, frame, out, info):
    """Include the native chips, a matched view, and a side-by-side presentation."""
    sources = []
    credit = "\n".join(info["credits"])
    for name, url in info["rasters"].items():
        if not name.startswith("rgb_"):
            continue
        src = folder / name
        if digest(src) != info["files"][name]:
            raise ValueError(f"Unverified scene file {src}")
        with rio.open(src) as geo:
            native = Image.fromarray(np.moveaxis(geo.read(), 0, 2))
            path = out.with_name(out.stem + "-" + src.stem[4:] + "-native.png")
            png(native, path, "Native RGB chip, no style transform.\n" + url + "\n" + credit)
            sources.append(
                {
                    "filename": name,
                    "source_url": url,
                    "native_png": path.name,
                    "raster_size": native.size,
                    "pixel_size": geo.res,
                    "crs": str(geo.crs),
                }
            )
    if not sources:
        print("  No RGB imagery available, skipping daytime export.")
        return {}
    day = Image.fromarray(raster_layer(folder, "rgb", frame))
    view = out.with_name(out.stem + "-day.png")
    png(day, view, "Daytime RGB reprojected to the output frame.\n" + credit)
    pair = out.with_name(out.stem + "-day-night.jpg")
    with Image.open(out) as night:
        if night.size != day.size:
            raise ValueError("Different image extents")
        day.thumbnail((1152, 1152), Image.Resampling.LANCZOS)
        thumb = night.resize(day.size, Image.Resampling.LANCZOS)
        comp = Image.new("RGB", (day.width * 2 + 6, day.height), (11, 17, 25))
        comp.paste(day, (0, 0))
        comp.paste(thumb, (day.width + 6, 0))
        comp.save(
            pair,
            quality=96,
            subsampling=0,
            comment=("Left: Sentinel-2 RGB. Right: simulated night.\n" + credit).encode("utf8"),
        )
    print("  Daytime evidence", sources, pair, flush=True)
    return {"sources": sources, "day": view.name, "comparison": pair.name}
