"""snippets.py FILE...: every '### name' part of a file is a program; compare its native build with CPython."""
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def one(part):
    name, src = part
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / f"{name}.py"
        p.write_text(src)
        want = subprocess.run([sys.executable, "-I", p], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        built = subprocess.run([sys.executable, HERE / "genesis.py", "build", "--no-check", "--no-fallback", p, "-o", f"{d}/b"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if built.returncode:
            return name, "refused: " + (built.stderr.strip().splitlines() or [""])[0][-150:]
        got = subprocess.run([f"{d}/b"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return name, "" if (want.stdout, want.returncode) == (got.stdout, got.returncode) else "differs"


parts = [x for f in sys.argv[1:] for x in re.findall(r"(?ms)^### (\w+)\n(.*?)(?=^### |\Z)", Path(f).read_text())]
with ThreadPoolExecutor(4) as ex:
    bad = [(n, r) for n, r in ex.map(one, parts) if r]
for n, r in bad:
    print(n, r)
print(f"{len(parts)} programs, {len(bad)} refused or different")
sys.exit(bool(bad))
