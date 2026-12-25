"""Ways in which a command can fail."""


class UsageError(Exception):
    status = 2


class SchemaError(Exception):
    """A schema file has problems; the message is what goes to stdout."""
    status = 3


class ImpossibleChange(Exception):
    status = 4
