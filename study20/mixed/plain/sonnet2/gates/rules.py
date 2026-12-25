"""Stage 2 of the design errors: names, bits and widths."""
from errors import DesignError
from model import COMPARISONS, Part, Signal


class Broken(Exception):
    pass


def require(condition):
    if not condition:
        raise Broken


class Scope:
    """Finds the widths of expressions within one module."""

    def __init__(self, module, used, by_name):
        self.module = module
        self.by_name = by_name
        self.used = used   # part label -> Module, or None if there is none

    def reference(self, label, name):
        if label is None:
            signal = self.module.names.get(name)
        else:
            require(isinstance(self.module.names.get(label), Part))
            child = self.used[label]
            require(child)
            signal = child.names.get(name)
            require(isinstance(signal, Signal) and signal.kind == "output")
        require(isinstance(signal, Signal))
        return signal.width

    def width(self, expr):
        kind = expr[0]
        if kind == "ref":
            return self.reference(expr[1], expr[2])
        if kind == "const":
            return expr[2]
        if kind == "index":
            _, ref, high, low = expr
            require(low <= high < self.width(ref))
            return high - low + 1
        if kind == "concat":
            total = sum(self.width(item) for item in expr[1])
            require(total <= 64)
            return total
        if kind == "not":
            return self.width(expr[1])
        if kind == "cond":
            require(self.width(expr[1]) == 1)
            then = self.width(expr[2])
            require(self.width(expr[3]) == then)
            return then
        _, operator, left, right = expr
        width = self.width(left)
        require(self.width(right) == width)
        return 1 if operator in COMPARISONS else width


def _used_module(part, modules_by_name):
    """The module a part is made of, if it ended before the use."""
    module = modules_by_name.get(part.module_name)
    return module if module and module.end_line < part.line else None


def _check_part(scope, part):
    child = _used_module(part, scope.by_name)
    require(child)
    widths = {s.name: s.width for s in child.signals("input")}
    given = [name for name, _ in part.arguments]
    require(len(given) == len(set(given)) and set(given) == set(widths))
    for name, expr in part.arguments:
        require(scope.width(expr) == widths[name])


def _faulty_lines(module, by_name):
    used = {part.label: _used_module(part, by_name)
            for part in module.parts()}
    scope = Scope(module, used, by_name)
    if by_name[module.name] is not module:
        yield module.line
    if not any(isinstance(item, Signal) and item.kind == "output"
               for item in module.items):
        yield module.line
    for item in module.items:
        is_part = isinstance(item, Part)
        name = item.label if is_part else item.name
        try:
            require(module.names[name] is item)
            if is_part:
                _check_part(scope, item)
            elif item.expr is not None:
                require(scope.width(item.expr) == item.width)
        except Broken:
            yield item.line


def verify(modules):
    """Return name -> module, or raise for the lowest faulty line."""
    by_name = {}
    for module in modules:
        by_name.setdefault(module.name, module)
    faulty = [line for module in modules
              for line in _faulty_lines(module, by_name)]
    if faulty:
        raise DesignError(min(faulty))
    return by_name
