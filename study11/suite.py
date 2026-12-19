"""Compile both implementations once, then run paired time and memory passes."""

import json, sys, tempfile
from pathlib import Path
import bench, peak


def run(tmp, out, passes):
    for task in ("load", "invoices", "traffic", "tickets"):
        bench.build(tmp, task)
    for i in range(passes):
        sample = tmp / f"pass{i}"
        sample.mkdir()
        for task in ("load", "invoices", "traffic", "tickets"):
            for path in bench.build(tmp, task).values():
                (sample / path.name).symlink_to(path.resolve())
        timing = bench.measure(sample)
        memory = peak.measure(sample)
        with (out / f"pass{i + 1}.json").open("x") as f:
            json.dump(dict(ms=timing, kib=memory), f, indent=2)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    out = Path(sys.argv[1])
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        run(Path(d), out, 2)
