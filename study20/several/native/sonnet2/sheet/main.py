"""Entry point: python3 sheet/main.py COMMAND ..."""
import sys

from cli import UsageError, parse_command_line
from commands import run_command


def main() -> int:
    sys.setrecursionlimit(20000)
    try:
        request = parse_command_line(sys.argv[1:])
    except UsageError as problem:
        sys.stderr.write("usage error: " + str(problem) + "\n")
        return 2
    return run_command(request)


if __name__ == "__main__":
    sys.exit(main())
