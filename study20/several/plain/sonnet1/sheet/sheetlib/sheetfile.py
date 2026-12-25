"""Reading and writing the file of a sheet."""
import re
from dataclasses import dataclass, field

from .refs import CELL_PATTERN, COLUMNS, cell_name, parse_cell

_CELL_LINE = re.compile(r"(%s)\s*:\s*(.+)" % CELL_PATTERN, re.DOTALL)
_DECIMALS_LINE = re.compile(r"decimals\s+([A-Z])\s+([0-6])")


class BadFile(Exception):
    def __init__(self, line):
        super().__init__(line)
        self.line = line  # 0 if the file cannot be read


@dataclass
class Sheet:
    contents: dict = field(default_factory=dict)  # cell -> content
    decimals: dict = field(default_factory=dict)  # column number -> N


def read(path):
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        raise BadFile(0)
    sheet = Sheet()
    for number, raw in enumerate(data.split(b"\n"), 1):
        line = raw.decode("utf-8", "surrogateescape").strip()
        if not line or line.startswith("#"):
            continue
        cell_match = _CELL_LINE.fullmatch(line)
        decimals_match = _DECIMALS_LINE.fullmatch(line)
        if cell_match:
            cell = parse_cell(cell_match[1])
            if cell in sheet.contents:
                raise BadFile(number)
            sheet.contents[cell] = cell_match[2]
        elif decimals_match:
            column = COLUMNS.index(decimals_match[1])
            if column in sheet.decimals:
                raise BadFile(number)
            sheet.decimals[column] = int(decimals_match[2])
        else:
            raise BadFile(number)
    return sheet


def write(path, sheet):
    lines = ["decimals %s %d" % (COLUMNS[column], places)
             for column, places in sorted(sheet.decimals.items())]
    lines += ["%s: %s" % (cell_name(cell), content)
              for cell, content in sorted(sheet.contents.items())]
    write_text(path, "".join(line + "\n" for line in lines))


def write_text(path, text):
    with open(path, "w", encoding="utf-8", errors="surrogateescape",
              newline="") as handle:
        handle.write(text)
