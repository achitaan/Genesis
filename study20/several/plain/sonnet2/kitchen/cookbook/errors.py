"""Failures of a command, with their exit status."""


class Failure(Exception):
    """A command that cannot be done; its lines go to stdout."""

    status = 1

    def __init__(self, *lines):
        super().__init__(*lines)
        self.lines = lines


class BadFile(Failure):
    status = 3

    def __init__(self, path, line):
        super().__init__(f"error {path}:{line}")


class NotPossible(Failure):
    status = 4
