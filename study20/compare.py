"""Run programs under CPython and as native Genesis builds on the trial inputs and on damaged copies of them.

Usage: compare.py BUILD_DIR [name filter]. BUILD_DIR holds pairs NAME.py and NAME as written by corpus.py.
"""
import functools
import importlib.util
import os
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KITS = {"1.5": "study15/trials", "1.6": "study15/trials", "1.6-unseen": "study16/unseen", "1.6-round2": "study16/round2",
        "1.6-round3": "study16/round3", "1.6-loop": "study16/loop", "1.6-edit": "study16/edit",
        "fresh": "study20/fresh", "round2": "study20/round2", "round3": "study20/round3", "longer": "study20/longer", "longer2": "study20/longer2",
        "longer3": "study20/longer3", "longer4": "study20/longer4", "longer5": "study20/longer5", "longer6": "study20/longer6",
        "longer7": "study20/longer7", "longer8": "study20/longer8", "longer9": "study20/longer9", "longer10": "study20/longer10", "longer11": "study20/longer11", "longer12": "study20/longer12", "longer13": "study20/longer13", "longer14": "study20/longer14", "longer15": "study20/longer15", "longer16": "study20/longer16", "longer17": "study20/longer17"}
ENV = {**os.environ, "PYTHONHASHSEED": "0"}


@functools.cache
def cases(kit):
    folder = ROOT / KITS[kit]
    sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location("cases_" + kit, folder / ("inputs.py" if "study20" in KITS[kit] else "cases.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    sys.path.pop(0)
    return m.cases()


def damage(data, rng):
    lines = data.split("\n")
    for _ in range(rng.randint(1, 3)):
        i = rng.randrange(len(lines))
        f = lines[i].split(" ")
        k = rng.randrange(6)
        if k == 0:
            f[rng.randrange(len(f))] = rng.choice(["x", "-5", "0", "", "1_0", "+3", "99999999999999999999999", "\u00b2", "\u0663", "3.5", "-", "/", "="])
        elif k == 1:
            f.pop(rng.randrange(len(f)))
        elif k == 2:
            f.append(rng.choice(["x", "7", "a b"]))
        elif k == 3:
            lines.insert(i, rng.choice(["", " ", "\t", lines[rng.randrange(len(lines))]]))
            continue
        elif k == 4 and len(lines) > 1:
            lines.pop(i)
            continue
        else:
            f = [w.replace("0", "00") for w in f]
        lines[i] = " ".join(f)
    return "\n".join(lines)


def run(cmd, data):
    try:
        r = subprocess.run(cmd, input=data.encode(), capture_output=True, timeout=5, env=ENV)
        return r.returncode, r.stdout, r.stderr[-300:]
    except subprocess.TimeoutExpired:
        return "timeout", b"", b""


def error(r):
    """The error type and message, without the traceback or position."""
    last = r[2].decode(errors="replace").strip().splitlines()[-1:] if r[0] else []
    return last[0].split(": ", 1)[1] if last and ".py:" in last[0] else last[0] if last else ""


def one(job):
    name, folder = job
    kit = name.split("_")[0].removeprefix("trials-claude-")
    task = name.rsplit("_", 1)[1]
    rng = random.Random(name)
    inputs = [d for t, d in cases(kit) if t == task]
    small = [d for d in inputs if len(d) < 5000 and d]
    inputs += [damage(rng.choice(small), rng) for _ in range(40)] + ["", "\n"]
    bad = []
    for i, d in enumerate(inputs):
        a = run([sys.executable, "-I", folder / f"{name}.py"], d)
        b = run([folder / name], d)
        if a[:2] != b[:2] or error(a) != error(b):
            bad.append((i, d, a, b))
    return name, len(inputs), bad


def main():
    folder = Path(sys.argv[1])
    names = sorted(p.stem for p in folder.glob("*.py") if (folder / p.stem).exists() and (len(sys.argv) < 3 or sys.argv[2] in p.stem))
    total = wrong = 0
    with ThreadPoolExecutor(4) as ex:
        for name, n, bad in ex.map(one, [(n, folder) for n in names]):
            total += n
            wrong += len(bad)
            for i, d, a, b in bad[:1]:
                print(f"{name}: {len(bad)}/{n} differ, first input {i}: {d[:80]!r}\n  python  {a[0]} {a[1][-90:]!r} {a[2][-150:]!r}\n  genesis {b[0]} {b[1][-90:]!r} {b[2][-150:]!r}")
    print(f"{len(names)} programs, {total} runs, {wrong} differences")


if __name__ == "__main__":
    main()
