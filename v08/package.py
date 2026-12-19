"""Create the Linux preview with a manifest, native binaries and reproducible tests."""

import hashlib
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parent.parent
dest = root.parent / "Genesis-0.8.0-linux-x86_64.zip"
subprocess.run(["make", "-C", root / "v08"], check=True)
files = {
    root / name
    for name in (
        "genesis",
        "README.md",
        "v08/genesis",
        "v08/runtime.o",
        "v08/Makefile",
        "applications/README.md",
        "study08/results.json",
    )
}
for pattern in (
    "v08/*.cpp",
    "v08/*.hpp",
    "v08/*.py",
    "v08/*.mjs",
    "v08/*.txt",
    "v07/.deps/**/*",
    "applications/**/*.gen",
    "applications/*/index.html",
    "applications/*/native.mjs",
    "applications/*/*.tsv",
    "applications/*/*.csv",
    "applications/*/*.txt",
    "study08/**/*",
):
    files.update(
        p for p in root.glob(pattern) if p.is_file() and "__pycache__" not in p.parts
    )


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


with ZipFile(dest, "w", compression=ZIP_DEFLATED) as archive:
    lines = []
    for path in sorted(files):
        name = path.relative_to(root).as_posix()
        archive.write(path, "genesis-0.8/" + name)
        lines.append(f"{digest(path)}  {name}\n")
    archive.writestr("genesis-0.8/SHA256SUMS", "".join(lines))
print(dest, digest(dest))
