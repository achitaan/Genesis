"""The ways in which a command can fail."""


class InputError(Exception):
    """Wrong usage or wrong input: exit status 2, nothing on stdout."""


class FormError(Exception):
    """An entry of a zone file or a changes file breaks the rules."""


class UnreadableZone(Exception):
    """A zone file with a faulty entry; line is where that entry starts."""

    def __init__(self, line):
        super().__init__(line)
        self.line = line


def require(condition):
    if not condition:
        raise FormError()
