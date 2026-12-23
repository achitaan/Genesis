"""A named tuple keeps its class where a plain tuple can also be."""

# Part 1
from collections import namedtuple
Pair = namedtuple("Pair", "left right")
def pick(c, a, b): return a if c else b
v = pick(True, Pair(1, "b"), Pair(2, "c")); w = pick(True, (3, "x"), (4, "y"))
print(v, w, [v, w], f"{v} {w}", str(v), {"a": v}, v.left, v == (1, "b"))
