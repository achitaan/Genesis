"""The ways in which a command can fail, each with its exit status."""


class MigrateError(Exception):
    """A failure; `output` holds the lines for stdout."""

    status = 1

    def __init__(self, message, output=()):
        super().__init__(message)
        self.output = list(output)


class UsageError(MigrateError):
    status = 2


class SchemaError(MigrateError):
    """A schema file has problems, given as pairs of line and text."""

    status = 3

    def __init__(self, path, problems):
        lines = [f"{path}:{line}: {text}" for line, text in problems]
        super().__init__(f"{path} has problems", lines)


class ImpossibleChange(MigrateError):
    status = 4

    def __init__(self, output):
        super().__init__(output, [output])
