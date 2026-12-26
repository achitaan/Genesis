"""Errors shared by the modules of zonebook."""


class Invalid(ValueError):
    """A word or entry that does not follow the rules."""


class UsageError(Exception):
    """A usage or input error (status 2)."""
