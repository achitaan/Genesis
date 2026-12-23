class S:
    def __init__(self, n): self.n = n
    def __eq__(self, o): return isinstance(o, S) and self.n == o.n
    def __hash__(self): return hash(self.n)
    def __lt__(self, o): return self.n < o.n
class A(S): pass
class B(S):
    def __init__(self, n, m): super().__init__(n); self.m = m
class C(S): pass
xs = [A(3), B(1, 2), A(2), B(3, 1)]
print(A(3) == B(3, 9), B(1, 1) in xs, A(9) in xs, xs.index(B(2, 0)), len(set(xs)), [x.n for x in sorted(xs)], {A(1): "a"}[B(1, 5)], xs.count(A(3)), A(1) != B(1, 0), (A(1), 2) == (B(1, 1), 2), max(xs).n)
print([A(1)] == [B(1, 1)], A(1) == 1, 1 == A(1), A(1) == None)

class S2:
    def __init__(self, n): self.n = n
    def __eq__(self, o): return isinstance(o, S2) and self.n == o.n
print(S2(1) == 1, 1 == S2(1))
print(S2(1) == None)

class T:
    def __init__(self, n): self.n = n
    def __eq__(self, o):
        if isinstance(o, int): return self.n == o
        return self.n == o.n
print(T(1) == 1, T(1) in [T(2), T(1)], T(1) == T(2), 1 == T(1), 2 != T(1))
