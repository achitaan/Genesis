"""Time programs and their builds on the large inputs: time_large.py PROGRAMS BUILD_DIR OUT.json.

PROGRAMS holds WHO/TASK.py or WHO/TASK/main.py, BUILD_DIR holds WHO.TASK. Best of three runs in seconds, startup
included; every run gets a fresh copy of its folder before the clock starts. Output, exit code and the folder
afterwards are compared.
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

HERE = Path(__file__).resolve().parent
TASKS = ("regatta", "soundlaw", "gates", "fence", "timeclock", "orient")


def state(folder):
    return hashlib.sha256(repr([(str(p.relative_to(folder)), p.read_bytes() if p.is_file() else None)
                                for p in sorted(folder.rglob("*"))]).encode()).hexdigest()


def best(command, task, work):
    times, seen = [], set()
    text = (task / "stdin").read_bytes() if (task / "stdin").exists() else b""
    for _ in range(3):
        shutil.rmtree(work, ignore_errors=True)
        shutil.copytree(task / "files", work)
        begin = time.perf_counter()
        done = subprocess.run([*command, *shlex.split((task / "args").read_text())], cwd=work, input=text, capture_output=True, timeout=300)
        times.append(time.perf_counter() - begin)
        seen.add((done.returncode, done.stdout, state(work)))
    return min(times), seen


def main():
    group, builds, rows = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), []
    with tempfile.TemporaryDirectory() as home:
        home = Path(home)
        for part in "ab":
            subprocess.run([sys.executable, HERE / f"large_{part}.py", home], check=True)
        for task in TASKS:
            for who in ("opus1", "opus2", "sonnet1", "sonnet2"):
                main_file, build = group / who / f"{task}.py", builds / f"{who}.{task}"
                if not main_file.exists():
                    main_file = group / who / task / "main.py"
                if not build.exists():
                    continue
                python, want = best([sys.executable, "-E", "-s", "-B", main_file], home / task, home / "work")
                native, got = best([build], home / task, home / "work")
                rows.append([task, who, round(python, 4), round(native, 4), want == got and len(want) == 1, [r[0] for r in want][0]])
                print(f"{task:10}{who:8} {python:8.3f} {native:8.3f} {python / native:6.1f}x", "same" if rows[-1][4] else "DIFFERENT", rows[-1][5], flush=True)
    Path(sys.argv[3]).write_text("[\n" + ",\n".join(map(json.dumps, rows)) + "\n]\n")


main()
