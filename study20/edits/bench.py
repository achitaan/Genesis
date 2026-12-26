"""Time the changed programs under CPython and as native builds: bench.py BUILD_DIR, which holds WHO/TASK. Medians of three runs.

The inputs are the large ones of the sixteenth and seventeenth sets, so they use the old parts of the programs."""
import importlib.util
import json
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
TASKS = {"longer16": ("templates", "jobs", "ciphers", "library"), "longer17": ("rules", "belts", "matrices", "grades")}


def large(folder):
    spec = importlib.util.spec_from_file_location(folder, HERE.parent / folder / "inputs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.big


def timed(cmd, text):
    times = []
    for _ in range(3):
        start = time.perf_counter()
        p = subprocess.run(cmd, input=text.encode(), capture_output=True)
        times.append(time.perf_counter() - start)
    return statistics.median(times), p.stdout, p.returncode


def main():
    builds = Path(sys.argv[1])
    out = {}
    for folder, tasks in TASKS.items():
        big = large(folder)
        for task in tasks:
            text = big(task, random.Random(1))
            for who in ("opus1", "opus2", "sonnet1", "sonnet2"):
                python = timed([sys.executable, "-I", str(HERE / "native" / who / f"{task}.py")], text)
                native = timed([str(builds / who / task)], text)
                assert python[1:] == native[1:], (who, task)
                out[f"{who}_{task}"] = {"python": round(python[0], 4), "native": round(native[0], 4)}
            ratios = [v["python"] / v["native"] for k, v in out.items() if k.endswith(task)]
            print(task, "median", round(statistics.median(ratios), 1), "range", round(min(ratios), 1), round(max(ratios), 1), flush=True)
    ratios = [v["python"] / v["native"] for v in out.values()]
    print("all", round(statistics.median(ratios), 1), round(min(ratios), 1), round(max(ratios), 1))
    (HERE / "bench.json").write_text(json.dumps(out, indent=1) + "\n")


main()
