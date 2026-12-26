"""The ways in which a command can fail, each with its exit status."""


class KitchenError(Exception):
    """A failure; `output` is the line for stdout, if there is one."""

    status = 1

    def __init__(self, message, output=None):
        super().__init__(message)
        self.output = output


class UsageError(KitchenError):
    status = 2


class FileError(KitchenError):
    """An input file is missing (line 0) or wrong at the given line."""

    status = 3

    def __init__(self, path, line):
        text = f"error {path}:{line}"
        super().__init__(text, text)


class NotPossible(KitchenError):
    status = 4

    def __init__(self, output):
        super().__init__(output, output)
