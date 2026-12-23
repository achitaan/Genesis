"""Calls of an object, a function, a class or a lambda."""

# Part 1
class V:
    def __call__(self, x): return x + 1
def f(x): return x * 2
for g in [V(), f, lambda q: q - 1]: print(g(5))

# Part 2
class A:
    def __init__(self, n): self.n = n
    def __repr__(self): return f"A{self.n}"
def f(x): return A(x * 2)
table = {"a": A, "f": f, "g": lambda q: A(q - 1)}
for k, g in table.items(): print(k, g(5))
