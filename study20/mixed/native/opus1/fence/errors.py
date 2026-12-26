"""The ways in which the program can end early."""


class UsageError(Exception):
    """Wrong command line or a file that cannot be read or written: exit status 2."""


class CheckFailed(Exception):
    """Errors in the input: the message is all that is printed, exit status 1."""
