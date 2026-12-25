"""Problems that end the program."""


class UsageError(Exception):
    """The command line is wrong."""


class FileFormError(Exception):
    """A file is missing (line 0) or wrong in some line."""

    def __init__(self, path, line):
        super().__init__(f"{path}:{line}")
        self.path = path
        self.line = line
