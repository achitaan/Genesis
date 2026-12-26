"""Errors that end the program, each with its exit status."""


class GatesError(Exception):
    status = 2

    def __init__(self, message=""):
        super().__init__(message)
        self.message = message


class UsageError(GatesError):
    """Bad command line; reported on stderr only."""


class DesignError(GatesError):
    status = 3

    def __init__(self, where):
        """where is a line number or the word 'loop'."""
        text = "loop" if where == "loop" else "line %d" % where
        super().__init__("design error in %s" % text)


class ScriptError(GatesError):
    status = 4

    def __init__(self, line):
        super().__init__("script error in line %d" % line)
