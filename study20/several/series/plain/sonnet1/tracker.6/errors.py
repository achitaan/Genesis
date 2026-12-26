"""The ways in which a command can fail."""


class UsageError(Exception):
    """The command line is wrong."""


class StoreError(Exception):
    """There is no project, or one of its files is broken."""


class Refused(Exception):
    """A rule forbids what the command wants to do."""
