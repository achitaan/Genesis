"""Run every program on the 40 cases of its task: compare.py PROGRAMS [BUILD_DIR].

PROGRAMS is a folder with WHO/TASK.py or WHO/TASK/main.py, such as plain. Counts the results (exit status,
output, files) that differ from those of the reference solution. With BUILD_DIR, which holds WHO.TASK, it also counts the
builds that differ from their own program under CPython. The programs run in a sandbox where they can change only folders
made for them.
"""
import collections
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "v20"))
import cases  # noqa: E402
import check  # noqa: E402
import sandbox  # noqa: E402

TASKS = ("journey", "campsite", "reactions", "concord", "zonebook", "subtitles")
AUTHORS = tuple(f"{m}{i}" for m in ("opus", "sonnet") for i in (1, 2, 3, 4))
PYTHON = [sys.executable, "-E", "-s", "-B"]


def main_file(folder, task):
    return folder / f"{task}.py" if (folder / f"{task}.py").exists() else folder / task / "main.py"


def seen(r):
    return r.status, r.out, {name: data for name, data in r.files.items() if not name.endswith("/")}


def work(home, group, builds):
    if not sandbox.only(home):
        sys.exit("this system has no sandbox for the programs")

    def one(job):
        task, folder = job
        case = cases.read([], [folder])[0]
        want = seen(check.once([*PYTHON, str(main_file(HERE / "reference", task))], case, 60, home))
        found = []
        for who in AUTHORS:
            got = check.once([*PYTHON, str(main_file(group / who, task))], case, 60, home)
            build = builds and builds / f"{who}.{task}"
            same = None if not build or not build.exists() else check.same(got, check.once([str(build)], case, 60, home))
            found.append((task, who, folder.name, seen(got) == want, same))
        return found
    with ThreadPoolExecutor(4) as pool:
        return [r for found in pool.map(one, [(t, f) for t in TASKS for f in sorted((HERE / "cases" / t).iterdir())]) for r in found]


def main():
    group, builds = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
    with tempfile.TemporaryDirectory() as home, ThreadPoolExecutor(1) as pool:
        results = pool.submit(work, home, group, builds).result()
    wrong = collections.defaultdict(list)
    for r in results:
        if not r[3]:
            wrong[r[:2]].append(r[2])
    for key, names in sorted(wrong.items()):
        print(*key, f"{len(names)} results differ from the reference:", *names)
    native = [r[4] for r in results if r[4] is not None]
    for r in results:
        if r[4] is False:
            print("build differs from CPython:", *r[:3])
    print(f"{group.name}: {len(results)} results, {sum(not r[3] for r in results)} differ from the reference; "
          f"{len(native)} runs of builds, {native.count(False)} differ from CPython")


main()
