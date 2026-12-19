"""Report every application, including unsupported examples."""

from pathlib import Path
from subprocess import run

root = Path(__file__).resolve().parent
for p in sorted((root.parent / "applications").glob("*/main.gen")):
    r = run([root / "genesis", "check", p], text=True, capture_output=True, timeout=30)
    print(
        p.parent.name,
        (r.stdout or r.stderr)
        .strip()
        .replace(str(root.parent) + "/", "")
        .splitlines()[0],
    )
