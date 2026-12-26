"""Reading the lines of the input files."""
from data.words import normalize


class FileProblem(Exception):
    """A file that is wrong; line 0 means it does not exist."""

    def __init__(self, path: str, line: int):
        super().__init__("error " + path + ":" + str(line))
        self.path = path
        self.line = line


class Line:
    def __init__(self, number: int, text: str):
        self.number = number
        self.text = text


def read_lines(path: str) -> list[Line]:
    """The lines that count, normalized, with their numbers."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
    except OSError:
        raise FileProblem(path, 0)
    lines: list[Line] = []
    number = 0
    for part in raw.split(b"\n"):
        number += 1
        try:
            text = normalize(part.decode("utf-8"))
        except UnicodeDecodeError:
            raise FileProblem(path, number)
        if text != "" and not text.startswith("#"):
            lines.append(Line(number, text))
    return lines
