"""The contents of the policy files, line by line."""
from errors import CheckFailed
from items import Item


class Place:
    """A line of a file; the files are counted in the order in which they were read."""

    def __init__(self, path: str, file_index: int, line: int) -> None:
        self.path = path
        self.file_index = file_index
        self.line = line

    def text(self) -> str:
        return self.path + ":" + str(self.line)


class Definition:
    """An address or service line."""

    def __init__(self, group: str, name: str, items: list[Item], place: Place) -> None:
        self.group = group
        self.name = name
        self.items = items
        self.place = place


class PolicyLine:
    """A rule, or a use line if the name of a policy is given."""

    def __init__(self, place: Place) -> None:
        self.place = place
        self.used_policy = ""
        self.action = ""
        self.sources: list[Item] = []
        self.targets: list[Item] = []
        self.services: list[Item] = []
        self.log = False


class Policy:
    def __init__(self, name: str, default: str, place: Place) -> None:
        self.name = name
        self.default = default
        self.place = place
        self.lines: list[PolicyLine] = []


class Contents:
    """Everything in all files, in the order in which it was read."""

    def __init__(self) -> None:
        self.paths: list[str] = []
        self.addresses: list[Definition] = []
        self.services: list[Definition] = []
        self.policies: list[Policy] = []


class Problem:
    def __init__(self, place: Place, message: str) -> None:
        self.place = place
        self.message = message


def stop_if_any(problems: list[Problem]) -> None:
    """Ends a stage of the checks: reports its errors if there are any."""
    if len(problems) == 0:
        return
    problems.sort(key=lambda p: (p.place.file_index, p.place.line))
    raise CheckFailed("\n".join([p.place.text() + ": " + p.message for p in problems]))
