"""Create one isolated workspace: setup.py DEST genesis|python."""

from pathlib import Path
import shutil
import sys

from cases import SAMPLES
from oracle import ANSWERS

root, repo = Path(__file__).resolve().parent, Path(__file__).resolve().parents[2]
dest, lang = Path(sys.argv[1]), sys.argv[2]
(dest / "samples").mkdir(parents=True)
for task, text in SAMPLES.items():
    (dest / f"samples/{task}.in").write_text(text)
    (dest / f"samples/{task}.out").write_text(ANSWERS[task](text) + "\n")
for name in ("start.py", "try.py", "done.py"):
    shutil.copy(root / name, dest)
shutil.copytree(root / "briefs", dest / "briefs", ignore=shutil.ignore_patterns("genesis.txt" if lang == "python" else ""))
(dest / "lang").write_text(lang)
if lang == "genesis":
    (dest / "v16").mkdir()
    for name in ("genesis", "runtime.o"):
        shutil.copy2(repo / "v16" / name, dest / "v16")
    shutil.copy2(repo / "genesis", dest)
