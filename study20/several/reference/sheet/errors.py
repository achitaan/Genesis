"""Exit statuses, the exception that ends a run, and errors inside cells."""

PROBLEMS = 1
USAGE = 2
BROKEN_FILE = 3
IMPOSSIBLE = 4


class Stop(Exception):
    def __init__(self, status, lines=()):
        super().__init__(status)
        self.status = status
        self.lines = list(lines)


class CellError(Exception):
    """The error value of a cell, such as #VALUE!."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


SYNTAX = "#SYNTAX!"
NAME = "#NAME!"
REF = "#REF!"
VALUE = "#VALUE!"
DIVISION = "#DIV/0!"
CYCLE = "#CYCLE!"
MISSING = "#N/A!"
