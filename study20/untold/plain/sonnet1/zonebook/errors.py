"""Exceptions shared by the modules."""


class Invalid(Exception):
    """Text that does not follow the rules."""


class InputError(Exception):
    """A usage or input error (status 2)."""
