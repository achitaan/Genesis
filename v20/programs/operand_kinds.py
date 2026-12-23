"""Operators on values whose types become known one after the other."""


class V:
    def __init__(self, n): self.n = n
    def __gt__(self, o): return self.n > (o.n if isinstance(o, V) else o)
    def __lt__(self, o): return self.n < (o.n if isinstance(o, V) else o)
    def __add__(self, o): return V(self.n + (o.n if isinstance(o, V) else o))
    def __radd__(self, o): return V(self.n + o)
    def __sub__(self, o): return V(self.n - (o.n if isinstance(o, V) else o))
    def __rsub__(self, o): return V(o - self.n)
    def __neg__(self): return V(-self.n)
    def __abs__(self): return V(abs(self.n))
    def __repr__(self): return f"V{self.n}"
def pick(c, a, b): return a if c else b
def heard(x):
    print("heard", x); return x
YES = len("a") == 1
print(-abs(pick(YES, V(1) - heard(V(-5)), pick(YES, 3, V(10)) + V(7))))
print(-pick(YES, V(3) + pick(YES, 4, V(0)), V(1)))
print((-pick(YES, V(3) + pick(YES, 4, V(0)), V(1))) > (-abs(pick(YES, V(1) - heard(V(-5)), pick(YES, 3, V(10)) + V(7)))))
heard("abc")
heard(4)
