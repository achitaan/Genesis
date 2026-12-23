"""Print the brief and start the clock."""

from pathlib import Path
import time

root = Path(__file__).resolve().parent
lang = (root / "lang").read_text()
print((root / "briefs/tasks.txt").read_text())
for path in sorted((root / "samples").glob("*.in")):
    print(f"--- {path.stem} sample input\n{path.read_text()}--- {path.stem} sample output\n{path.with_suffix('.out').read_text()}")
print((root / "briefs/genesis.txt").read_text() if lang == "genesis" else "Python 3.12 CLI")
ext = "gen" if lang == "genesis" else "py"
(root / "work").mkdir()
print(f"""Write book.{ext}, sheet.{ext}, seats.{ext} and plan.{ext} in {root}/work.
python3 {root}/try.py TASK builds or loads work/TASK.{ext} and compares it with the sample. With no TASK it tries all four.
python3 {root}/try.py TASK FILE runs it on your own input file and prints the output.
python3 {root}/done.py stops the clock. Run it once, when you are satisfied.""", flush=True)
(root / "start").write_text(str(time.time_ns()))
