"""Failures of a command, with their exit status."""


class Failure(Exception):
    status = 1

    def __init__(self, *lines):
        super().__init__(*lines)
        self.lines = lines


class BadSchema(Failure):
    status = 3


class Impossible(Failure):
    status = 4
