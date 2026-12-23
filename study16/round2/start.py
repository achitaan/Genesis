from pathlib import Path
import sys, time

root = Path(__file__).resolve().parent
wave, lang = (sys.argv[1:] + ["", ""])[:2]
stage = sys.argv[3] if len(sys.argv) == 4 else "guided"
if len(sys.argv) not in (3, 4) or stage not in ("fresh", "guided") or not wave.isalnum() or lang not in ("python", "genesis", "rust", "ts", "cpp"):
    raise SystemExit("usage: start.py WAVE LANGUAGE [guided|fresh]")
ext = {"genesis": "gen", "python": "py", "rust": "rs", "ts": "ts", "cpp": "cpp"}[lang]
dest = Path.cwd() / wave / lang
dest.mkdir(parents=True)
print((root / "briefs/tasks.txt").read_text())
print(
    dict(
        genesis=(root / "briefs" / ("fresh.txt" if stage == "fresh" else "genesis.txt")).read_text(),
        python="Python 3.12 CLI",
        rust="Rust edition 2021 CLI",
        ts="TypeScript strict ES2022 CommonJS CLI compiled individually, Node types available",
        cpp="GNU C++20 CLI",
    )[lang]
)
print(
    "Write sessions,latency,dispatch,invoice files with extension ." + ext + " to " + str(dest),
    flush=True,
)
(dest / "start").write_text(str(time.time_ns()))
