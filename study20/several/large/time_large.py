"""Time the native programs of several files on the large inputs: time_large.py BUILD_DIR, which holds WHO.TASK.

The best of three runs each, in seconds, for CPython and for the build. A program gets 100 seconds per run.
"""
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def best(command, folder):
    times = []
    for _ in range(3):
        start = time.perf_counter()
        out = subprocess.run(command, cwd=folder, capture_output=True, timeout=100)
        times.append(time.perf_counter() - start)
    return min(times), (out.returncode, out.stdout)


def main():
    builds = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as home:
        subprocess.run([sys.executable, HERE / "gen.py", home], check=True)
        for task in ("kitchen", "migrate", "tracker", "sheet"):
            args = shlex.split((Path(home) / task / "args").read_text())
            for who in ("opus1", "opus2", "sonnet1", "sonnet2"):
                main_file = HERE.parent / "native" / who / task / "main.py"
                python, want = best([sys.executable, "-E", "-s", "-B", main_file, *args], Path(home) / task / "files")
                native, got = best([builds / f"{who}.{task}", *args], Path(home) / task / "files")
                print(f"{task:8} {who:8} {python:7.2f} {native:7.2f} {python / native:5.1f}x", "same" if want == got else "DIFFERENT", flush=True)


main()
