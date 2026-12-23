"""Operators, len, in and == on a value that may be an object or of a built-in type."""

# Part 1
class V:
    def __init__(self, n): self.n = n
    def __add__(self, o): return V(self.n + (o.n if isinstance(o, V) else o))
    def __radd__(self, o): return V(o + self.n)
    def __lt__(self, o): return self.n < (o.n if isinstance(o, V) else o)
    def __gt__(self, o): return self.n > (o.n if isinstance(o, V) else o)
    def __eq__(self, o): return self.n == (o.n if isinstance(o, V) else o)
    def __contains__(self, x): return x == self.n
    def __len__(self): return self.n
    def __repr__(self): return f"V{self.n}"
def a(x):
    print("a", x); return x
def b(x):
    print("b", x); return x
print(a(1) + b(V(2)), a(V(1)) + b(2), a(V(1)) + b(V(2)))
print(a(1) < b(V(2)), a(V(1)) < b(2), a(1) == b(V(1)), a(V(1)) == b(1), a(1) in b(V(1)), a(2) not in b(V(1)))
for x in [V(3), 4]:
    print(a(1) + b(x), a(x) + b(1), a(x) + b(V(1)), a(x) < b(V(2)), a(V(2)) < b(x), a(3) + b(3))
for x in [V(3), [3, 4]]:
    print(a(3) in b(x), len(a(x)))
