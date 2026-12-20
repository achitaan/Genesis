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
assert set(results) == {w + "/" + t for w in "ab" for t in ("cost","plan","paired","history")}
trials = json.loads((here / "generation.json").read_text())
print("| Trial | Language | Batch seconds | Mean (s) | Initial checks | Replay checks |")
print("|---|---|---|---:|---:|---:|")
for name, count in (("fresh",3), ("ops",2), ("guided",2)):
    for lang in ("genesis","python"):
        batches = [trials[name][w+"/"+lang] for w in "abc"[:count]]
        times = [b["seconds"] for b in batches]
        checks = []
        for field in ("initial","final"):
            passed, total = map(sum,zip(*(b[field] for b in batches)))
            assert 0 <= passed <= total == (129 if name=="fresh" else 64)
            checks.append(f"{passed}/{total}")
        print("|",name,"|",lang,"|",", ".join(f"{t:.2f}" for t in times),
              "|",f"{sum(times)/count:.2f}","|"," | ".join(checks),"|")
print("\n| Program | 1.2 ms | 1.3 ms | Rust ms | 1.2 KiB | 1.3 KiB | Rust KiB |")
print("|---|---:|---:|---:|---:|---:|---:|")
for key, row in results.items():
    cells = []
    for metric, n in (("ms", 12), ("kib", 6)):
        for lang in ("v12", "v13", "rust"):
            samples = row[metric][lang]
            assert len(samples) == n and min(samples) > 0
            value = median(samples)
            cells.append(f"{value:.3f}" if metric == "ms" else f"{value:g}")
    print("|", key, "|", " | ".join(cells), "|")
for metric in ("ms", "kib"):
    for lang in ("v12", "rust"):
        wins = sum(
            median(row[metric]["v13"]) < median(row[metric][lang])
            for row in results.values()
        )
        print(f"\nGenesis 1.3 lower {metric} than {lang} in {wins}/8.")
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
