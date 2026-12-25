"""Reading and writing the sheet file."""
import re

from .refs import CELL_PATTERN, LETTERS, parse_cell

_CELL_LINE = re.compile(rf"({CELL_PATTERN})\s*:(.*)", re.DOTALL)


class BadFile(Exception):
    def __init__(self, path, line):
        super().__init__(path, line)
        self.path = path
        self.line = line


class Sheet:
    def __init__(self):
        self.contents = {}  # Cell -> content as written
        self.decimals = {}  # column index -> number of decimals

    def put(self, cell, content):
        """Set a cell; empty content removes it."""
        if content:
            self.contents[cell] = content
        else:
            self.contents.pop(cell, None)


def load(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as stream:
            lines = stream.read().split("\n")
    except (OSError, ValueError):
        raise BadFile(path, 0) from None
    sheet = Sheet()
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if line and not line.startswith("#") and not _read_line(sheet, line):
            raise BadFile(path, number)
    return sheet


def _read_line(sheet, line):
    """Add one line to the sheet; False if it is wrong or a repetition."""
    words = line.split()
    if words[0] == "decimals":
        if not (len(words) == 3 and len(words[1]) == 1 and words[1] in LETTERS
                and len(words[2]) == 1 and words[2] in "0123456"):
            return False
        column = LETTERS.index(words[1])
        if column in sheet.decimals:
            return False
        sheet.decimals[column] = int(words[2])
        return True
    match = _CELL_LINE.fullmatch(line)
    if not match:
        return False
    cell = parse_cell(match[1])
    content = match[2].strip()
    if not content or cell in sheet.contents:
        return False
    sheet.contents[cell] = content
    return True


def save(sheet, path):
    lines = [f"decimals {LETTERS[column]} {places}"
             for column, places in sorted(sheet.decimals.items())]
    lines += [f"{cell.name}: {content}"
              for cell, content in sorted(sheet.contents.items())]
    write_text(path, "".join(line + "\n" for line in lines))


def write_text(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape") as stream:
        stream.write(text)
