"""Exceptions shared by the modules."""


class InputError(Exception):
    """A usage or input error; the program ends with status 2."""


class SyntaxFault(Exception):
    """An entry of a zone file or a line of a CHANGES file that does not follow the rules."""
