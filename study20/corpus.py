"""Build Python files with the experimental compiler. Usage: corpus.py OUT FILES... (names come from the last folders)."""
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

GENESIS = Path(__file__).resolve().parents[1] / "v20/genesis.py"


def name(path):
    kit = next((p for p in path.parts if p.startswith("trials-claude-") or p in ("round2", "round3", "longer", "longer2", "longer3", "longer4", "longer5", "longer6", "longer7", "longer8") and "study20" in path.parts), "fresh")
    return f"{kit}_{path.parent.name}_{path.stem}"


def build(job):
    path, out = job
    target = out / name(path)
    target.with_suffix(target.suffix + ".py").write_text(path.read_text())
    src = Path(f"{target}.py")
    t = time.perf_counter()
    r = subprocess.run([sys.executable, GENESIS, "build", "--no-check", "--no-fallback", src, "-o", target], capture_output=True, text=True)
    t = time.perf_counter() - t
    p = subprocess.run([sys.executable, GENESIS, "prove", src], capture_output=True, text=True).stdout.splitlines()[-1:]
    n = [int(w) for w in p[0].replace(",", "").split() if w.isdigit()] if p and not r.returncode else []
    return {"program": name(path), "built": not r.returncode, "seconds": round(t, 2), "proof": n, "message": r.stderr[:400]}


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    files = [Path(f).resolve() for f in sys.argv[2:]]
    with ThreadPoolExecutor(4) as ex:
        rows = list(ex.map(build, [(f, out) for f in files]))
    ok = [r for r in rows if r["built"]]
    total = [sum(r["proof"][i] for r in ok) for i in range(4)] if ok else []
    print(f"{len(ok)} of {len(rows)} build. Proved, handled, checked at run time, loops not proved to end: {total}. Median build {sorted(r['seconds'] for r in rows)[len(rows) // 2]} s with 4 at once")
    for r in rows:
        if not r["built"]:
            print(r["program"], r["message"])
    (out / "corpus.json").write_text(json.dumps(rows, indent=1) + "\n")


if __name__ == "__main__":
    main()
