"""Create the Linux preview with a manifest, native binaries and reproducible tests."""

import hashlib
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parent.parent
dest = root.parent / "Genesis-1.6.0-linux-x86_64.zip"
subprocess.run(["make", "-C", root / "v16"], check=True)
files = {
    root / name
    for name in (
        "genesis",
        "README.md",
        "Agent.md",
        "AGENTS.md",
        "v16/genesis",
        "v16/runtime.o",
        "v16/Makefile",
        "applications/README.md",
        "applications/traffic/README.md",
        "study11/pass1.json",
        "study11/pass2.json",
        "study11/README.md",
        "v16/validation.txt",
    )
}
for pattern in (
    "v16/*.cpp",
    "v16/*.hpp",
    "v16/*.py",
    "v16/*.mjs",
    "v16/*.sh",
    "v16/*.txt",
    "v07/.deps/**/*",
    "applications/**/*.gen",
    "applications/*/index.html",
    "applications/*/native.mjs",
    "applications/*/*.tsv",
    "applications/*/*.csv",
    "applications/*/*.txt",
    "study11/**/*",
    "study16/**/*",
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
        archive.write(path, "genesis-1.6/" + name)
        lines.append(f"{digest(path)}  {name}\n")
    archive.writestr("genesis-1.6/SHA256SUMS", "".join(lines))
print(dest, digest(dest))
