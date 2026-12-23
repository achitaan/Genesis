"""Time the longer programs under CPython and as native builds: bench.py BUILD_DIR. Medians of five runs."""
import json
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path

import inputs

SOURCE = r'''run
fn fib(n) { if n < 2 { return n; } return fib(n - 1) + fib(n - 2); }
print fib(20);
let i = 0; let total = 0;
while i < 60000 { if i % 3 == 0 or i % 5 == 0 { set total = total + i; } set i = i + 1; }
print total;
let xs = []; set i = 0; while i < 1500 { set xs = push(xs, i * 7919 % 1009); set i = i + 1; }
fn sort(v) { if len(v) < 2 { return v; } let lo = []; let hi = []; let k = 1;
  while k < len(v) { if v[k] < v[0] { set lo = push(lo, v[k]); } else { set hi = push(hi, v[k]); } set k = k + 1; }
  return sort(lo) + [v[0]] + sort(hi); }
print sort(xs)[700];
'''


def main():
    folder = Path(sys.argv[1])
    r = random.Random(5)
    ships = [f"ship s{i} {r.randrange(40, 180)} {r.randrange(4, 12)} {r.randrange(1, 900)} {r.randrange(3000)} {r.randrange(4)}" for i in range(3000)]
    harbor = ["limit 20000", "cranes 40 9 4"] + [f"tide {t * 6} {r.randrange(-3, 5)}" for t in range(2000)] + [f"berth b{i} {r.randrange(80, 200)} {r.randrange(8, 14)}" for i in range(20)] + ships + [f"report {k}" for k in ("log", "ships", "berths", "summary")]
    data = {"wick": SOURCE, "vault": inputs.vault(r, 1500), "harbor": "\n".join(harbor) + "\n",
            "folio": "render\n" + "\n\n".join(" ".join(r.choice("plain text is durable and numbers in long columns".split()) for _ in range(120)) for _ in range(8000)) + "\n"}
    out = {}
    for task, text in data.items():
        for who in ("opus1", "opus2", "sonnet1", "sonnet2"):
            name = f"longer_{who}_{task}"
            runs = {}
            for kind, cmd in (("python", [sys.executable, "-I", str(folder / f"{name}.py")]), ("native", [str(folder / name)])):
                times = []
                for _ in range(5):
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
