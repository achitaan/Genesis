"""The one exception that ends a run early, and the exit statuses."""

PROBLEMS = 1
USAGE = 2
BROKEN_FILE = 3
IMPOSSIBLE = 4


class Stop(Exception):
    """Ends the run with `status` after printing `lines` on stdout."""

    def __init__(self, status, lines=()):
        super().__init__(status)
        self.status = status
        self.lines = list(lines)


def broken(path, number):
    return Stop(BROKEN_FILE, [f"error {path}:{number}"])
