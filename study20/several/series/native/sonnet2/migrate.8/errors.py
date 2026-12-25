"""The ways in which a run can fail."""


class UsageError(Exception):
    """The command line is wrong (status 2)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class SchemaError(Exception):
    """A schema file has problems (status 3)."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("schema problems")
        self.problems = problems


class Refused(Exception):
    """The command may not do what it was asked to (status 4); the output
    says why."""

    def __init__(self, output: str) -> None:
        super().__init__("refused")
        self.output = output
