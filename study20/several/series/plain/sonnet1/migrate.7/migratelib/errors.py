"""Failures that end a command, each with its exit status."""


class Failure(Exception):
    """A command cannot go on. `lines` are printed to stdout."""

    def __init__(self, status, lines):
        super().__init__("failure")
        self.status = status
        self.lines = lines
