"""Freeze the original submission file times. Never overwrite earlier events."""

import hashlib, json
from pathlib import Path

root = Path(__file__).resolve().parent
events = {}
for wave in "abc":
    for lang, ext in (("genesis", "gen"), ("python", "py")):
        folder = root / wave / lang
        files = [
            folder / (task + "." + ext) for task in ["load", "invoices", "tickets"]
        ]
        start = int((folder / "start").read_text())
        times = {p.name: p.stat().st_mtime_ns for p in files}
        hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
        events[wave + "/" + lang] = dict(start=start, ends=times, sha=hashes)
        print(wave, lang, (max(times.values()) - start) / 1e9)
with (root / "events.json").open("x") as f:
    json.dump(events, f, indent=2)
