"""Ways for a command to stop early."""


class Unusable(Exception):
    """Wrong usage, or a file that cannot be read or written: status 2."""


class Rejected(Exception):
    """Messages for stdout, status 1."""

    def __init__(self, messages):
        super().__init__(messages)
        self.messages = messages
