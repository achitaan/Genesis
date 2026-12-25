"""Exceptions shared by the modules."""


class Invalid(Exception):
    """A word, field or entry does not follow the rules."""


class InputError(Exception):
    """A usage or input error: status 2, nothing on stdout."""


def require(condition):
    if not condition:
        raise Invalid()
