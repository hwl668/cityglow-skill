"""CityGlow command line. Run from the project directory or pass explicit paths."""

import argparse
import math
import re
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import cv2 as cv
import numpy as np
from cityglow.geo import Frame, locate, parse_size
from cityglow.layers import bake
from cityglow.net import digest
from cityglow.optics import render
from cityglow.sources import read_json, scene, versions, write_json
from PIL import Image, PngImagePlugin

HERE = Path(__file__).resolve().parent
PRESETS = {
    "tunxi": "tunxi",
    "sanjiangkou": "sanjiangkou",
    "tunxi-portrait": "tunxi-portrait",
    "hefei": "hefei-buildings",
    "swan": "swan",
    "oldtown": "oldtown",
    "tianjin": "tianjin",
    "hefei-wide": "widescreen",
}
DEFAULTS = {
    "city": "合肥",
    "center": None,
    "radius": 15.0,
    "angle": 0.0,
    "resolution": "4K",
    "seed": 314159,
    "tile": 1280,
    "cache": ".cityglow/cache",
    "draft": False,
    "scene_id": None,
    "daylight": False,
    "basic": False,
    "focus": None,
    "output": None,
    "pbf": None,
    "preview": True,
    "offline": False,
    "verify": False,
    "strict": False,
    "prepare": False,
    "rebuild": False,
    "architecture": False,
    "riverfront": False,
    "infill": False,
    "tilt": 0.0,
    "samples": 3,
    "roads": 1.0,
    "buildings": 1.0,
    "exposure": 1.0,
    "bloom": 1.0,
    "grain": 1.85,
}
STYLE = ("roads", "buildings", "exposure", "bloom", "grain")


