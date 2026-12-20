"""Summarize the archived, paired Evals runs and both standard passes."""

from pathlib import Path
from statistics import median
import json
import sys
import subprocess

if not __debug__:
    raise SystemExit("Enable assertions")
here = Path(__file__).resolve().parent
results = json.loads((here / "evals.json").read_text())
sources = json.loads((here / "compact.json").read_text())
assert (
    set(results)
    == set(sources)
    == {w + "/" + t for w in "ab" for t in ("cost", "plan", "paired", "history")}
)
before, after, checks = [
    sum(r[k] for r in sources.values()) for k in ("original", "compact", "checks")
]
assert checks == 172
print(
    f"{before:,} bytes to {after:,} bytes ({after / before - 1:+.1%}), {checks} checks."
)
print("\n| Program | 1.1 ms | 1.2 ms | Rust ms | 1.1 KiB | 1.2 KiB | Rust KiB |")
print("|---|---:|---:|---:|---:|---:|---:|")
for key, row in results.items():
    cells = []
    for metric, n in (("ms", 12), ("kib", 6)):
        for lang in ("v11", "v12", "rust"):
            samples = row[metric][lang]
            assert len(samples) == n and min(samples) > 0
            value = median(samples)
            cells.append(f"{value:.3f}" if metric == "ms" else f"{value:g}")
    print("|", key, "|", " | ".join(cells), "|")
for metric in ("ms", "kib"):
    for lang in ("v11", "rust"):
        wins = sum(
            median(row[metric]["v12"]) < median(row[metric][lang])
            for row in results.values()
        )
        print(f"\nGenesis 1.2 lower {metric} than {lang} in {wins}/8.")
if "--evals-only" not in sys.argv:
    print("\n## Standard suite\n", flush=True)
    subprocess.run(
        [sys.executable, "-B", here.parent / "study11/report.py", here], check=True
    )
    for unit in ("ms", "kib"):
        wins = []
        for i in (1, 2):
            samples = json.loads((here / f"pass{i}.json").read_text())[unit]
            wins.append(
                {
                    k
                    for k, v in samples.items()
                    if median(v["genesis"]) < median(v["rust"])
                }
            )
        print(f"\nLower {unit} in both passes on {len(wins[0] & wins[1])}/10.")
