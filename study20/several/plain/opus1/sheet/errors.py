"""The ways in which a command can fail, each with its exit status."""


class SheetError(Exception):
    """A failure; `output` is the line for stdout, if there is one."""

    status = 1

    def __init__(self, message, output=None):
        super().__init__(message)
        self.output = output


class UsageError(SheetError):
    status = 2


class FileError(SheetError):
    """The file is missing (line 0) or wrong at the given line."""

    status = 3

    def __init__(self, path, line):
        output = f"error {path}:{line}"
        super().__init__(output, output)


class DoesNotFit(SheetError):
    status = 4

    def __init__(self):
        super().__init__("does not fit", "does not fit")
