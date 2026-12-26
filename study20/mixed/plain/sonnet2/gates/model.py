"""The parsed form of a design.

Expressions are tuples whose first item says what they are:
  ("ref", label or None, name)        ("index", ref, high, low)
  ("const", value, width)             ("concat", [expr, ...])
  ("not", expr)                       ("binary", operator, left, right)
  ("cond", condition, then, else)
"""
from dataclasses import dataclass, field

COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")


@dataclass
class Signal:
    kind: str            # "input", "output", "wire" or "reg"
    name: str
    width: int
    line: int
    expr: tuple = None   # None for inputs
    start: int = 0       # for registers


@dataclass
class Part:
    label: str
    module_name: str
    arguments: list      # [(input name, expr), ...]
    line: int


@dataclass
class Module:
    name: str
    line: int
    end_line: int = 0
    items: list = field(default_factory=list)    # Signals and Parts, in order

    def __post_init__(self):
        self._names = None

    @property
    def names(self):
        """name -> the first signal or part of that name."""
        if self._names is None:
            self._names = {}
            for item in self.items:
                key = item.label if isinstance(item, Part) else item.name
                self._names.setdefault(key, item)
        return self._names

    def signals(self, *kinds):
        return [item for name, item in self.names.items()
                if isinstance(item, Signal)
                and (not kinds or item.kind in kinds)]

    def parts(self):
        return [item for item in self.names.values()
                if isinstance(item, Part)]


def references(expr):
    """All (label, name) pairs named in an expression."""
    found = []
    todo = [expr]
    while todo:
        node = todo.pop()
        kind = node[0]
        if kind == "ref":
            found.append((node[1], node[2]))
        elif kind == "index":
            todo.append(node[1])
        elif kind == "concat":
            todo.extend(node[1])
        elif kind == "not":
            todo.append(node[1])
        elif kind == "binary":
            todo.extend(node[2:])
        elif kind == "cond":
            todo.extend(node[1:])
    return found
