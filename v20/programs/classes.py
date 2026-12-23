class A:
    def __init__(self, x):
        self.x = x
    def area(self):
        return 0
    def show(self):
        return f"{self.area()} {self.x}"
class B(A):
    def __init__(self, x, y):
        super().__init__(x)
        self.y = y
    def area(self):
        return self.x * self.y
class C(A):
    def area(self):
        return self.x ** 2
for s in [B(2, 3), C(4)]:
    print(s.area(), s.show(), isinstance(s, B), isinstance(s, A))
class ParseError(Exception):
    pass
class DeepError(ParseError):
    def __init__(self, pos, msg):
        super().__init__(f"{msg} at {pos}")
        self.pos = pos
try:
    raise DeepError(3, "bad")
except ParseError as e:
    print(e, type(e).__name__)
try:
    raise DeepError(3, "bad")
except DeepError as e:
    print(e.pos, e)
from functools import total_ordering
@total_ordering
class V:
    def __init__(self, s): self.k = [int(x) for x in s.split(".")]
    def __eq__(self, o): return self.k == o.k
    def __lt__(self, o): return self.k < o.k
print(V("1.2") >= V("1.1"), max([V("1.2"), V("1.10")]).k)
def total(*xs, sep="-"):
    return sep.join(str(x) for x in xs)
print(total(1, 2, 3), total(), total(4, sep="+"))
xs = [1, 2]
print(total(*xs))
import functools
def deco(f):
    @functools.wraps(f)
    def g(*a):
        return f(*a) + 1
    return g
@deco
def h(x): return x
print(h(1))
CMDS = {}
def command(name):
    def wrap(f):
        CMDS[name] = f
        return f
    return wrap
@command("add")
def add(a, b):
    return a + b
@command("sub")
def sub(a, b):
    return a - b
for n in sorted(CMDS):
    print(n, CMDS[n](5, 3))
