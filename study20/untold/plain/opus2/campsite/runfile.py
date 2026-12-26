"""The command run: carrying out the commands in a file."""
import re

from commands import CHANGING, parse_command
from errors import Refused, UsageError

_WORD = re.compile(r'[ \t]*(?:"([^"]*)"(?=[ \t]|$)|([^" \t][^ \t]*))')


def read_lines(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as file:
            return file.read().split("\n")
    except (OSError, ValueError):
        raise UsageError from None


def split_command(line):
    """The words of a line, with quoted words."""
    line = line.rstrip(" \t")
    words = []
    position = 0
    while position < len(line):
        match = _WORD.match(line, position)
        if not match:
            raise UsageError
        words.append(match[2] if match[1] is None else match[1])
        position = match.end()
    return words


def run_lines(office, lines, output):
    """Carries out the commands, appending to output. Returns (exit status, bookings changed)."""
    changed = False
    for number, line in enumerate(lines, 1):
        if line.startswith("#") or not line.strip(" \t"):
            continue
        try:
            words = split_command(line)
            output.extend(parse_command(words)(office))
        except UsageError:
            output.append(f"line {number}: not understood")
            return 2, False
        except Refused as refusal:
            output.append(f"line {number}: refused: {refusal}")
            return 1, False
        changed = changed or words[0] in CHANGING
    return 0, changed
