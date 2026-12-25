"""What stands in the policy files."""

ADDRESS = "address"
SERVICE = "service"
POLICY = "policy"


class Place:
    """A line of a file; files are numbered in the order in which they were begun."""

    def __init__(self, file_number: int, path: str, line: int) -> None:
        self.file_number = file_number
        self.path = path
        self.line = line

    def text(self) -> str:
        return f"{self.path}:{self.line}"


class Item:
    """One part of an item list: a NAME, or the ranges that it stands for."""

    def __init__(self, negated: bool, name: str, ranges: list[tuple[int, int]]) -> None:
        self.negated = negated
        self.name = name  # empty if the ranges are given
        self.ranges = ranges


class Definition:
    """An address or service line."""

    def __init__(self, group: str, name: str, place: Place, items: list[Item]) -> None:
        self.group = group
        self.name = name
        self.place = place
        self.items = items


class RuleLine:
    """A line inside of a policy: a rule, or a use line if `use` is not empty."""

    def __init__(self, place: Place, use: str) -> None:
        self.place = place
        self.use = use
        self.action = ""
        self.sources: list[Item] = []
        self.targets: list[Item] = []
        self.services: list[Item] = []
        self.log = False


class Policy:
    def __init__(self, name: str, place: Place, default: str) -> None:
        self.name = name
        self.place = place
        self.default = default
        self.lines: list[RuleLine] = []


class PolicySet:
    """Everything that was read, in reading order."""

    def __init__(self) -> None:
        self.files: list[str] = []
        self.addresses: list[Definition] = []
        self.services: list[Definition] = []
        self.policies: list[Policy] = []


class ErrorList:
    """The errors of one stage, at most one for each line."""

    def __init__(self) -> None:
        self.found: list[tuple[int, int, str]] = []
        self.lines: set[tuple[int, int]] = set()

    def add(self, place: Place, message: str) -> None:
        key = (place.file_number, place.line)
        if key not in self.lines:
            self.lines.add(key)
            self.found.append((place.file_number, place.line, place.text() + ": " + message))

    def texts(self) -> list[str]:
        return [error[2] for error in sorted(self.found)]
