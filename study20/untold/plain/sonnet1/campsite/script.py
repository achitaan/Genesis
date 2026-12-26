"""The words of a line in the FILE of a run."""
import re

from commands import UsageError

WORD = re.compile(r'[ \t]*(?:"([^"]*)"(?=[ \t]|$)|([^" \t][^ \t]*))')


def split(line):
    words, position = [], 0
    line = line.rstrip(" \t")
    while position < len(line):
        match = WORD.match(line, position)
        if match is None:
            raise UsageError("quote not closed")
        words.append(match[1] if match[1] is not None else match[2])
        position = match.end()
    return words


def command_lines(text):
    """(line number, line) for every line that holds a command."""
    for number, line in enumerate(text.split("\n"), 1):
        if line.strip(" \t") and not line.startswith("#"):
            yield number, line
