"""Many commands from stdin."""
import shlex

from .arguments import parse
from .errors import UsageError


def run(lines, store, run_one):
    """Run the lines until one fails; run_one(parse) returns its status."""
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.strip().startswith("#"):
            continue

        def request(line=line):
            try:
                words = shlex.split(line)
            except ValueError:
                raise UsageError("quote not closed")
            found = parse(words, in_batch=True)
            found.store = store
            return found

        status = run_one(request)
        if status:
            print("stopped at line %d" % number)
            return status
    return 0
