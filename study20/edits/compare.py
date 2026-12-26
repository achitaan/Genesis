"""Run the changed programs on the inputs of this folder: compare.py native|plain|again/native|again/plain BUILD_DIR, which holds WHO/TASK.

Counts the answers that differ from the reference solution, and the builds that differ from their own program under CPython."""
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import inputs

HERE = Path(__file__).parent
TASKS = ("templates", "jobs", "ciphers", "library", "rules", "belts", "matrices", "grades")
AUTHORS = ("opus1", "opus2", "sonnet1", "sonnet2")


def run(cmd, text):
    with tempfile.TemporaryDirectory() as folder:
        p = subprocess.run(cmd, input=text.encode(), capture_output=True, cwd=folder, timeout=60)
    return p.returncode, p.stdout


def main():
    group, builds = sys.argv[1], Path(sys.argv[2]).resolve()

    def one(case):
        name, text = case
        task = next(t for t in TASKS if name.startswith(t))
        python = [sys.executable, "-I"]
        want = run([*python, str(HERE / "reference" / f"{task}.py")], text)
        found = []
        for who in AUTHORS:
            got = run([*python, str(HERE / group / who / f"{task}.py")], text)
            native = run([str(builds / who / task)], text)
            found.append((who, name, got == want, native == got))
        return found

    with ThreadPoolExecutor(4) as pool:
        results = [r for found in pool.map(one, inputs.cases()) for r in found]
    for who, name, right, same in results:
        if not right or not same:
            print(who, name, "" if right else "differs from the reference", "" if same else "BUILD DIFFERS FROM CPYTHON")
    print(f"{group}: {len(results)} answers, {sum(not r[2] for r in results)} differ from the reference, "
          f"{sum(not r[3] for r in results)} builds differ from CPython")


main()
