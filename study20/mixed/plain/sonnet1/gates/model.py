"""The parsed form of a design.

An expression is a list of operations in postfix order:
  ("ref", name)             a signal of the module
  ("part", label, name)     an output of a part
  ("slice", high, low)      bits of the value before it
  ("const", value, width)
  ("cat", count)
  ("not",)
  ("bin", symbol)
  ("cond",)                 condition, value if 1, value if 0
"""


class Signal:
    def __init__(self, kind, name, width, line, expr=None, start=0):
        self.kind = kind  # "input", "output", "wire" or "reg"
        self.name = name
        self.width = width
        self.line = line
        self.expr = expr
        self.start = start


class Part:
    kind = "part"

    def __init__(self, label, module_name, arguments, line):
        self.name = label
        self.module_name = module_name
        self.arguments = arguments  # list of (input name, expr)
        self.line = line
        self.module = None          # set by the checker


class Module:
    def __init__(self, name, line):
        self.name = name
        self.line = line
        self.items = []  # signals and parts in the order of the file
        self.names = {}  # name -> first item with it, set by the checker

    def signals(self, kind):
        return [item for item in self.items if item.kind == kind]

    def parts(self):
        return self.signals("part")
