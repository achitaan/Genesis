"""Run every version of the two programs on the 16 cases of its step: compare.py native|plain [BUILD_DIR].

Counts the results (exit status, output, files) that differ from those of the reference solution. With BUILD_DIR, which
holds WHO.TASK.STEP, it also counts the builds that differ from their own program under CPython. The programs move and delete
files, so they run in a sandbox where they can change only folders made for them.
"""
import collections
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "v20"))
import cases  # noqa: E402
import check  # noqa: E402
import sandbox  # noqa: E402

TASKS = [f"{name}.{step}" for name in ("tracker", "migrate") for step in range(1, 9)]
AUTHORS = ("opus1", "opus2", "sonnet1", "sonnet2")


def seen(r):
    return r.status, r.out, {name: data for name, data in r.files.items() if not name.endswith("/")}


def work(home, group, builds):
    if not sandbox.only(home):
        sys.exit("this system has no sandbox for the programs")

    def one(job):
        task, folder = job
        case, python = cases.read([], [folder])[0], [sys.executable, "-E", "-s", "-B"]
        want = seen(check.once([*python, str(HERE / "reference" / task / "main.py")], case, 60, home))
        found = []
        for who in AUTHORS:
            got = check.once([*python, str(HERE / group / who / task / "main.py")], case, 60, home)
            same = None if not builds else check.same(got, check.once([str(builds / f"{who}.{task}")], case, 60, home))
            found.append((who, task, folder.name, seen(got) == want, same))
        return found
    with ThreadPoolExecutor(4) as pool:
        return [r for found in pool.map(one, [(t, f) for t in TASKS for f in sorted((HERE / "cases" / t).iterdir())]) for r in found]


def main():
    group, builds = sys.argv[1], Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
    with tempfile.TemporaryDirectory() as home, ThreadPoolExecutor(1) as pool:
        results = pool.submit(work, home, group, builds).result()
    for key, n in sorted(collections.Counter(r[:2] for r in results if not r[3]).items()):
        print(*key, f"{n} results differ from the reference")
    native = [r[4] for r in results if r[4] is not None]
    print(f"{group}: {len(results)} results, {sum(not r[3] for r in results)} differ from the reference; "
          f"{len(native)} runs of builds, {native.count(False)} differ from CPython")


main()
