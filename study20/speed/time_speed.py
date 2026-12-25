"""Time native programs on large inputs, two builds against CPython: time_speed.py BEFORE AFTER OUT.json [SET...].

BEFORE and AFTER hold SET.WHO.TASK, SET being files, files2 or several. Every run gets a fresh copy of its folder, made
before the clock starts. The numbers are the best of five runs in seconds, start included. Output, exit code and the
folder afterwards are compared with CPython's.
"""
import hashlib
import json
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
TASKS = {"files": ("csvsum", "filer", "snips", "stock"), "files2": ("locales", "logwatch", "relnotes", "render"),
         "several": ("kitchen", "sheet", "migrate", "tracker")}
WHO = ("opus1", "opus2", "sonnet1", "sonnet2")


def state(folder):
    return hashlib.sha256(repr([(str(p.relative_to(folder)), p.read_bytes() if p.is_file() else None)
                                for p in sorted(folder.rglob("*"))]).encode()).hexdigest()


def once(command, start, work):
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(start, work)
    begin = time.perf_counter()
    done = subprocess.run(command, cwd=work, capture_output=True, timeout=100)
    return time.perf_counter() - begin, (done.returncode, done.stdout, state(work))


def main():
    before, after = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    rows = []
    with tempfile.TemporaryDirectory() as home:
        home = Path(home)
        subprocess.run([sys.executable, HERE / "speed/gen.py", home], check=True)
        subprocess.run([sys.executable, HERE / "several/large/gen.py", home], check=True)
        for name in sys.argv[4:] or TASKS:
            for task in TASKS[name]:
                args = shlex.split((home / task / "args").read_text())
                for who in WHO:
                    main_file = HERE / name / "native" / who / (f"{task}/main.py" if name == "several" else f"{task}.py")
                    commands = ([sys.executable, "-E", "-s", "-B", main_file], [before / f"{name}.{who}.{task}"], [after / f"{name}.{who}.{task}"])
                    best, seen = [100.0] * 3, set()
                    for _ in range(5):
                        for i, command in enumerate(commands):
                            if i or _ < 3:
                                took, result = once([*command, *args], home / task / "files", home / "work")
                                best[i] = min(best[i], took)
                                seen.add(result)
                    rows.append([name, task, who, *(round(t, 4) for t in best), len(seen) == 1, result[0]])
                    p, b, a = best
                    print(f"{name:8}{task:9}{who:8} {p:7.3f} {b:7.3f} {a:7.3f}   {p / b:5.1f}x {p / a:5.1f}x   {b / a:4.2f}",
                          "same" if len(seen) == 1 else "DIFFERENT", result[0], flush=True)
    Path(sys.argv[3]).write_text("[\n" + ",\n".join(map(json.dumps, rows)) + "\n]\n")


main()
