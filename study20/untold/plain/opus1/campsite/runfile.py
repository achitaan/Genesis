"""Files with commands for the command run."""

import re

from errors import UsageError

# A word in double quotes must be followed by a blank or the end of the line.
WORD = re.compile(r'[ \t]*(?:"([^"]*)"(?=[ \t]|$)|([^" \t][^ \t]*))')


def read_command_file(path):
    """The numbered lines of the file that hold commands."""
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as handle:
            lines = handle.read().split("\n")
    except (OSError, ValueError):
        raise UsageError("cannot read " + path)
    return [(number, line) for number, line in enumerate(lines, 1)
            if line.strip(" \t") and not line.startswith("#")]


def split_command(line):
    line = line.rstrip(" \t")
    words = []
    position = 0
    while position < len(line):
        match = WORD.match(line, position)
        if not match:
            raise UsageError("bad quotes")
        words.append(match[2] if match[1] is None else match[1])
        position = match.end()
    return words
