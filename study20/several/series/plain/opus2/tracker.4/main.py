"""tracker: the open issues of a project in a folder of text files."""

import sys

from batch import run_batch
from commandline import parse_command_line
from commands import run_words
from errors import UsageError


def main() -> int:
    words = sys.argv[1:]
    if words and words[0] == "batch":
        try:
            request = parse_command_line(words)
        except UsageError as error:
            sys.stderr.write("tracker: " + error.message + "\n")
            return 2
        result = run_batch(sys.stdin.read(), request.folder)
    else:
        result = run_words(words)
    sys.stderr.write(result.complaint)
    sys.stdout.write(result.output)
    return result.status


if __name__ == "__main__":
    sys.exit(main())
