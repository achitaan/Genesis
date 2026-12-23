"""Print the brief and start the clock."""

from pathlib import Path
import time

root = Path(__file__).resolve().parent
lang = (root / "lang").read_text()
print((root / "briefs/tasks.txt").read_text())
for path in sorted((root / "samples").glob("*.in")):
    print(f"--- {path.stem} sample input\n{path.read_text()}--- {path.stem} sample output\n{path.with_suffix('.out').read_text()}")
print((root / "briefs/genesis.txt").read_text() if lang == "genesis" else "Python 3.12 CLI")
print((root / "briefs/changes.txt").read_text())
print(f"""The programs to change are book, sheet, seats and plan in {root}/work. Edit them in place.
python3 {root}/try.py TASK FILE builds or loads a program, runs it on your own input file and prints the output.
python3 {root}/try.py TASK does the same with the old sample input. Nothing is compared.
python3 {root}/done.py stops the clock. Run it once, when you are satisfied.""", flush=True)
(root / "start").write_text(str(time.time_ns()))
