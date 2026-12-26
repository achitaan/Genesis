"""Time the seventh set of longer programs under CPython and as native builds: bench.py BUILD_DIR. Medians of three runs."""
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
    # Many sessions one after the other, in one run.
    many = {"knitting": 200, "lighting": 40, "sequence": 1, "escape": 1}
    data = {task: "\n".join("\n".join(getattr(inputs, f"gen_{task}")(random.Random(i))) for i in range(n)) + "\n" for task, n in many.items()}
    # One long chart and one building with many questions: these tasks read a single session.
    chart = data["sequence"].splitlines()
    actors = [x for x in chart if x.startswith("actor")]
    data["sequence"] = "\n".join(actors + [x for x in chart if x not in actors] * 60) + "\n"
    asked = data["escape"].splitlines()
    data["escape"] = "\n".join(asked + [x for x in asked if x.split()[0] in ("goal", "limit", "solve")] * 10) + "\n"
    out = {}
    for task, text in data.items():
        for who in ("opus1", "opus2", "sonnet1", "sonnet2"):
            name = f"longer7_{who}_{task}"
            runs = {}
            for kind, cmd in (("python", [sys.executable, "-I", str(folder / f"{name}.py")]), ("native", [str(folder / name)])):
                times = []
                for _ in range(3):
                    start = time.perf_counter()
                    p = subprocess.run(cmd, input=text.encode(), capture_output=True, check=True)
                    times.append(time.perf_counter() - start)
                runs[kind] = statistics.median(times), p.stdout
            assert runs["python"][1] == runs["native"][1], name
            out[name] = {k: round(v[0], 4) for k, v in runs.items()}
            print(name, out[name], round(runs["python"][0] / runs["native"][0], 1), flush=True)
        ratios = [v["python"] / v["native"] for k, v in out.items() if k.endswith(task)]
        print(task, "median ratio", round(statistics.median(ratios), 1), flush=True)
    (Path(__file__).parent / "bench.json").write_text(json.dumps(out, indent=1) + "\n")


main()
