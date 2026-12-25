"""The errors that end the program."""


class UsageError(Exception):
    """Wrong command line, or a file that cannot be used."""


class DesignError(Exception):
    """A faulty line in the design; line 0 stands for a loop."""

    def __init__(self, line: int) -> None:
        super().__init__("design error")
        self.line = line


class ScriptError(Exception):
    """A faulty line in the script."""

    def __init__(self, line: int) -> None:
        super().__init__("script error")
        self.line = line


class FormError(Exception):
    """A line, or a part of it, does not have the right form."""
