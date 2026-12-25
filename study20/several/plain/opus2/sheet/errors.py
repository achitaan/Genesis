"""Problems that end the program. (Errors in cells are values, see formula/values.py.)"""


class UsageError(Exception):
    """The command line is wrong."""


class SheetFileError(Exception):
    """The sheet file is missing (line 0) or has a wrong line."""

    def __init__(self, path, line):
        super().__init__(f"{path}:{line}")
        self.path = path
        self.line = line
