"""The ways in which a command can fail."""


class UsageError(Exception):
    """The command line is wrong (status 2)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class StoreError(Exception):
    """There is no project, or a file of it is broken (status 3)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class Refusal(Exception):
    """A rule forbids what the command wants (status 4)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
