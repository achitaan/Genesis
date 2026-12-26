"""The ways in which a run can fail."""


class UsageError(Exception):
    """The command line is wrong (status 2)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class FileFormatError(Exception):
    """The file is missing (line 0) or wrong at a line (status 3)."""

    def __init__(self, path: str, line: int) -> None:
        super().__init__(path)
        self.path = path
        self.line = line


class FormulaError(Exception):
    """A formula does not have the right form."""
