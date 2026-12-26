"""A deep copy keeps the values of an enum."""
import copy, enum
class A(enum.Enum):
    R = "r"
    M = "m"
class L:
    def __init__(self, h): self.a = A.R; self.home = h; self.floor = 1; self.ws = []
    def idle(self): return self.a is A.R and not self.ws and self.home in (None, self.floor)
    def goals(self):
        yield from (w for w in self.ws)
        yield from (w + 1 for w in self.ws)
for h in (None, 1, 2):
    x = L(h); y = copy.deepcopy(x); print(x.idle(), y.idle(), y.a is A.R, y.a == A.R); y.ws.append(3); print(any(g > 3 for g in y.goals()), x.ws)
class N(enum.IntEnum):
    X = 1
n = [N.X]; q = {A.M: N.X}; w = copy.deepcopy(q)
m = copy.deepcopy(n)
print(m[0] is N.X, copy.copy(A.M) is A.M, A.M in w, [k is A.M for k in w], [v is N.X for v in w.values()])
