"""The files of the command run."""
from errors import UsageError


def read(path):
    """The lines of the file; a file that cannot be read is a usage error."""
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as handle:
            return handle.read().split("\n")
    except (OSError, ValueError):
        raise UsageError("cannot read %s" % path)


def split_words(line):
    """Words separated by blanks; "..." makes one word."""
    words = []
    at, end = 0, len(line)
    while at < end:
        if line[at] in " \t":
            at += 1
        elif line[at] == '"':
            close = line.find('"', at + 1)
            if close < 0 or (close + 1 < end and line[close + 1] not in " \t"):
                raise UsageError("bad quotes")
            words.append(line[at + 1:close])
            at = close + 1
        else:
            stop = at
            while stop < end and line[stop] not in " \t":
                stop += 1
            words.append(line[at:stop])
            at = stop
    return words


def commands(lines):
    """Yields (line number, line) for the lines that hold a command."""
    for number, line in enumerate(lines, 1):
        if line.strip(" \t") and not line.startswith("#"):
            yield number, line
