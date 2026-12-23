"""Regenerate checks.json from the reference answers."""

import hashlib
import json
from pathlib import Path

from cases import cases
from oracle import ANSWERS

sha = lambda s: hashlib.sha256(s.encode()).hexdigest()
rows = [dict(task=t, stdin=sha(s), stdout=sha(ANSWERS[t](s))) for t, s in cases()]
Path(__file__).with_name("checks.json").write_text(json.dumps(rows, indent=1) + "\n")
