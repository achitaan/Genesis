"""What the policy files contain."""
from dataclasses import dataclass, field

ACTIONS = ("allow", "deny")


@dataclass(eq=False)
class Line:
    """Common to all statements: where they are."""
    file: int       # position of the file in reading order
    path: str
    number: int

    @property
    def place(self):
        return "%s:%d" % (self.path, self.number)

    @property
    def order(self):
        return self.file, self.number


@dataclass(eq=False)
class Definition(Line):
    group: str      # "address" or "service"
    name: str
    items: list     # the words as written

    def item_lists(self):
        return [(self.group, self.items)]


@dataclass(eq=False)
class Rule(Line):
    action: str
    source: list
    target: list
    services: list
    log: bool

    def item_lists(self):
        return [("address", self.source), ("address", self.target),
                ("service", self.services)]


@dataclass(eq=False)
class Use(Line):
    name: str

    def item_lists(self):
        return []


@dataclass(eq=False)
class Policy(Line):
    name: str
    default: str
    body: list = field(default_factory=list)    # Rules and Uses
    group = "policy"

    def item_lists(self):
        return []
