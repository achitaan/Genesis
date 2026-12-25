"""Time the fifteenth set of longer programs under CPython and as native builds: bench.py BUILD_DIR. Medians of three runs."""
import json
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path

import inputs


def main():
    folder = Path(sys.argv[1])
    data = {task: inputs.big(task, random.Random(1)) for task in ("terms", "waterworks", "crates", "workshop")}
    out = {}
    for task, text in data.items():
        for who in ("opus1", "opus2", "sonnet1", "sonnet2"):
            name = f"longer15_{who}_{task}"
            if not (folder / name).exists():
                continue  # refused by the compiler
            runs = {}
            for kind, cmd in (("python", [sys.executable, "-I", str(folder / f"{name}.py")]), ("native", [str(folder / name)])):
                times = []
                for _ in range(3):
                    start = time.perf_counter()
                    p = subprocess.run(cmd, input=text.encode(), capture_output=True)
                    times.append(time.perf_counter() - start)
                runs[kind] = statistics.median(times), p.stdout, p.returncode
            assert runs["python"][1:] == runs["native"][1:], name
            out[name] = {k: round(v[0], 4) for k, v in runs.items()}
            print(name, out[name], round(runs["python"][0] / runs["native"][0], 1), flush=True)
        ratios = [v["python"] / v["native"] for k, v in out.items() if k.endswith(task)]
        print(task, "median ratio", round(statistics.median(ratios), 1), flush=True)
    (Path(__file__).parent / "bench.json").write_text(json.dumps(out, indent=1) + "\n")


main()
