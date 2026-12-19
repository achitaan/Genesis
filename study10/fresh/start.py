from pathlib import Path
import sys, time

root = Path(__file__).resolve().parent
wave, lang = sys.argv[1:]
dest = root / wave / lang
dest.mkdir(parents=True)
print(
    (root / (lang + ".txt")).read_text(), (root / "tasks.txt").read_text(), flush=True
)
(dest / "start").write_text(str(time.time_ns()))
