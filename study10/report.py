"""Audit complete archived measurements. Show medians from both passes, including losses."""

import json, statistics
from pathlib import Path
import generation

root = Path(__file__).resolve().parent


def read(name):
    return json.loads((root / (name + ".json")).read_text())


def compare(data, unit, n=12):
    assert all(set(run) == set(data[0]) for run in data)
    print(f"| Workload | Genesis {unit} | Rust {unit} | Lower in both |")
    print("|---|---:|---:|---|")
    ratios = [[] for _ in data]
    wins = [0] * len(data)
    digits = 3 if unit == "ms" else 0
    for task in data[0]:
        cells = []
        for language in ("genesis", "rust"):
            values = [run[task][language] for run in data]
            assert all(len(xs) == n and min(xs) > 0 for xs in values)
            cells.append([statistics.median(xs) for xs in values])
        for i, (g, r) in enumerate(zip(*cells)):
            ratios[i].append(g / r)
            wins[i] += int(g < r)
        label = (
            "Genesis"
            if all(xs[-1] < 1 for xs in ratios)
            else "Rust"
            if all(xs[-1] > 1 for xs in ratios)
            else "Split"
        )
        formatted = [" / ".join(f"{v:.{digits}f}" for v in col) for col in cells]
        print(f"| {task} | {formatted[0]} | {formatted[1]} | {label} |")
    print(
        "Genesis wins",
        wins,
        "geometric mean reduction %",
        [round(100 * (1 - statistics.geometric_mean(row)), 2) for row in ratios],
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    generation.here = root / "fresh"
    trial = read("fresh/verified")
    assert trial["seconds"] == generation.times()
    assert len(trial["cases_passed"]) == 18 and set(trial["cases_passed"].values()) == {
        10
    }
    expected = {
        f"{name}-{size}"
        for name, sizes in [
            ("invoices", [20000, 100000]),
            ("load", [50000, 250000]),
            ("traffic", [20000, 80000]),
            ("http-get", [100, 2500]),
            ("http-post", [100, 2500]),
        ]
        for size in sizes
    }
    for unit, names in [
        ("ms", ["results", "repeat"]),
        ("KiB", ["peak", "peak-repeat"]),
    ]:
        runs = [read(name) for name in names]
        assert set(runs[0]) == expected
        compare(runs, unit)
    for unit in ["ms", "kib"]:
        compare([read(name)[unit] for name in ["control", "control-repeat"]], unit)
    for name, case in read("large").items():
        print(name, case["input"]["lines"])
        for unit in ["ms", "kib"]:
            assert all(len(xs) == 6 for xs in case[unit].values())
            print(unit, {k: statistics.median(xs) for k, xs in case[unit].items()})
    print(
        "invoice service ms",
        {k: statistics.median(v) for k, v in read("workflow").items()},
    )
