"""Build and run a program. Every attempt is logged to tries.jsonl."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

root = Path(__file__).resolve().parent
lang = (root / "lang").read_text()


def attempt(task, file=None):
    src = root / "work" / (task + (".gen" if lang == "genesis" else ".py"))
    source = Path(file) if file else root / f"samples/{task}.in"
    row = dict(at=time.time_ns(), task=task, own_input=bool(file), stage="ok")
    with tempfile.TemporaryDirectory() as tmp:
        if lang == "genesis":
            exe = Path(tmp) / "app"
            build = subprocess.run([root / "genesis", "build", src, "-o", exe], capture_output=True, text=True)
            cmd = [exe]
        else:
            build = subprocess.run([sys.executable, "-I", "-c", "import ast,sys;ast.parse(open(sys.argv[1]).read())", src], capture_output=True, text=True)
            cmd = [sys.executable, "-I", src]
        if build.returncode:
            row.update(stage="rejected", error=build.stderr[-1500:])
            print(f"{task}: REJECTED\n{build.stderr}")
        else:
            try:
                run = subprocess.run(cmd, input=source.read_bytes(), capture_output=True, timeout=20)
                out, code, err = run.stdout.decode(), run.returncode, run.stderr.decode()
            except subprocess.TimeoutExpired:
                out, code, err = "", "timeout", ""
            if code:
                row.update(stage="crashed", error=err[-1500:])
                print(f"{task}: exit {code}\n{out}{err}")
            elif file:
                print(out)
            elif out.rstrip("\n") != source.with_suffix(".out").read_text().rstrip("\n"):
                row.update(stage="wrong")
                print(f"{task}: WRONG, got\n{out}")
            else:
                print(f"{task}: sample passes")
    with (root / "tries.jsonl").open("a") as log:
        log.write(json.dumps(row) + "\n")


if len(sys.argv) > 1:
    attempt(*sys.argv[1:3])
else:
    for name in ("book", "sheet", "seats", "plan"):
        attempt(name)
