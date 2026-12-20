"""Deterministic inspection: full-size roof crop, colour statistics and warnings."""

from pathlib import Path

import cv2 as cv
import numpy as np
from PIL import Image, PngImagePlugin


def crop_box(pixels, planes, focus=None):
    h, w = pixels.shape[:2]
    cw, ch = min(w, 1280), min(h, 720)
    if focus is None:
        # Find an area containing individual buildings plus bright streets. Work on a thumbnail.
        def pool(plane):
            return cv.resize(plane, (54, 36), interpolation=cv.INTER_AREA).astype("float32") / 255

        roof = pool(planes["roof"][:, :, 0])
        road = pool(planes["road"])
        tone = pool(cv.cvtColor(pixels, cv.COLOR_RGB2GRAY))
        score = np.sqrt(roof) * (1.1 - roof) + np.minimum(road * 3, 0.3) + 0.6 * tone
        score = cv.blur(score, (max(1, round(cw * 54 / w)), max(1, round(ch * 36 / h))))
        v, u = np.indices(score.shape, dtype="float32")
        x = (u + 0.5) / 54
        y = (v + 0.5) / 36
        score -= 0.65 * ((x - 0.5) ** 2 + (y - 0.5) ** 2)
        i, j = np.unravel_index(np.argmax(score), score.shape)
        focus = (float(x[i, j]), float(y[i, j]))
    a = int(np.clip(round(w * focus[0]) - cw // 2, 0, w - cw))
    b = int(np.clip(round(h * focus[1]) - ch // 2, 0, h - ch))
    return a, b, a + cw, b + ch


def review(path, manifest, planes, focus):
    with Image.open(path) as final:
        pixels = np.asarray(final)
        x, y, r, b = box = crop_box(pixels, planes, focus)
        out = Path(path).with_name(path.stem + "-detail.png")
        tags = PngImagePlugin.PngInfo()
        tags.add_itxt(
            "Description",
            "CityGlow, simulated lighting. Native crop.\n"
            + "\n".join(manifest["sources"]["credits"]),
        )
        final.crop(box).save(out, pnginfo=tags)
        hist = np.array(final.convert("L").histogram()).cumsum()
    notes = list(manifest["sources"]["warnings"])
    if not np.any(planes["road"]) and not np.any(planes["minor"]):
        notes.append("No mapped streets in frame. Verify centre, scope and data.")
    if not manifest.get("architecture", {}).get(
        "polygons", manifest["roof_polygons_with_overlaps"]
    ):
        notes.append("No visible building polygons. Check source coverage.")
    if manifest["meters_per_pixel"] > 5:
        notes.append(
            "A 20 m building occupies fewer than 4 pixels. For roof detail, render a smaller area."
        )
    if manifest["highlight_fraction"] > 0.01:
        notes.append("White clipping above 1%. Inspect exposure.")
    if notes:
        for note in notes:
            print("  Review ·", note)
    print(f"  Native detail · {out} · x={x}:{r} y={y}:{b}")
    return {
        "native_crop": out.name,
        "crop_box_xyxy": box,
        "luminance_p05_50_95_99": np.searchsorted(
            hist, hist[-1] * np.array([0.05, 0.5, 0.95, 0.99])
        ).tolist(),
        "notes": notes,
    }
