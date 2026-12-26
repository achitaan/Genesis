"""Failures that end a command, each with its exit status."""


class Failure(Exception):
    """A command cannot go on. `message` is printed to stdout, unless empty."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def usage_error():
    return Failure(2, "")


def refused(reason):
    return Failure(4, "refused: " + reason)
