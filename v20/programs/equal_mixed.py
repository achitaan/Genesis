"""== of a class that also compares with other types."""

# Part 1
class V:
    def __init__(self, n): self.n = n
    def __eq__(self, o): return self.n == (o.n if isinstance(o, V) else o)
    def __hash__(self): return hash(self.n)
class W:
    def __init__(self, n): self.n = n
    def __eq__(self, o):
        if not isinstance(o, W): return NotImplemented
        return self.n == o.n
xs = [V(1), 1, "1", None, W(1), V(2), 2]
for x in xs: print([x == y for y in xs], [x != y for y in xs], x == 1, W(1) == x)
print([V(1), 3] == [1, 3], 1 in [V(1)], V(1) in [1, 2], [2, V(3), 1].index(V(1)), (1, V(2)) == (V(1), 2))
print({V(1): "a", 2: "b"}.get(1), {1: "x"}.get(V(1)), len({V(1), 1}))
