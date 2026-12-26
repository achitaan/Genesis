"""Reading a file as normalised, numbered lines."""
from ..errors import FileError
from ..text import normalise


def read_lines(path, missing_ok=False):
    """Yield (number, line) for the lines that are not empty or comments."""
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except FileNotFoundError:
        if missing_ok:
            return
        raise FileError(path, 0)
    except OSError:
        raise FileError(path, 0)
    for number, raw in enumerate(data.split(b"\n"), 1):
        try:
            line = normalise(raw.decode("utf-8"))
        except UnicodeDecodeError:
            raise FileError(path, number)
        if line and not line.startswith("#"):
            yield number, line
