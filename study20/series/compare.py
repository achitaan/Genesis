"""Run every version of the two programs on the inputs of its step: compare.py native|plain [BUILD_DIR].

Counts the answers that differ from the reference solution of that step. With BUILD_DIR, which holds WHO.TASK.STEP,
it also counts the builds that differ from their own program under CPython."""
import collections
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import inputs

HERE = Path(__file__).resolve().parent


def run(cmd, text):
    with tempfile.TemporaryDirectory() as folder:
        p = subprocess.run(cmd, input=text.encode(), capture_output=True, cwd=folder, timeout=60)
    return p.returncode, p.stdout


def main():
    group, builds = sys.argv[1], Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
    authors = sorted(p.name for p in (HERE / group).iterdir() if p.is_dir())

    def one(case):
        task, step, _, text = case
        python = [sys.executable, "-I"]
        want = run([*python, HERE / "reference" / f"{task}.{step}.py"], text)
        found = []
        for who in authors:
            got = run([*python, HERE / group / who / f"{task}.{step}.py"], text)
            build = builds and builds / f"{who}.{task}.{step}"
            found.append((who, task, step, got == want, None if not build or not build.exists() else run([build], text) == got))
        return found

    with ThreadPoolExecutor(4) as pool:
        results = [r for found in pool.map(one, inputs.cases()) for r in found]
    for key, n in sorted(collections.Counter(r[:3] for r in results if not r[3]).items()):
        print(*key, f"{n} answers differ from the reference")
    native = [r[4] for r in results if r[4] is not None]
    print(f"{group}: {len(results)} answers, {sum(not r[3] for r in results)} differ from the reference; "
          f"{len(native)} runs of builds, {native.count(False)} differ from CPython")


main()
