"""What the policy files contain."""

from items import Item


class Place:
    def __init__(self, file: int, path: str, line: int):
        self.file = file
        self.path = path
        self.line = line

    def text(self) -> str:
        return self.path + ":" + str(self.line)

    def key(self) -> tuple[int, int]:
        """Sorts in the order in which errors are listed."""
        return (self.file, self.line)


class Rule:
    """A rule line, or a use line if used is not empty."""

    def __init__(self, place: Place):
        self.place = place
        self.used = ""
        self.action = ""
        self.sources: list[Item] = []
        self.targets: list[Item] = []
        self.services: list[Item] = []
        self.log = False


class Definition:
    """An address, service or policy line with its name."""

    def __init__(self, group: str, name: str, place: Place):
        self.group = group
        self.name = name
        self.place = place
        self.items: list[Item] = []
        self.default = ""
        self.lines: list[Rule] = []


class Sources:
    """Everything that was read."""

    def __init__(self):
        self.files = 0
        # In the order in which they were read.
        self.definitions: list[Definition] = []
        self.policy_lines: list[tuple[Definition, Rule]] = []
        self.errors: dict[tuple[int, int], str] = {}

    def error(self, place: Place, message: str) -> None:
        """Remembers the first error of a line."""
        key = place.key()
        if key not in self.errors:
            self.errors[key] = place.text() + ": " + message

    def error_lines(self) -> list[str]:
        return [self.errors[key] for key in sorted(self.errors)]