def parse_args():
    p = argparse.ArgumentParser(
        description="CityGlow | GIS nightscape · 参数详见 README",
        argument_default=argparse.SUPPRESS,
    )
    origin = p.add_mutually_exclusive_group()
    origin.add_argument("--preset", choices=sorted(PRESETS), help="内置构图和风格")
    origin.add_argument("--config", help="JSON single render")
    p.add_argument("--draft", action="store_true", help="按目标比例试渲染，最长 1440 像素")
    p.add_argument("--basic", action="store_true", help="只用基础渲染，无需编译器")
    p.add_argument(
        "--focus",
        nargs=2,
        type=float,
        metavar=("X", "Y"),
        help="局部图中心在全图的位置，0 到 1，左上为原点",
    )
    p.add_argument("--scene-id", help="固定使用 search 返回的 Sentinel-2 L2A 影像 ID")
    p.add_argument(
        "--daylight", action="store_true", help="输出底图原始 RGB、同范围白天图与昼夜对照"
    )
    p.add_argument("--batch", help="JSON with defaults and a jobs array")
    p.add_argument("--city", help="城市名，默认合肥")
    p.add_argument("--center", nargs=2, type=float, metavar=("LAT", "LON"), help="WGS84 纬度 经度")
    p.add_argument("--radius", type=float, help="画面长边的一半，单位 km")
    p.add_argument("--resolution", help="1080p / 4k / 8k / WIDTHxHEIGHT / 4096 (square)")
    p.add_argument("--angle", type=float, help="地图顺时针旋转，单位度")
    p.add_argument("--seed", type=int)
    p.add_argument("--tilt", type=float, help="建筑模式下的屋顶偏移角 0–28°，0 表示正俯视")
    p.add_argument("--samples", type=int, choices=range(2, 6), help="建筑模式每个像素单轴采样数")
    p.add_argument("--tile", type=int, help="HDR tile width and height, rounded down to 16px")
    p.add_argument("--cache", help="本地数据目录")
    p.add_argument("--output", help="输出 PNG 或 JPG 路径")
    p.add_argument("--pbf", help="本地 OSM PBF 文件，优先于网络源")
    for key in STYLE:
        p.add_argument("--" + key, type=float)
    for key, help_text in {
        "infill": "根据建成区卫星亮斑估计缺失的屋面，需要 --architecture",
        "riverfront": "强调滨河步道、桥梁和水面反光，需要 --architecture",
        "architecture": "沿建筑轮廓渲染屋面及灯光，需要 C++17 编译器 g++",
        "offline": "禁止网络和地理编码请求，只读已备好的场景",
        "verify": "核对场景内全部预处理文件的 SHA-256",
        "strict": "缺少任一已选数据源时报错",
        "preview": "额外导出小尺寸 JPG 预览",
        "prepare": "只准备数据，不渲染",
        "rebuild": "重新栅格化，保留源数据",
    }.items():
        p.add_argument("--" + key, action="store_true", help=help_text)
    args = vars(p.parse_args())
    if not args:
        p.print_help()
        raise SystemExit(0)
    preset = args.pop("preset", None)
    if preset and any(k in args for k in ("city", "batch")):
        p.error("Choose a preset, a city or a batch. Override a preset centre with --center.")
    base = (
        read_json(HERE / "configs" / (PRESETS[preset] + ".json"))
        if preset
        else read_json(args.pop("config"))
        if "config" in args
        else {}
    )
    batch = "batch" in args
    spec = read_json(args.pop("batch")) if "batch" in args else {"jobs": [{}]}
    jobs = [{**DEFAULTS, **base, **spec.get("defaults", {}), **job, **args} for job in spec["jobs"]]
    if not jobs:
        p.error("Empty batch")
    for job in jobs:
        if job["scene_id"] is not None and not re.fullmatch(
            r"S2[A-Z]_\d{2}[A-Z]{3}_\d{8}_\d+_L2A", job["scene_id"], re.ASCII
        ):
            p.error("Invalid --scene-id. Copy the exact ID from search.")
        if job["basic"]:
            job.update(architecture=False, tilt=0.0, infill=False, riverfront=False)
        if job["focus"] is not None and (
            len(job["focus"]) != 2 or not all(0 <= c <= 1 for c in job["focus"])
        ):
            p.error("Focus needs X and Y in [0,1]")
        if (
            "radius" not in args
            and not base
            and job["city"].strip().lower()
            in ("屯溪", "屯溪区", "黄山市屯溪", "黄山市屯溪区", "tunxi")
            and not batch
        ):
            job["radius"] = 4.62
        extra = job.keys() - DEFAULTS.keys()
        if extra:
            p.error("Unknown options: " + ", ".join(sorted(extra)))
        if not (128 <= job["tile"] <= 4096 and 0 <= job["seed"] < 2**63):
            p.error("tile 128–4096, seed 0–2^63-1")
        if not 0 <= job["tilt"] <= 28 or job["samples"] not in range(2, 6):
            p.error("Expected --tilt 0–28, --samples 2–5")
        if (job["tilt"] or job["riverfront"] or job["infill"]) and not job["architecture"]:
            p.error("--tilt, --riverfront and --infill require --architecture")
        if any(not (math.isfinite(job[k]) and 0 <= job[k] <= 50) for k in STYLE):
            p.error("Expected nonnegative finite style values up to 50")
    if len(jobs) > 1 and not all(j["prepare"] for j in jobs):
        paths = [Path(j["output"]).resolve().with_suffix("") for j in jobs if j["output"]]
        if len(paths) != len(jobs) or len(set(paths)) != len(jobs):
            p.error("Give each batch job a unique output stem. Do not override all with --output.")
    return jobs


def save_image(path, pixels, manifest, preview):
    path.parent.mkdir(exist_ok=True, parents=True)
    img = Image.fromarray(pixels)
    credit = "CityGlow · Procedural night lighting, not an observation.\n" + "\n".join(
        manifest["sources"]["credits"]
    )
    temp = path.with_name(path.stem + ".writing" + path.suffix)
    if path.suffix.lower() == ".png":
        tags = PngImagePlugin.PngInfo()
        tags.add_itxt("Description", credit)
        tags.add_itxt("Software", "CityGlow 2.0" if "architecture" in manifest else "CityGlow 1.0")
        img.save(temp, pnginfo=tags, compress_level=4)
    else:
        img.save(temp, quality=96, subsampling=0, comment=credit.encode("utf-8"))
    with Image.open(temp) as check:
        if check.size != img.size or check.mode != "RGB":
            raise ValueError("Unexpected file dimensions or colour mode")
        check.verify()
    temp.replace(path)
    manifest["image_sha256"] = digest(path)
    if preview:
        small = img.copy()
        small.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
        small.save(
            path.with_name(path.stem + "-preview.jpg"),
            quality=94,
            subsampling=0,
            comment=credit.encode("utf-8"),
        )


