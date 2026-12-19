"""Replay the 1.0 generation trial, without modifying the submitted files."""

import json, sys, tempfile
from pathlib import Path
import generation as g

if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    g.here = g.here / "fresh"
    results = {"seconds": g.times()}
    with tempfile.TemporaryDirectory() as tmp:
        results["cases_passed"] = g.verify(Path(tmp))
    if len(sys.argv) > 1:
        with open(sys.argv[1], "x") as f:
            json.dump(results, f, indent=2)
