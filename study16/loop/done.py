"""Stop the clock and pin the submitted sources."""

import hashlib
import json
from pathlib import Path
import time

root = Path(__file__).resolve().parent
files = sorted(p for p in (root / "work").iterdir() if p.stem in ("book", "sheet", "seats", "plan") and p.suffix in (".gen", ".py"))
if len(files) != 4:
    raise SystemExit("Expected exactly four task files")
end, start = time.time_ns(), int((root / "start").read_text())
tries = root / "tries.jsonl"
rows = [json.loads(x) for x in tries.read_text().splitlines()] if tries.exists() else []
event = dict(start=start, end=end, seconds=(end - start) / 1e9,
             sha={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
             tries=len(rows), stages={k: sum(r["stage"] == k for r in rows) for k in ("ok", "rejected", "wrong", "crashed")})
with (root / "event.json").open("x") as out:
    json.dump(event, out, indent=2)
print("recorded")
