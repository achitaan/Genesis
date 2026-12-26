"""The ways in which a run of the program can fail."""


class UsageError(Exception):
    """The command line is wrong."""


class FileError(Exception):
    """A file is missing (line 0) or has a wrong line."""

    def __init__(self, path: str, line: int) -> None:
        super().__init__(f"error {path}:{line}")


class UnusableRecipe(Exception):
    """A recipe on the command line is unknown or bad."""
