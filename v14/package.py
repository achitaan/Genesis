"""Create the Linux preview with a manifest, native binaries and reproducible tests."""

import hashlib
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parent.parent
dest = root.parent / "Genesis-1.4.0-linux-x86_64.zip"
subprocess.run(["make", "-C", root / "v14"], check=True)
files = {
    root / name
    for name in (
        "genesis",
        "README.md",
        "v14/genesis",
        "v14/runtime.o",
        "v14/Makefile",
        "applications/README.md",
        "applications/traffic/README.md",
        "study11/pass1.json",
        "study11/pass2.json",
        "study11/README.md",
        "v14/validation.txt",
    )
}
for pattern in (
    "v14/*.cpp",
    "v14/*.hpp",
    "v14/*.py",
    "v14/*.mjs",
    "v14/*.sh",
    "v14/*.txt",
    "v07/.deps/**/*",
    "applications/**/*.gen",
    "applications/*/index.html",
    "applications/*/native.mjs",
    "applications/*/*.tsv",
    "applications/*/*.csv",
    "applications/*/*.txt",
    "study11/**/*",
    "study14/**/*",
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
        archive.write(path, "genesis-1.4/" + name)
        lines.append(f"{digest(path)}  {name}\n")
    archive.writestr("genesis-1.4/SHA256SUMS", "".join(lines))
print(dest, digest(dest))