def run(job):
    tic = time.perf_counter()
    cache = Path(job["cache"])
    cache.mkdir(parents=True, exist_ok=True)
    name, lat, lon = locate(job["city"], job["center"], cache, job["offline"])
    w, h = parse_size(job["resolution"])
    frame = Frame(lat, lon, w, h, float(job["radius"]), float(job["angle"]))
    if job["draft"] and max(w, h) > 1440:
        factor = 1440 / max(w, h)
        w, h = round(factor * w), round(factor * h)
        if min(w, h) < 128:
            raise ValueError(
                "Aspect too narrow for draft. Choose a less elongated view or omit --draft."
            )
        frame = Frame(lat, lon, w, h, frame.radius, frame.angle)
    slug = re.sub(r"[^\w.-]+", "-", name)
    if job["architecture"]:
        slug += "-architecture"
    out = Path(job["output"] or f"output/{slug}-{w}x{h}.png")
    if job["draft"]:
        out = out.with_name(out.stem + "-draft" + out.suffix)
    if out.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        raise ValueError("Choose .png or .jpg")
    print(f"{name} · {w}×{h} · {frame.mpp:.2f} m/px · {frame.angle:g}°", flush=True)
    folder, info = scene(
        cache,
        name,
        frame,
        job["pbf"],
        job["offline"],
        job["strict"],
        job["verify"],
        job["scene_id"],
    )
    if job["scene_id"]:
        key = "rgb_" + job["scene_id"] + ".tif"
        if key not in info["rasters"]:
            raise ValueError("Selected image is missing in this scene. Try a new cache.")
        from cityglow.layers import raster_layer

        probe = (
            Frame(lat, lon, 512, max(128, round(512 * h / w)), frame.radius, frame.angle)
            if min(w, h) / max(w, h) >= 0.25
            else frame
        )
        sample = raster_layer(folder, "rgb", probe)
        if (sample.max(axis=2) == 0).mean() > 0.005:
            raise ValueError(
                "This scene has gaps in the selected frame. Choose a full-coverage item, reduce the area, or use the automatic mosaic."
            )
    if job["prepare"]:
        print(folder / "sources.json", flush=True)
        return
    planes, meta = bake(folder, frame, job["seed"], job["rebuild"])
    style = {k: float(job[k]) for k in STYLE}
    print(
        f"  {meta['osm_features']:,} OSM features · {meta['roof_polygons']:,} roof polygons"
        f" · tile {job['tile'] // 16 * 16}",
        flush=True,
    )
    if job["architecture"]:
        from cityglow.architecture import architecture
        from cityglow.streetlight import develop, fixtures

        planes["architecture"], building_info = architecture(
            folder,
            frame,
            planes,
            job["seed"],
            float(job["tilt"]),
            int(job["samples"]),
            job["infill"],
        )
        planes["fixtures"] = fixtures(folder, frame, job["seed"])
        if job["riverfront"]:
            from cityglow.waterfront import promenade

            planes["promenade"] = promenade(folder, frame)
            building_info["riverfront"] = True
        pixels = develop(planes, frame, job["seed"], style, job["tile"])
    else:
        pixels = render(planes, frame, job["seed"], style, job["tile"])
    summary = {
        "frame": asdict(frame),
        "crs": frame.crs.to_string(),
        "pixel_to_map": list(frame.affine)[:6],
        "meters_per_pixel": frame.mpp,
        "seed": job["seed"],
        "style": style,
        "tile": job["tile"] // 16 * 16,
        "osm_features": meta["osm_features"],
        "roof_polygons_with_overlaps": meta["roof_polygons"],
        "sources": info,
        "versions": versions(),
        "rendered_utc": datetime.now(UTC).isoformat(),
        "generation": "Orthographic artwork. Night emissions are simulated.",
        "highlight_fraction": float(np.mean((pixels >= 254).all(axis=2))),
    }
    if job["architecture"]:
        summary["architecture"] = building_info
        summary["generation"] = (
            "Oblique buildings on an orthographic ground plane. "
            if job["tilt"]
            else "Orthographic artwork. "
        ) + "Roof materials and night emissions are simulated. Missing heights are estimated."
    from cityglow.review import review

    summary["draft"] = bool(job["draft"])
    summary["requested_resolution"] = job["resolution"]
    save_image(out, pixels, summary, job["preview"])
    del pixels
    summary["review"] = review(out, summary, planes, job["focus"])
    if job["daylight"]:
        from cityglow.daylight import daylight

        summary["daylight"] = daylight(folder, frame, out, info)
    write_json(out.with_suffix(".json"), summary)
    print(
        f"  {out} · {time.perf_counter() - tic:.1f}s · {summary['image_sha256'][:12]}", flush=True
    )


if __name__ == "__main__":
    cv.setNumThreads(5)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    for task in parse_args():
        run(task)
