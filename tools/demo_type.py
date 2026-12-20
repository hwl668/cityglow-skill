"""Premultiplied text sprites at twice the delivery scale."""

import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

WHITE = (250, 247, 239, 255)
WARM = (255, 202, 121, 255)
SOFT = (218, 231, 241, 237)
K = 2


def face(name, size):
    paths = {
        "serif": [
            "NotoSerifSC-VF.ttf",
            "simsun.ttc",
            "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        ],
        "sans": [
            "msyh.ttc",
            "NotoSansSC-VF.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        ],
        "text": ["bahnschrift.ttf", "arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
        "brand": [
            "segoeuisb.ttf",
            "arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ],
    }
    for f in paths[name]:
        try:
            file = Path(os.environ.get("CITYGLOW_FONTS", "C:/Windows/Fonts")) / f
            font = ImageFont.truetype(str(file), K * size, index=2 if "CJK-" in f else 0)
            if f == "NotoSerifSC-VF.ttf":
                font.set_variation_by_axes([560])
            return font
        except OSError:
            pass
    raise RuntimeError(
        "Set CITYGLOW_FONTS to a directory with the required Latin and Chinese fonts."
    )


class Sign:
    def __init__(self, w, h):
        self.img = Image.new("RGBA", (w * K, h * K))
        self.pen = ImageDraw.Draw(self.img)

    def line(self, pts, color=WHITE, w=1.5):
        self.pen.line(
            [(round(x * K), round(y * K)) for x, y in pts],
            fill=color,
            width=round(w * K),
            joint="curve",
        )

    def oval(self, x, y, u, v, color=WHITE, w=1, fill=None):
        self.pen.ellipse(
            tuple(round(z * K) for z in (x - u, y - v, x + u, y + v)),
            fill=fill,
            outline=color,
            width=round(w * K),
        )

    def text(self, x, y, label, f, size, spacing=0, col=WHITE):
        font = face(f, size)
        for ch in label:
            self.pen.text((round(x * K), round(y * K)), ch, font=font, fill=col, anchor="lm")
            x += font.getlength(ch) / K + spacing
        return x

    def sprite(self, ctx):
        buf = self.img.convert("RGBa")
        tex = ctx.texture(buf.size, 4, buf.tobytes())
        tex.build_mipmaps()
        return (tex, buf.width / K, buf.height / K)


def make(ctx):
    bank = {}

    def put(name, card):
        if name != "focus":
            pad = 40
            raw = card.img
            canvas = Image.new("RGBA", (raw.width + pad * K * 2, raw.height + pad * K * 2))
            canvas.paste(raw, (pad * K, pad * K))
            alpha = canvas.getchannel("A")
            base = Image.new("RGBA", canvas.size, (3, 11, 23, 0))
            strength = 1.05 if name.startswith("pin") else 0.58
            shadow = alpha.filter(ImageFilter.MaxFilter(11)).filter(ImageFilter.GaussianBlur(3 * K))
            far = alpha.filter(ImageFilter.GaussianBlur(10 * K))
            mask = strength * (
                np.array(shadow, dtype=np.float32) * 0.98 + np.array(far, dtype=np.float32) * 2.3
            )
            base.putalpha(Image.fromarray(np.clip(mask, 0, 230).astype("uint8")))
            card.img = Image.alpha_composite(base, canvas)
        bank[name] = card.sprite(ctx)

    logo = Sign(296, 75)
    logo.oval(30, 36, 24, 24, WARM, 2.1)
    logo.oval(30, 36, 10, 24, WARM, 1.6)
    logo.line([(6, 36), (54, 36)], WARM, 1.7)
    logo.oval(30, 36, 24, 9.4, WARM, 1.4)
    logo.oval(46, 21, 6.3, 6.3, WHITE, 1, WHITE)
    logo.text(73, 33, "CityGlow", "brand", 40, -1.3)
    put("logo", logo)
    loc = Sign(380, 44)
    loc.text(12, 21, "29°42'35\" N    118°18'25\" E", "text", 24, 1.7, SOFT)
    put("loc", loc)
    for i, (title, tag) in enumerate(
        [
            ("屯溪入夜", "TUNXI    /    HUANGSHAN"),
            ("选取卫星影像", "SENTINEL-2    /    2026.01.15"),
            ("提取地形与水系", "ELEVATION    /    WATER"),
            ("勾勒道路与楼群", "STREETS    /    BUILDINGS"),
            ("点亮沿江街区", "LIGHTING    /    HDR"),
        ]
    ):
        card = Sign(790, 200)
        lead = 74 if not i else 58
        card.line([(5, 23), (lead, 23)], WARM, 2.6)
        card.text(lead + 20, 23, tag, "text", 25 if not i else 22, 3.3, WARM)
        card.text(
            0, 115 if not i else 101, title, "serif", 110 if not i else 77, 14 if not i else 6
        )
        put("title" + str(i), card)
    for i, label in enumerate(["镇海桥", "屯溪老街"]):
        pin = Sign(312, 140)
        x = 284 if i == 0 else 28
        sign = -1 if i == 0 else 1
        pin.oval(x, 117, 6, 6, WHITE, 1, WARM)
        pin.oval(x, 117, 13, 13, WARM, 1.4)
        a = x + sign * 65
        pin.line([(x, 102), (x, 72), (a, 29), (a + sign * 15, 29)], WARM, 1.8)
        pin.text(a + 25 if i else a - 143, 27, label, "sans", 37, 3, WHITE)
        put("pin" + str(i), pin)
    for n in range(1, 5):
        label = Sign(330, 60)
        label.text(0, 24, "0" + str(n), "text", 33, 1.3, WARM)
        label.text(53, 24, "/  04", "text", 21, 1.1, SOFT)
        for i in range(4):
            x = 126 + i * 51
            label.line([(x, 24), (x + 42, 24)], WARM if i < n else (182, 204, 214, 123), 3)
        put("step" + str(n), label)
    focus = Sign(900, 442)
    for x, u in [(1, 1), (898, -1)]:
        for y, v in [(1, 1), (440, -1)]:
            focus.line([(x + 40 * u, y), (x, y), (x, y + 40 * v)], (255, 242, 214, 222), 2.2)
    focus.line([(439, 221), (461, 221)], WHITE, 1.7)
    focus.line([(450, 210), (450, 232)], WHITE, 1.7)
    put("focus", focus)
    return bank
