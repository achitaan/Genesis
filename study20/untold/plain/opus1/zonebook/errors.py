"""Errors that several modules know."""


class InputError(Exception):
    """A usage or input error: exit status 2, nothing on stdout."""


class Unreadable(InputError):
    """A zone file or CHANGES that breaks the rules, with the line number."""

    def __init__(self, line):
        super().__init__("unreadable line %d" % line)
        self.line = line
