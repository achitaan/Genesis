"""Record one completed batch before scoring. Run on the original filesystem."""

import hashlib
import json
from pathlib import Path
import sys

folder = Path(sys.argv[1])
start = int((folder / "start").read_text())
files = sorted(folder.glob("*.*"))
if len(files) != 4 or {p.stem for p in files} != {"sessions", "latency", "dispatch", "invoice"}:
    raise SystemExit("Expected exactly four task files")
ends = {p.name: p.stat().st_mtime_ns for p in files}
if min(ends.values()) < start:
    raise SystemExit("File predates the trial")
sha = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
elapsed = (max(ends.values()) - start) / 1e9
event = dict(start=start, ends=ends, sha=sha, seconds=elapsed)
with (folder / "event.json").open("x") as out:
    json.dump(event, out, indent=2)
print(folder, elapsed)
