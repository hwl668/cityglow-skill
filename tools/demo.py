"""Render an 18-second looping film from two CityGlow Tunxi renders and their GIS cache."""

import argparse
import math
import subprocess
import time
from pathlib import Path

import cv2 as cv
import imageio_ffmpeg
import moderngl as gl
import numpy as np
from demo_layers import circulation, geometry, motion, terrain
from demo_type import make
from PIL import Image

HERE = Path(__file__).resolve().parent
DURATION = 18
FULL = """#version 330
out vec2 s;
void main(){
    s=vec2(gl_VertexID==1?2.:0.,gl_VertexID==2?2.:0.);
    gl_Position=vec4(2.*s-1.,0.,1.);
}"""
TYPE = """#version 330
uniform vec4 bounds;
out vec2 v;
void main(){
    v=vec2(gl_VertexID%2,gl_VertexID/2);
    gl_Position=vec4(2.*(bounds.xy+v*bounds.zw)/vec2(1920,1080)-1.,0.,1.);
}"""
LETTER = """#version 330
in vec2 v;
uniform sampler2D glyph;
uniform float alpha;
out vec4 frag;
void main(){frag=texture(glyph,v)*alpha;}"""
LAMP = """#version 330
uniform vec2 center,cs;
uniform float zoom,scale;
in vec4 detail;
out vec2 color;
void main(){
    color=detail.zw;
    vec2 offset=mat2(cs.x,-cs.y,cs.y,cs.x)*(detail.xy-center);
    gl_Position=vec4(offset*zoom/vec2(2160,1215),0.,1.);
    gl_PointSize=scale*(9.5+zoom*2.4);
}"""
FLICKER = """#version 330
uniform float alpha;
in vec2 color;
out vec4 frag;
void main(){
    vec2 v=gl_PointCoord-.5;
    float d=dot(v,v);
    vec3 rgb=color.y<.18 ? vec3(1.,.125,.031) : color.y<.63 ? vec3(1.,.58,.19) : vec3(.71,.87,1.);
    frag=vec4(alpha*color.x*rgb*(exp(-d*247.)+exp(-d*29.)*.19),0.);
}"""


def ease(a, b, t):
    x = max(0, min(1, (t - a) / (b - a)))
    return x * x * x * (10 - 15 * x + 6 * x * x)


def gate(a, b, c, d, t):
    return ease(a, b, t) * (1 - ease(c, d, t))


def camera(t):
    # Use matching derivatives at the loop boundary. The camera is common to all passes.
    u = math.sin(math.pi * t / DURATION) ** 2
    slow = gate(0, 10.6, 14, 17.95, t)
    close = gate(7.9, 13.85, 14.25, 17.65, t)
    travel = gate(10.2, 14.62, 14.68, 17.65, t)
    zoom = 1.041 + 0.235 * u + 0.48 * slow + 1.53 * close
    center = (
        2160 - 82 * u - 178 * slow - 155 * close + 170 * travel,
        1438 - 68 * u + 61 * slow + 15 * close,
    )
    angle = math.radians(-0.55 + 1.79 * math.sin(2 * math.pi * t / 18) * u)
    return center, zoom, (math.cos(angle), math.sin(angle))


