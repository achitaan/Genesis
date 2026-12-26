import sys
from typing import *
T = TypeVar("T")
class Observable(Generic[T]):
    def __init__(self, value: T): self._value = value; self._subs: List[Callable[[T, T], None]] = []
    @property
    def value(self) -> T: return self._value
    @value.setter
    def value(self, new: T):
        old, self._value = self._value, new
        if old != new:
            for s in list(self._subs): s(old, new)
    def subscribe(self, fn): self._subs.append(fn); return lambda: self._subs.remove(fn)
class Cell:
    def __init__(self, name): self.name, self.deps, self.formula, self.obs = name, [], None, Observable(0)
class Sheet:
    def __init__(self): self.cells = {}; self.trace = []
    def cell(self, n): return self.cells.setdefault(n, Cell(n))
    def set(self, n, v): self.cell(n).obs.value = v
    def define(self, n, deps, f):
        c = self.cell(n); c.formula = f; c.deps = [self.cell(d) for d in deps]
        def update(old, new):
            v = f(*[d.obs.value for d in c.deps])
            self.trace.append(f"{n}={v}"); c.obs.value = v
        for d in c.deps: d.obs.subscribe(update)
        update(None, None)
s = Sheet(); s.set("a", 2); s.set("b", 3)
s.define("c", ["a", "b"], lambda a, b: a + b); s.define("d", ["c"], lambda c: c * 10)
s.set("a", 5); s.set("a", 5); s.set("b", -5)
print(s.trace, {k: c.obs.value for k, c in s.cells.items()})
o = Observable("x"); seen = []
stop = o.subscribe(lambda a, b: seen.append((a, b)))
o.value = "y"; o.value = "y"; stop(); o.value = "z"; print(seen, o.value)
