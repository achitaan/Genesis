"""Entry point: python3 tracker/main.py COMMAND ..."""
import sys

from batch import run_batch
from cli import parse_command_line
from commands.dispatch import run_request
from readers import UsageError


def main() -> int:
    sys.setrecursionlimit(20000)
    try:
        request = parse_command_line(sys.argv[1:])
    except UsageError as problem:
        sys.stderr.write("usage error: " + str(problem) + "\n")
        return 2
    if request.command == "batch":
        return run_batch(request.store)
    return run_request(request)


if __name__ == "__main__":
    sys.exit(main())