class Film:
    def __init__(self, a):
        cv.setNumThreads(4)
        self.fps = a.fps
        self.w = a.width
        self.h = a.width * 9 // 16
        ctx = self.ctx = gl.create_standalone_context(require=330)
        print(ctx.info["GL_RENDERER"], self.w, self.h, flush=True)
        self.out = ctx.simple_framebuffer((self.w, self.h), components=4, dtype="f1")
        self.out.use()
        self.base = ctx.program(
            vertex_shader=FULL,
            fragment_shader=(HERE / "reveal.frag").read_text(encoding="utf-8-sig"),
        )
        self.quad = ctx.vertex_array(self.base, [])
        self.text = ctx.program(vertex_shader=TYPE, fragment_shader=LETTER)
        self.sprites = ctx.vertex_array(self.text, [])
        self.light = ctx.program(vertex_shader=LAMP, fragment_shader=FLICKER)
        self.atlas = make(ctx)
        f, p, d, rect = geometry(a.cache, a.images)
        if (f.width, f.height) != (4320, 2880) or f.angle != 0:
            raise ValueError("Expected the standard Tunxi render")
        self.base["inset"] = rect
        road, self.marks, tracks = circulation(d, f)
        self.base["origin"] = tuple(map(float, self.marks[0]))
        self.data = motion(tracks, self.fps)
        self.vbo = ctx.buffer(reserve=self.data[0].nbytes, dynamic=True)
        self.vehicle = ctx.vertex_array(self.light, [(self.vbo, "4f", "detail")])
        self.maps = []

        def add(name, array):
            tex = ctx.texture(
                (array.shape[1], array.shape[0]),
                array.shape[2],
                np.ascontiguousarray(array).tobytes(),
            )
            tex.repeat_x = tex.repeat_y = False
            tex.build_mipmaps()
            self.base[name] = len(self.maps)
            self.maps.append(tex)

        add("flowMap", road)
        add("roofMap", np.dstack([p["roof"], p["edge"]]))
        add("landMap", terrain(p))
        add("dayMap", p["rgb"])
        for key, image in [("nightMap", "Tunxi"), ("closeMap", "Tunxi-Sanjiangkou")]:
            with Image.open(a.images / (image + ".png")) as im:
                add(key, np.asarray(im))
        for i, tex in enumerate(self.maps):
            tex.use(i)
        self.text["glyph"] = 7
        print("Layers ready", flush=True)

    def place(self, key, x, y, fade, scale=1.0):
        if fade < 0.001:
            return
        sprite, w, h = self.atlas[key]
        pad = 0 if key == "focus" else 40 * scale
        self.text["bounds"] = (float(x - pad), float(y - pad), w * scale, h * scale)
        self.text["alpha"] = float(fade)
        sprite.use(7)
        self.sprites.render(gl.TRIANGLE_STRIP, vertices=4)

    def frame(self, idx):
        idx = idx % (DURATION * self.fps)
        t = idx / self.fps
        ctr, z, cs = camera(t)
        ctx = self.ctx
        ctx.disable(gl.BLEND)
        for program in [self.base, self.light]:
            program["center"] = ctr
            program["zoom"] = z
            program["cs"] = cs
        self.base["t"] = t
        self.quad.render(gl.TRIANGLES, vertices=3)
        ctx.enable(gl.BLEND | gl.PROGRAM_POINT_SIZE)
        ctx.blend_func = gl.ONE, gl.ONE
        self.light["scale"] = self.w / 1920.0
        self.light["alpha"] = 0.89 * (1 - ease(1.33, 2.25, t) + ease(8.82, 10.95, t))
        self.vbo.write(self.data[idx].tobytes())
        self.vehicle.render(gl.POINTS)
        ctx.blend_func = gl.ONE, gl.ONE_MINUS_SRC_ALPHA
        self.place("logo", 78, 47, 1.0)
        self.place("loc", 1480, 65, 0.91)
        title = 1 - ease(1.23, 2.02, t) + ease(16.4, 17.43, t)
        self.place("title0", 96, 787 + 22 * (1 - title), title)
        for n, interval in enumerate(
            [
                (2.04, 2.78, 3.88, 4.45),
                (4.41, 4.99, 5.91, 6.48),
                (6.45, 7.0, 8.25, 8.83),
                (8.8, 9.45, 11.0, 11.69),
            ],
            1,
        ):
            a, b, c, d = interval
            phase = gate(*interval, t)
            if phase > 0:
                self.place(
                    "title" + str(n), 98, 808 + (1 - ease(a, b, t) - ease(c, d, t)) * 32, phase
                )
                self.place("step" + str(n), 1502, 896, phase)
        u = gate(2.32, 2.96, 3.82, 4.58, t)
        k = 1.13 - 0.29 * ease(2.15, 4.53, t)
        self.place("focus", 960 - 450 * k, 540 - 221 * k, u, k)
        for i, (x, y) in enumerate(self.marks):
            tx = (cs[0] * (x - ctr[0]) + cs[1] * (y - ctr[1])) * z / 2.25 + 960
            ty = (-cs[1] * (x - ctr[0]) + cs[0] * (y - ctr[1])) * z / 2.25 + 540
            vis = gate(11.64 + 0.32 * i, 12.27 + 0.32 * i, 14.25 - 0.18 * i, 14.93 - 0.18 * i, t)
            self.place("pin" + str(i), tx - (284 if i == 0 else 28), ty - 117, vis)
        return self.out.read(components=4, alignment=1)


def build(a):
    a.work.mkdir(exist_ok=True, parents=True)
    film = Film(a)
    if a.stills:
        for stamp in a.stills:
            data = film.frame(round(stamp * a.fps))
            im = Image.frombytes("RGBA", (film.w, film.h), data).convert("RGB")
            im.save(a.work / f"shot-{stamp:.2f}.jpg", quality=96, subsampling=0)
        return
    from soundtrack import score

    a.out.parent.mkdir(exist_ok=True, parents=True)
    score(a.work / "sound.wav")
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    dest = a.work / "master.mp4"
    cmd = [
        ff,
        "-hide_banner",
        "-loglevel",
        "warning",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgba",
        "-s",
        f"{film.w}x{film.h}",
        "-r",
        str(a.fps),
        "-i",
        "-",
        "-i",
        str(a.work / "sound.wav"),
        "-vf",
        "scale=in_range=full:out_range=limited:out_color_matrix=bt709,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-threads",
        "8",
        "-crf",
        "16",
        "-color_primaries",
        "bt709",
        "-colorspace",
        "bt709",
        "-color_trc",
        "bt709",
        "-movflags",
        "+faststart",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-metadata",
        "title=CityGlow · 屯溪入夜",
        "-metadata",
        "comment=Simulated night. © OpenStreetMap contributors, Qian Shi et al., Copernicus Sentinel data 2026, ESA WorldCover, Copernicus DEM. See data.md for attribution.",
        str(dest),
    ]
    start = time.perf_counter()
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
        for i in range(a.fps * DURATION):
            proc.stdin.write(film.frame(i))
            if i % a.fps == 0:
                print(
                    f"Frame {i} / {a.fps * DURATION} in {time.perf_counter() - start:.1f}s",
                    flush=True,
                )
        proc.stdin.close()
        if proc.wait():
            raise RuntimeError("Encoding failed")
    import shutil

    shutil.copyfile(dest, a.out)
    print(a.out, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cache", type=Path, default=Path(".cityglow/cache"))
    p.add_argument("--images", type=Path, default=Path("output"))
    p.add_argument("--work", type=Path, default=Path(".cityglow/video"))
    p.add_argument("--out", type=Path, default=Path("examples/CityGlow-Tunxi.mp4"))
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--fps", type=int, default=60)
    p.add_argument("--stills", type=float, nargs="+")
    build(p.parse_args())
