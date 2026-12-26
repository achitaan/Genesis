"""The errors that end the program."""


class UsageError(Exception):
    """Wrong command line, or files that cannot be used (exit status 2)."""


class LineError(Exception):
    """An error in a line of a file."""

    def __init__(self, line):
        super().__init__(f" in line {line}")


class DesignError(LineError):
    """Exit status 3."""


class LoopError(DesignError):
    def __init__(self):
        Exception.__init__(self, ": loop")


class ScriptError(LineError):
    """Exit status 4."""
