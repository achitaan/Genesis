from enum import Enum, IntEnum, StrEnum, auto
from typing import NamedTuple
from dataclasses import dataclass, field, replace, asdict, astuple
from collections import defaultdict, Counter
from functools import cached_property
class C(Enum):
    RED = "r"; BLUE = "b"
    @property
    def low(self): return self.name.lower()
class L(IntEnum):
    LOW = 1; HIGH = 5
class S(str, Enum):
    A = "a"; B = "b"
class T(StrEnum):
    ONE = auto(); TWO = auto()
print(C("r"), C["BLUE"], [c.low for c in C], len(C), list(C), C("b") is C.BLUE)
for f in (lambda: C("zz"), lambda: C["zz"]):
    try: f()
    except (ValueError, KeyError) as e: print(type(e).__name__, e, e.args[0])
print(L.LOW < L.HIGH, L.LOW + 1, L(5).name, max(L), sorted([L.HIGH, L.LOW]), f"{L.HIGH}", L.HIGH == 5, {L.LOW: "x"}[L(1)])
print(S.A == "a", S("b").value, T.ONE, T("two") == "two", f"{T.TWO}")
class P(NamedTuple):
    x: int
    y: int = 0
    tag: str = "t"
    def norm(self): return abs(self.x) + abs(self.y)
    @property
    def big(self): return self.x > 3
p = P(1); q = p._replace(y=5)
print(p, q, q.norm(), q.big, p._asdict(), p == (1, 0, "t"), sorted([q, p])[0].tag, str(p), f"{q}")
a, b, c = q
print(a, b, c, max([p, q]).y)
@dataclass
class D:
    n: str
    xs: list = field(default_factory=list)
    g: dict = field(default_factory=lambda: defaultdict(int))
    c: Counter = field(default_factory=Counter, repr=False)
    k: int = field(default=3, compare=False)
    total: int = field(init=False, default=0)
    def add(self, x):
        self.xs.append(x); self.g[x] += 1; self.c[x] += 1; self.total += x
        return self
d = D("a").add(3).add(3)
print(d.n, d.xs, d.g[3], d.c, d.total, d.k, D("a", k=4) == D("a"), len(D("z").xs))
@dataclass(frozen=True)
class E:
    a: int
    b: tuple = ()
e = E(1, (2, 3)); print(replace(e, a=9), asdict(e), astuple(e))
class V:
    def __init__(self): self.n = 0; self._v = 1; self.h = {"up": self.up, "dn": self.dn}
    @cached_property
    def slow(self):
        self.n += 1
        return self.n * 10
    @property
    def v(self): return self._v
    @v.setter
    def v(self, x):
        if x < 0: raise ValueError("neg")
        self._v = x
    def up(self, k): self._v += k
    def dn(self, k): self._v -= k
    def go(self, c, k): self.h[c](k)
v = V(); print(v.slow, v.slow, v.n); v.v = 5; v.v += 2; v.go("up", 3); v.go("dn", 1); print(v.v)
try: v.v = -1
except ValueError as e2: print(e2)
print(type(v) is V, type(3) is int, type("a") == str, type(1.5) in (int, float), type(v).__name__)
