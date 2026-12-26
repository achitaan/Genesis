"""What policy files consist of."""
from dataclasses import dataclass, field
from typing import NamedTuple


class Place(NamedTuple):
    """A line of a file. Places are in the order of errors: by file, as the
    program began to read them, then by line."""
    file_number: int
    line: int
    path: str

    def __str__(self):
        return f"{self.path}:{self.line}"


@dataclass
class Definition:
    group: str                # "address" or "service"
    name: str
    items: list
    place: Place
    numbers: list = None      # the set; known when it has been checked

    @property
    def item_lists(self):
        return [(self.group, self.items)]


@dataclass
class Rule:
    action: str
    sources: list             # items
    targets: list
    services: list
    log: bool
    place: Place
    sets: tuple = None        # the sets of the three; known after checking

    @property
    def item_lists(self):
        return [("address", self.sources), ("address", self.targets),
                ("service", self.services)]


@dataclass
class Use:
    """The rules of another policy stand here."""
    name: str
    place: Place


@dataclass
class Policy:
    name: str
    default: str
    place: Place
    entries: list = field(default_factory=list)      # Rules and Uses
    group: str = "policy"


@dataclass
class Source:
    """The contents of all files, in the order in which they are read."""
    files: list = field(default_factory=list)        # paths
    named: list = field(default_factory=list)        # Definitions and Policies

    def __post_init__(self):
        self.index = {}

    def index_name(self, item):
        """Make a definition or policy known under its name, unless an earlier
        one has it. Tell whether that was possible."""
        return self.index.setdefault((item.group, item.name), item) is item

    def find(self, group, name):
        return self.index.get((group, name))

    def of_group(self, group):
        return [item for item in self.named if item.group == group]

    @property
    def policies(self):
        return self.of_group("policy")

    @property
    def rules(self):
        return [entry for policy in self.policies for entry in policy.entries
                if isinstance(entry, Rule)]


def used_names(item):
    """The names that a definition, policy, rule or use line refers to
    directly, in order, as pairs of group and name."""
    if isinstance(item, Use):
        return [("policy", item.name)]
    if isinstance(item, Policy):
        return [pair for entry in item.entries for pair in used_names(entry)]
    return [(group, i.name) for group, items in item.item_lists
            for i in items if i.name is not None]


def reachable(item, source):
    """All pairs of group and name that an item leads to, directly or through
    others."""
    found = set()
    waiting = [item]
    while waiting:
        for pair in used_names(waiting.pop()):
            if pair not in found:
                found.add(pair)
                waiting.append(source.find(*pair))
    return found
