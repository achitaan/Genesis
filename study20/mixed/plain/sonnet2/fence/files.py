"""Reading and writing text files."""
from errors import Unusable

ENCODING = ("utf-8", "surrogateescape")


def read_lines(path):
    """The lines of a file as (number, parts), without comments and blanks.

    Raises OSError or ValueError if the file cannot be read.
    """
    with open(path, "rb") as handle:
        text = handle.read().decode(*ENCODING)
    lines = []
    for number, line in enumerate(text.replace("\r\n", "\n").split("\n"), 1):
        parts = [p for p in line.split("#", 1)[0].replace("\t", " ").split(" ")
                 if p]
        if parts:
            lines.append((number, parts))
    return lines


def write(path, text):
    try:
        with open(path, "wb") as handle:
            handle.write(text.encode(*ENCODING))
    except (OSError, ValueError) as error:
        raise Unusable(str(error))
