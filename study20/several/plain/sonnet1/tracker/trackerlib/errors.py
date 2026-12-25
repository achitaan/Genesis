"""Ways in which a command can fail."""


class TrackerError(Exception):
    status = 1


class UsageError(TrackerError):
    """Wrong command line; nothing goes to stdout."""
    status = 2


class StoreError(TrackerError):
    """No project, or a broken file."""
    status = 3


class Refused(TrackerError):
    """A rule forbids it."""
    status = 4

    def __str__(self):
        return "refused: " + super().__str__()
