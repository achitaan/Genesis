"""Optional paired 0.8 comparison. Requires both checkout compilers."""

import itertools, json, subprocess as sp, sys, tempfile
from pathlib import Path
from statistics import median
from traffic import fixture, root, here


def sample(exe, log, output):
    ms, kib = sp.check_output(
        [exe.parent / "measure", exe, log, output], text=True, timeout=15
    ).split()
    return float(ms), int(kib)


def measure(d):
    sp.run(["cc", here / "measure.c", "-o", d / "measure"], check=True)
    programs = {
        "v08": here / "baseline/traffic.gen",
        "v09": root / "applications/traffic",
    }
    for v, file in programs.items():
        sp.run([root / v / "genesis", "build", file, "-o", d / v], check=True)
    sp.run(
        ["rustc", "--edition=2021", "-O", here / "traffic.rs", "-o", d / "rust"],
        check=True,
    )
    log = d / "rows"
    expected = fixture(log, 80000)
    timings = {v: {"ms": [], "peak_kib": []} for v in ["v08", "v09", "rust"]}
    for order in list(itertools.permutations(timings)) * 2:
        for v in order:
            elapsed, kib = sample(d / v, log, d / "out")
            assert json.loads((d / "out").read_text()) == expected
            timings[v]["ms"].append(elapsed)
            timings[v]["peak_kib"].append(kib)
    return timings


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    if len(sys.argv) > 1:
        with tempfile.TemporaryDirectory() as tmp:
            data = measure(Path(tmp))
        with open(sys.argv[1], "x") as f:
            json.dump(data, f, indent=2)
    else:
        data = json.loads((here / "memory.json").read_text())
    for key, row in data.items():
        print(key, median(row["ms"]), "ms", median(row["peak_kib"]), "KiB")
