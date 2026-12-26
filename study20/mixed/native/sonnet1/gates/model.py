"""What a design file contains."""


class Op:
    """One step of an expression written in postfix order.

    kind is "signal", "const", "cat", "~", "?" or a two-sided operator.
    A signal has a name, the label of its part if it has one, and the bits
    high..low if they were selected (both -1 otherwise). A constant has a
    value and a width. A join has the number of its parts in count.
    """

    def __init__(self, kind: str):
        self.kind = kind
        self.label = ""
        self.name = ""
        self.high = -1
        self.low = -1
        self.value = 0
        self.width = 0
        self.count = 0


class Signal:
    def __init__(self, kind: str, name: str, width: int, line: int):
        self.kind = kind
        self.name = name
        self.width = width
        self.line = line
        self.start = 0
        self.code: list[Op] = []


class Argument:
    def __init__(self, name: str, code: list[Op]):
        self.name = name
        self.code = code


class Part:
    def __init__(self, label: str, module_name: str, line: int):
        self.label = label
        self.module_name = module_name
        self.line = line
        self.arguments: list[Argument] = []


class Module:
    def __init__(self, name: str, line: int):
        self.name = name
        self.line = line
        self.signals: list[Signal] = []
        self.parts: list[Part] = []
        # Filled in by the rules: the first signal or part of each name.
        self.signal_named: dict[str, Signal] = {}
        self.part_named: dict[str, Part] = {}

    def of_kind(self, kind: str) -> list[Signal]:
        return [s for s in self.signals if s.kind == kind]
