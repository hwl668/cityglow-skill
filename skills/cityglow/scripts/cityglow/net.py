"""Bounded HTTP downloads, validated ranges and selective Zenodo member extraction."""

from __future__ import annotations

import hashlib
import io
import shutil
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

EAST_ASIA = "https://zenodo.org/records/8174931/files/East_Asian_buildings.zip"
HEADERS = {
    "User-Agent": "CityGlow/1.0 (local GIS rendering, selective download)",
    "Accept-Encoding": "identity",
}


def digest(path, algorithm="sha256"):
    with open(path, "rb") as src:
        return hashlib.file_digest(src, algorithm).hexdigest()


def byte_range(url, start, stop):
    """Return [start,stop) and the total size. A negative start reads a suffix."""
    query = str(start) if start < 0 else f"{start}-{stop - 1}"
    for attempt in range(4):
        try:
            with requests.get(
                url, headers={**HEADERS, "Range": "bytes=" + query}, timeout=(15, 70), stream=True
            ) as r:
                r.raise_for_status()
                if r.status_code != 206:
                    raise ValueError("Source does not support HTTP Range")
                total = int(r.headers["Content-Range"].split("/")[-1])
                a, b = (total + start, total) if start < 0 else (start, min(stop, total))
                if r.headers["Content-Range"] != f"bytes {a}-{b - 1}/{total}":
                    raise OSError("Range mismatch")
                data = r.content
                if len(data) != b - a:
                    raise OSError("Truncated data")
                return data, total
        except (OSError, requests.RequestException):
            if attempt == 3:
                raise
            time.sleep(2**attempt)


def ranges(url, intervals, workers=4):
    def part(args):
        a, b = args
        return a, byte_range(url, a, b)[0]

    with ThreadPoolExecutor(workers) as pool:
        yield from pool.map(part, intervals)


def download(url, dest, md5=None):
    dest = Path(dest)
    if dest.is_file():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    with requests.get(url, stream=True, headers=HEADERS, timeout=(20, 120)) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as fp:
            for block in resp.iter_content(256 * 1024):
                fp.write(block)
        if tmp.stat().st_size != int(resp.headers.get("Content-Length", tmp.stat().st_size)):
            raise OSError("Incomplete file: " + str(tmp))
    if md5 and digest(tmp, "md5") != md5:
        raise OSError("MD5 mismatch, possibly a new data release: " + str(tmp))
    tmp.replace(dest)
    return dest


def east_asia(raw, stem):
    """Read just one city's public shapefile via the ZIP64 central directory."""
    folder = raw / "east-asia" / Path(stem).name
    folder.mkdir(exist_ok=True, parents=True)
    shp = folder / (Path(stem).name + ".shp")
    suffixes = (".cpg", ".dbf", ".prj", ".shx", ".shp")
    if all(shp.with_suffix(s).exists() for s in suffixes):
        return shp
    tail, size = byte_range(EAST_ASIA, -524288, None)

    # Preserve absolute offsets even while parsing the first ZIP64 directory.
    # Newer zipfile validates the offset in the end-of-directory locator.
    class SliceReader(io.RawIOBase):
        def __init__(self, start=0, payload=b""):
            self.pos = 0
            self.parts = [(size - len(tail), tail), (start, payload)]

        def seekable(self):
            return True

        def tell(self):
            return self.pos

        def seek(self, offset, whence=0):
            self.pos = (0, self.pos, size)[whence] + offset
            return self.pos

        def read(self, n=-1):
            if self.pos >= size or not n:
                return b""
            for start, block in self.parts:
                p = self.pos - start
                if 0 <= p < len(block):
                    data = block[p:] if n < 0 else block[p : p + n]
                    self.pos += len(data)
                    return data
            raise OSError("Read outside cached ZIP ranges")

    with zipfile.ZipFile(SliceReader()) as index:
        wanted = [index.getinfo(stem + ext) for ext in suffixes]
        if any(i.file_size > 1_500_000_000 for i in wanted):
            raise ValueError("Unexpectedly large shape file")
        base = min(i.header_offset for i in wanted)
        end = max(i.header_offset + i.compress_size for i in wanted) + 2048
    chunk = 3 * 1024**2
    blocks = [(s, min(end, s + chunk)) for s in range(base, end, chunk)]
    print(f"  {stem}: {(end - base) / 1e6:.1f} MB from Zenodo", flush=True)
    content = b"".join(data for _, data in ranges(EAST_ASIA, blocks, workers=3))
    # zipfile validates member names, lengths and CRC before committing each file.
    with zipfile.ZipFile(SliceReader(base, content)) as reader:
        for ext in suffixes:
            dest = shp.with_suffix(ext)
            with (
                reader.open(stem + ext) as src,
                dest.with_suffix(ext + ".tmp").open("wb") as out,
            ):
                shutil.copyfileobj(src, out, 256 * 1024)
            dest.with_suffix(ext + ".tmp").replace(dest)
    return shp
