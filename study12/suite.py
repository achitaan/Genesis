"""Reuse the 1.1 fixtures and tuned competitors with the 1.2 compiler."""

from pathlib import Path
import runpy
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "study11"))
import generation

generation.compiler = root / "v12/genesis"
runpy.run_path(str(root / "study11/suite.py"), run_name="__main__")
