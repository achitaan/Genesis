"""The side of an operator whose method runs, when the types are only known after a while."""


class V:
    def __init__(self, n): self.n = n
    def __sub__(self, o): return ("sub", self.n, o.n if isinstance(o, V) else o)
    def __rsub__(self, o): return ("rsub", self.n, o)
    def __lt__(self, o): return ("lt", o.n if isinstance(o, V) else o) != 3
    def __gt__(self, o): return False
def mk(k):
    r = 5
    for i in range(k):
        print(r - V(i), r < V(i), V(i) - r)
        r = V(9)
    return r
mk(3)


class U:
    def __init__(self, n): self.n = n
    def __lt__(self, o): return self.n < (o.n if isinstance(o, U) else o)
def heard(x):
    print("h"); return x
print(heard("b") <= "x y", heard(U(2)) < U(-1), U(3) < 4.5)
