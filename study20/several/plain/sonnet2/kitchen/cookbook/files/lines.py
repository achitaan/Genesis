"""Reading input files line by line."""
from ..errors import BadFile
from ..words import normalize


def read_lines(path, missing_is_empty=False):
    """(number, normalized text) of the lines that are not ignored, and more.

    Raises BadFile with line 0 if the file cannot be read.
    """
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as stream:
            text = stream.read()
    except (OSError, ValueError) as failure:
        if missing_is_empty and isinstance(failure, FileNotFoundError):
            return []
        raise BadFile(path, 0) from None
    numbered = ((number, normalize(line))
                for number, line in enumerate(text.split("\n"), 1))
    return [(number, line) for number, line in numbered
            if line and not line.startswith("#")]
