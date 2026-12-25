"""Problems that end the program."""


class UsageError(Exception):
    """The command line is wrong."""


class SchemaProblems(Exception):
    """A schema file is wrong; `problems` are pairs of a line number and a text."""

    def __init__(self, path, problems):
        super().__init__(path)
        self.path = path
        self.problems = problems
