"""Create compact archives without workspace-specific caches or native binaries."""

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "cityglow"


def files(directory):
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.is_symlink() or "__pycache__" in path.parts:
            continue
        if (
            path.suffix
            in {".md", ".py", ".cpp", ".txt", ".yaml", ".json", ".jpg", ".webp", ".avif", ".mp4", ".frag"}
            or path.name == "LICENSE"
        ):
            yield path


def pack(filename, entries, base, prefix):
    with zipfile.ZipFile(filename, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in entries:
            z.write(f, prefix / f.relative_to(base))
    with zipfile.ZipFile(filename) as z:
        if z.testzip():
            raise ValueError("Damaged archive")
        print(filename, len(z.namelist()), "files", filename.stat().st_size, "bytes")


if __name__ == "__main__":
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    pack(dist / "cityglow.zip", files(SKILL), SKILL.parent, Path("."))
    if (ROOT / "README.md").exists():
        all_files = [ROOT / name for name in [".gitignore", "README.md", "LICENSE"]]
        for folder in ["skills", "tests", "tools", "examples"]:
            all_files.extend(files(ROOT / folder))
        pack(dist / "CityGlow-Skill-source.zip", all_files, ROOT, Path("CityGlow-Skill"))
