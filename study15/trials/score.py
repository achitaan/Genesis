"""Score a single trusted four-program submission using the frozen Evals oracle."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from cases import cases

ROOT = Path(__file__).resolve().parent
EXTENSIONS = {"python": "py", "genesis": "gen", "rust": "rs", "cpp": "cpp", "ts": "ts"}


def corpus():
    checks = json.loads((ROOT / "checks.json").read_text())
    inputs = cases()
    if len(inputs) != 43 or len(checks) != len(inputs):
        raise SystemExit("Expected 43 Evals checks")
    for i, ((task, data), check) in enumerate(zip(inputs, checks)):
        if task != check["task"] or hashlib.sha256(data.encode()).hexdigest() != check["stdin"]:
            raise SystemExit(f"Input drift at case {i}")
    return checks, inputs


def prepare(src, folder):
    exe = folder / "app"
    repo = ROOT.parents[1]
    if src.suffix == ".py":
        build = [sys.executable, "-I", "-c", "import ast,sys;ast.parse(open(sys.argv[1]).read())", src]
        cmd = [sys.executable, "-I", src]
    elif src.suffix == ".ts":
        modules = repo / "node_modules"
        build = [modules / ".bin/tsc", "--strict", "--target", "ES2022", "--module",
                 "commonjs", "--skipLibCheck", "--typeRoots", modules / "@types",
                 "--noEmitOnError", "--outDir", folder, src]
        cmd = ["node", folder / (src.stem + ".js")]
    else:
        compiler = {
            ".gen": [repo / "genesis", "build"],
            ".rs": ["rustc", "--edition=2021", "-O"],
            ".cpp": ["g++", "-std=c++20", "-O2"],
        }[src.suffix]
        build = [*compiler, src, "-o", exe]
        cmd = [exe]
    subprocess.run(build, cwd=folder, check=True, timeout=60)
    return cmd


def score(batch, lang):
    checks, inputs = corpus()
    passed = solved = 0
    for task in dict.fromkeys(t for t, _ in inputs):
        src = batch / f"{task}.{EXTENSIONS[lang]}"
        ids = [i for i, (t, _) in enumerate(inputs) if t == task]
        with tempfile.TemporaryDirectory() as tmp:
            if not src.is_file():
                print(f"Missing {src}")
                continue
            try:
                cmd = prepare(src, Path(tmp))
            except (subprocess.SubprocessError, OSError) as error:
                print(f"{task} build failed: {error}")
                continue
            failures = []
            for i in ids:
                try:
                    run = subprocess.run(cmd, input=inputs[i][1].encode(), cwd=tmp,
                                         capture_output=True, timeout=12)
                except subprocess.TimeoutExpired:
                    failures.append(i)
                    continue
                out = run.stdout
                if run.returncode or all(
                    hashlib.sha256(candidate).hexdigest() != checks[i]["stdout"]
                    for candidate in (out, out.removesuffix(b"\n"))
                ):
                    failures.append(i)
            count = len(ids) - len(failures)
            passed += count
            solved += not failures
            print(f"{task} {count}/{len(ids)} failed cases {failures}")
    print(f"{solved}/4 programs, {passed}/43 checks")
    return passed == 43


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("language", choices=EXTENSIONS)
    args = parser.parse_args()
    sys.exit(0 if score(args.batch.resolve(), args.language) else 1)
