"""The ways in which a run of the program can fail."""


class UsageError(Exception):
    """The command line is wrong."""


class Refused(Exception):
    """The command cannot or should not be carried out; the message is printed."""


class SchemaError(Exception):
    """A schema file has problems; `lines` are those to print."""

    def __init__(self, lines: list[str]) -> None:
        super().__init__("a schema file has problems")
        self.lines = lines
