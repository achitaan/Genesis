"""Problems that end a command."""


class UsageError(Exception):
    """The command line is wrong."""


class StoreError(Exception):
    """The project is missing or one of its files is broken; the text says which."""


class Refused(Exception):
    """A rule forbids the command; the text is the reason."""
