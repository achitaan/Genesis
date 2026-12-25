"""Exit statuses and the exception that ends a command."""

USAGE = 2
BROKEN_STORE = 3
REFUSED = 4


class Stop(Exception):
    def __init__(self, status, lines=()):
        super().__init__(status)
        self.status = status
        self.lines = list(lines)


def refused(reason):
    return Stop(REFUSED, [f"refused: {reason}"])
