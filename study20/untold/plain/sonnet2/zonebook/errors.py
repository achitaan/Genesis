"""Errors shared by the modules of zonebook."""


class InputError(Exception):
    """A usage or input error: status 2."""


class Invalid(ValueError):
    """A word or entry that does not follow the rules."""
