"""The ways in which a command can fail, each with its exit status."""


class TrackerError(Exception):
    """A failure; `output` is the line for stdout, if there is one."""

    status = 1

    def __init__(self, message, output=None):
        super().__init__(message)
        self.output = output


class UsageError(TrackerError):
    status = 2


class StoreError(TrackerError):
    """There is no project, or one of its files is broken."""

    status = 3

    def __init__(self, output):
        super().__init__(output, output)


class Refused(TrackerError):
    status = 4

    def __init__(self, reason):
        output = f"refused: {reason}"
        super().__init__(output, output)
