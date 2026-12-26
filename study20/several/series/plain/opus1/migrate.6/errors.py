"""The ways in which a run of the program can fail."""


class UsageError(Exception):
    """The command line is wrong."""


class NotAccepted(Exception):
    """A migration has risks that nobody has accepted."""


class SchemaError(Exception):
    """A schema file has problems; `lines` are those to print."""

    def __init__(self, lines: list[str]) -> None:
        super().__init__("a schema file has problems")
        self.lines = lines
