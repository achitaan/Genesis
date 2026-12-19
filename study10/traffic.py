"""Cold process timing on a complete shipped CLI. Verify all JSON independently."""

from collections import defaultdict
import json
from pathlib import Path
import random
from statistics import median
import subprocess as sp
import sys
import tempfile
import time

here = Path(__file__).resolve().parent
root = here.parent


def fixture(path, size):
    r = random.Random(811)
    samples = defaultdict(list)
    rejected = []
    with path.open("w") as log:
        for i in range(size):
            if i % 223 == 0:
                print("missing field\t500", file=log)
                rejected.append(i + 1)
            elif i % 419 == 0:
                print(file=log)
            else:
                k = r.randrange(80)
                route = f"GET /api/v1/catalog/{k}"
                probability = r.random()
                code = (
                    503
                    if probability < (0.04 if k % 2 else 0.002)
                    else 404
                    if probability < 0.10
                    else 200
                )
                ms = r.randrange(500 if k % 3 else 200)
                print(route, code, ms, sep="\t", file=log)
                samples[route].append((code, ms))
    rows = []
    for route, entries in samples.items():
        times = sorted(ms for _, ms in entries)
        n = len(times)
        server = sum(c >= 500 for c, _ in entries)
        p95 = times[(95 * n + 99) // 100 - 1]
        flags = []
        if p95 > 250:
            flags.append("p95Ms")
        if server * 100 > n:
            flags.append("serverErrorBps")
        rows.append(
            dict(
                route=route,
                requests=n,
                clientErrors=sum(400 <= c < 500 for c, _ in entries),
                serverErrors=server,
                meanMs=sum(times) // n,
                p95Ms=p95,
                maxMs=max(times),
                breaches=flags,
            )
        )
    rows.sort(key=lambda row: (-len(row["breaches"]), row["route"]))
    return dict(
        budget=dict(p95Ms=250, serverErrorBps=100),
        requests=sum(row["requests"] for row in rows),
        serverErrors=sum(row["serverErrors"] for row in rows),
        breachedRoutes=sum(bool(row["breaches"]) for row in rows),
        rejectedLines=rejected,
        routes=rows,
    )


def measure(d):
    sp.run(
        [
            root / "v10/genesis",
            "build",
            root / "applications/traffic",
            "-o",
            d / "genesis",
        ],
        check=True,
    )
    sp.run(
        ["rustc", "-O", "--edition=2021", here / "traffic.rs", "-o", d / "rust"],
        check=True,
    )
    results = {}
    for size in [20000, 80000]:
        path = d / "traffic.tsv"
        want = fixture(path, size)
        runs = results[size] = {"genesis": [], "rust": []}
        for i in range(12):
            for lang in list(runs)[:: (-1) ** i]:
                start = time.perf_counter_ns()
                report = sp.check_output([d / lang, path], timeout=15)
                elapsed = (time.perf_counter_ns() - start) / 1e6
                assert json.loads(report) == want
                runs[lang].append(elapsed)
        print(size, {k: median(v) for k, v in runs.items()}, flush=True)
    return results


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        raise SystemExit("Use python3 traffic.py NEW_RESULTS_FILE")
    with tempfile.TemporaryDirectory() as tmp:
        result = measure(Path(tmp))
    with open(sys.argv[1], "x") as output:
        json.dump(result, output, indent=2)
