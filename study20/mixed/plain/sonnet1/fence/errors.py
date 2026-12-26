"""Ways a command can end without doing its work."""


class Unusable(Exception):
    """Exit status 2: wrong usage, or a file cannot be read or written."""


class Rejected(Exception):
    """Exit status 1: lines to print on stdout instead of a report."""

    def __init__(self, lines):
        super().__init__("\n".join(lines))
        self.lines = lines
