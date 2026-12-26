"""Ways in which the program can stop early."""


class UsageError(Exception):
    """Bad command line: exit status 2 and an empty stdout."""


class DesignError(Exception):
    """A fault in the design; a line of 0 means a loop."""

    def __init__(self, line: int):
        super().__init__()
        self.line = line


class ScriptError(Exception):
    def __init__(self, line: int):
        super().__init__()
        self.line = line


class SyntaxFault(Exception):
    """A line that cannot be understood; the caller knows its number."""
