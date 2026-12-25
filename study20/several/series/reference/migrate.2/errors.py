"""Exit statuses and the exception that ends a run."""

USAGE = 2
BROKEN_SCHEMA = 3
IMPOSSIBLE = 4


class Stop(Exception):
    def __init__(self, status, lines=()):
        super().__init__(status)
        self.status = status
        self.lines = list(lines)
