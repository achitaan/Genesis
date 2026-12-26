"""Running a command and turning failures into output and status."""
import sys

from . import batch
from .arguments import parse
from .commands import COMMANDS
from .errors import TrackerError, UsageError


def _report(error):
    if isinstance(error, UsageError):
        print("tracker: %s" % error, file=sys.stderr)
    else:
        print(error)
    return error.status


def run_one(make_request):
    try:
        request = make_request()
        sys.stdout.write(COMMANDS[request.command](request))
    except TrackerError as error:
        return _report(error)
    except OSError as error:
        print("tracker: %s" % error, file=sys.stderr)
        return 1
    return 0


def main(argv):
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape",
                           newline="\n")
    try:
        request = parse(argv)
    except UsageError as error:
        return _report(error)
    if request.command == "batch":
        lines = sys.stdin.read().split("\n")
        return batch.run(lines, request.store, run_one)
    return run_one(lambda: request)
