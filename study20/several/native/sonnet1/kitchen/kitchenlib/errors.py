"""Failures that end a command, each with its exit status."""


class Failure(Exception):
    """A command cannot go on. `message` is printed to stdout."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def usage_error():
    return Failure(2, "")


def file_error(path, line):
    return Failure(3, "error " + path + ":" + str(line))


def impossible(message):
    return Failure(4, message)
