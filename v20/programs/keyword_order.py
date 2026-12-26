"""Keyword arguments run in the order they are written, not in the order of the parameters."""
from collections import namedtuple
from dataclasses import dataclass
P = namedtuple("P", "left right")
@dataclass
class D:
    left: int
    right: int = 0
class C:
    def __init__(self, left, right=5):
        self.v = (left, right)
    def m(self, a, b=1, c=2):
        return a, b, c
def f(left, right=1):
    return left, right
log = []
def g(x):
    log.append(str(x))
    return x
def gs(x):
    log.append(x)
    return x
def gl(x):
    log.append(str(x))
    return x
def h(d, k):
    try:
        return P(right=""[0:k][5], left=d[k])
    except (IndexError, KeyError) as e:
        return type(e).__name__
print(P(right=g(1), left=g(2)), D(right=g(3), left=g(4)), C(right=g(5), left=g(6)).v, f(right=g(7), left=g(8)), C(1).m(c=g(9), a=g(10), b=g(11)))
print(log, h({1: 2}, 4))
from dataclasses import replace
log.clear()
p = P(1, 2)
dd = D(1, 2)
print(p._replace(right=g(1), left=g(2)), replace(dd, right=g(3), left=g(4)), log)
class E(C):
    def __init__(self, z, *, y, x=3):
        super().__init__(right=g(x), left=g(z))
        self.y = y
print(E(y=g(7), z=g(8)).v, E(g(9), x=g(10), y=g(11)).v, log)
def k(a, /, b, *, c, d=4):
    return a, b, c, d
print(k(g(1), d=g(2), c=g(3), b=g(4)), "{b}{a}".format(a=g(5), b=g(6)), sorted([g(3), g(1)], reverse=g(0), key=lambda q: g(-q)), log)
print(max([g(1)], default=g(2)), 2.5, "a b c".split(maxsplit=g(1), sep=str(gs("b"))), int(gs("11"), base=g(2)), log)
