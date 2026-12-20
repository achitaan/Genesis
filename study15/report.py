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
print("| Trial | Model | Language | Seconds per batch | Mean s | Programs passed | Checks passed |")
print("|---|---|---|---|---:|---:|---:|")
for trial in ("initial","fresh","guided"):
    for model, waves in (("6.2 Sol Medium","ab"), ("6.1 Sol Medium","cd"), ("6 Luna Max","ef")):
        for lang in ("genesis","python"):
            keys = [w+"/"+lang for w in waves]
            batches = [trials[trial][key] for key in keys]
            times = [b["seconds"] for b in batches]
            assert min(times)>0
            if trial=="fresh":
                assert times==[trials["initial"][k]["seconds"] for k in keys]
            tasks = [t for b in batches for t in b["tasks"].values()]
            assert len(tasks)==8 and sum(t["total"] for t in tasks)==86
            assert all(0<=t["passed"]<=t["total"] and
                       (t["compiled"] or t["passed"]==0) for t in tasks)
            success = sum(t["passed"]==t["total"] for t in tasks)
            checks = sum(t["passed"] for t in tasks)
            label = "replay" if trial=="fresh" else trial
            print("|",label,"|",model,"|",lang,"|",", ".join(f"{t:.2f}" for t in times),
                  "|",f"{sum(times)/2:.2f}","|",f"{success}/8 | {checks}/86 |")
print("\n| Program | 1.4 ms | 1.5 ms | Rust ms | 1.4 KiB | 1.5 KiB | Rust KiB |")
print("|---|---:|---:|---:|---:|---:|---:|")
for key, row in results.items():
    cells = []
    for metric, n in (("ms", 12), ("kib", 6)):
        for lang in ("v14", "v15", "rust"):
            samples = row[metric][lang]
            assert len(samples) == n and min(samples) > 0
            value = median(samples)
            cells.append(f"{value:.3f}" if metric == "ms" else f"{value:g}")
    print("|", key, "|", " | ".join(cells), "|")
for metric in ("ms", "kib"):
    for lang in ("v14", "rust"):
        wins = sum(
            median(row[metric]["v15"]) < median(row[metric][lang])
            for row in results.values()
        )
        print(f"\nGenesis 1.5 lower {metric} than {lang} in {wins}/8.")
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
