"""The ways in which a command can end early."""


class UsageError(Exception):
    """Wrong command line, or a file that cannot be used: exit status 2."""


class DesignError(Exception):
    """An error in the design: exit status 3. line is None for a loop."""

    def __init__(self, line=None):
        super().__init__(line)
        self.line = line


class ScriptError(Exception):
    """A faulty line in the script: exit status 4."""

    def __init__(self, line):
        super().__init__(line)
        self.line = line
