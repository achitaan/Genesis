"""Validate and summarize archived measurements without building anything."""

import json, sys
from pathlib import Path
from math import isfinite
from statistics import median, geometric_mean, mean

if not __debug__:
    raise SystemExit("Enable assertions")
base = Path(__file__).resolve().parent
folder = Path(sys.argv[1]) if len(sys.argv) > 1 else base
tasks = [
    f"{name}-{size}"
    for name, sizes in (
        ("load", [50000, 250000]),
        ("invoices", [20000, 100000]),
        ("traffic", [20000, 80000]),
        ("http-get", [100, 2500]),
        ("http-post", [100, 2500]),
    )
    for size in sizes
]
languages = ("genesis", "rust")


def load(name):
    return json.loads((folder / (name + ".json")).read_text())


def summarize(row, n):
    assert set(row) == set(languages)
    for values in row.values():
        assert len(values) == n and all(isfinite(x) and x > 0 for x in values)
    return tuple(median(row[key]) for key in languages)


runs = [load("pass1"), load("pass2")]
for unit, n in (("ms", 24), ("kib", 12)):
    ratios = [[], [], []]
    print(f"\n| {unit} | Pass A G / R | Pass B G / R | Pooled G / R | Change |")
    print("|---|---:|---:|---:|---:|")
    for task in tasks:
        rows = []
        for run in runs:
            assert set(run[unit]) == set(tasks)
            rows.append(run[unit][task])
        pooled = {key: rows[0][key] + rows[1][key] for key in languages}
        cells = []
        for i, row in enumerate([*rows, pooled]):
            g, r = summarize(row, n if i < 2 else n * 2)
            ratios[i].append(g / r)
            cells.append(f"{g:.3f} / {r:.3f}" if unit == "ms" else f"{g:g} / {r:g}")
        print("|", task, "|", " | ".join(cells), "|", f"{(g / r - 1):+.1%} |")
    for label, series in zip(("A", "B", "Pooled"), ratios):
        print(
            f"\n{label} lower on {sum(x < 1 for x in series)}/10. Geometric mean change {geometric_mean(series) - 1:+.1%}."
        )
if folder != base:
    sys.exit()
assert len(load("mutations")) == 15 and all(x["blocked"] for x in load("mutations"))
contracts = load("contracts")
assert len(contracts["genesis"]) == 12
assert all(
    row["control"] == "passed" and row["mutant"]
    for row in contracts["genesis"].values()
)
for lang, vals in load("generation-seconds").items():
    assert len(vals) == 2 and min(vals) > 0
    print(lang, "mean batch seconds", round(mean(vals), 3))
for label, row in load("large").items():
    print(label, row["input"]["lines"], "lines")
    for unit in ("ms", "kib"):
        print(unit, summarize(row[unit], 6))
print("Import workflow ms", summarize(load("workflow"), 12))
