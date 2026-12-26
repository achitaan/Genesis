"""Time the trial programs on larger inputs: CPython, the same file compiled natively, and Genesis 1.6.

Usage: bench.py BUILD_DIR SUBMISSIONS [lines]. SUBMISSIONS holds the trials-claude-* folders.
"""
import json
import random
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATES = "dispatching provisioning running uploading completed failed terminating cancelling cancelled timed_out queued".split()


def inputs(n):
    r = random.Random(20)
    u = lambda p, k: f"{p}{r.randrange(k)}"
    rows = lambda f: "\n".join(f(i) for i in range(n)) + "\n"
    ids = [f"u{i}" for i in range(n // 3)]
    ts = sorted(r.randrange(10**9) for _ in range(n))
    return {
        ("1.5", "cost"): rows(lambda i: f"{r.randrange(1, 66000)} {r.randrange(1, 262144)} {r.randrange(1, 86400)} {r.randrange(86400)} {r.randrange(1, 11)}"),
        ("1.5", "history"): rows(lambda i: f"{u('job', n // 8)} {r.choice(STATES)}"),
        ("1.5", "paired"): "higher\n" + " ".join(ids) + "\n" + rows(lambda i: f"{'BC'[i % 2]} {ids[i // 2 % len(ids)]} {'ok' if r.random() < .9 else 'error'} {r.randrange(1000)}"),
        ("1.6-round2", "sessions"): "300\n" + rows(lambda i: f"{u('u', n // 50)} {r.randrange(10**7)} {u('p', 500)}"),
        ("1.6-round2", "latency"): "500\n" + rows(lambda i: f"{u('r', 200)} {r.choice([200, 200, 404, 500, 99])} {r.randrange(2000)}"),
        ("1.6-round2", "invoice"): "100000 500\n" + rows(lambda i: f"item {u('c', n // 10)} {r.randrange(1, 1000)} {r.randrange(10**5)} {r.randrange(10**4)}" if r.random() < .95 else f"coupon {u('c', n // 10)} {r.randrange(101)}"),
        ("1.6-round3", "standings"): "3 1\n" + rows(lambda i: f"{u('t', 500)} {r.randrange(6)} {u('t', 500)} {r.randrange(6)}"),
        ("1.6-round3", "limiter"): "1000 3\n" + rows(lambda i: f"{ts[i] // 1000} {u('c', 2000)} {r.randrange(1500)}"),
        ("1.6-unseen", "ledger"): "5\n" + "".join(f"open a{i} {r.randrange(10**6)}\n" for i in range(5000)) + rows(lambda i: f"move {u('a', 5100)} {u('a', 5100)} {r.randrange(10**4)}" if i % 3 else f"deposit {u('a', 5000)} {r.randrange(10**5)}"),
        ("1.6-unseen", "rooms"): "10\n" + rows(lambda i: (lambda a: f"{u('r', 3000)} {a} {a + r.randrange(1, 900)}")(r.randrange(90000))),
        ("1.6-unseen", "rank"): "1000\n" + rows(lambda i: f"{u('p', n // 4)} {r.randrange(10**6)} {r.randrange(86400)}"),
    }


def clock(cmd, path, passes):
    best = []
    for _ in range(passes):
        with open(path) as f:
            t = time.perf_counter()
            p = subprocess.run(cmd, stdin=f, capture_output=True, timeout=60)
            best.append(time.perf_counter() - t)
        if p.returncode:
            return None, None
    return statistics.median(best), p.stdout.rstrip(b"\n")


def main():
    native, subs = Path(sys.argv[1]), Path(sys.argv[2])
    n = int(sys.argv[3]) if len(sys.argv) > 3 else 200000
    out = []
    print(f"| Task | CPython ms | Native ms | Speedup | Genesis 1.6 ms |\n|---|---:|---:|---:|---:|")
    with tempfile.TemporaryDirectory() as tmp:
        for (kit, task), data in inputs(n).items():
            path = Path(tmp) / task
            path.write_text(data)
            cells = {"python": [], "native": [], "genesis16": []}
            for who in "abcd":
                src = subs / f"trials-claude-{kit}/submissions/{who}-python/{task}.py"
                exe = native / f"trials-claude-{kit}_{who}-python_{task}"
                a, want = clock([sys.executable, "-I", src], path, 3)
                b, got = clock([exe], path, 5)
                if a is None or b is None or want != got:
                    raise SystemExit(f"{kit} {who} {task}: outputs differ")
                cells["python"].append(a), cells["native"].append(b)
                gen = subs / f"trials-claude-{kit}/submissions/{who}-genesis/{task}.gen"
                old = Path(tmp) / f"{task}-{who}"
                if subprocess.run([ROOT / "genesis", "build", gen, "-o", old], capture_output=True).returncode == 0:
                    c, got = clock([old], path, 3)
                    if c is not None and got == want:
                        cells["genesis16"].append(c)
            ms = {k: [round(x * 1000, 2) for x in v] for k, v in cells.items()}
            out.append({"kit": kit, "task": task, "lines": n, "ms": ms})
            m = {k: statistics.mean(v) if v else None for k, v in ms.items()}
            old = f"{m['genesis16']:.1f} ({len(ms['genesis16'])} of 4)" if m["genesis16"] else "-"
            print(f"| {task} | {m['python']:.0f} | {m['native']:.1f} | {m['python'] / m['native']:.1f}x | {old} |", flush=True)
    (Path(__file__).parent / "bench.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
