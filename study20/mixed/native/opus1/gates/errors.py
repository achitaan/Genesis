"""The ways in which the program can end early."""


class UsageError(Exception):
    """Wrong command line, or a file that cannot be used: exit status 2."""


class DesignError(Exception):
    """A faulty design: exit status 3. The message is the end of the printed line."""


class ScriptError(Exception):
    """A faulty script: exit status 4. The message is the number of the line."""


class FormError(Exception):
    """A line is not a statement as described; whoever reads the file knows its number."""
