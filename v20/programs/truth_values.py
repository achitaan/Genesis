"""Conditions with a part that always fails, 'in' on several types, and 'and'/'or' that give back one of their operands."""
import sys
print(True in range(3), 1.0 in range(3), 1.5 in range(3), "1" in range(3), None in range(2), 2 in range(0, 9, 2), 1e20 in range(3))
def f(v, x):
    return x in v
for v in ("abc", range(5), (1, 2), [3, 4], {5: 1}, {6}):
    for x in (1, 3, 5):
        try:
            print(f(v, x), end=" ")
        except TypeError as e:
            print("TE", end=" ")
print()
class A:
    def __init__(self, k):
        self.k = k
    def ok(self):
        return self.k > 1
def g(a, n):
    if a is not None and n > 0 and a.ok():
        return "yes"
    return "no"
print(g(A(1), 1), g(A(2), 1), g(None, 1), g(A(2), 0))
def h(x):
    if isinstance(x, int) and x.missing:
        return 1
    return 2
for v in ("a", 5):
    try:
        print(h(v))
    except (AttributeError, RuntimeError):
        print("failed")

def f(a, b, c):
    return (a and b) or c
print(f("x", "y", "z"), f("", "y", "z"))

def g(a, b, c):
    return (a and b) or c
print(g(1, True, 3), g(5, False, 2), g(2, 7 > 3, 8))
def h(a, b, c):
    x = (a or b) and c
    y = (a or b) or c
    return x, y
print(h(4, True, 5), h(0, True, 5), h(0, False, True), h(3, False, 5))
def k(a, b, c):
    x = (a or b) or c
    return x
print(k(3, True, None), k(0, True, None), k(0, False, None))

YES = len('a') == 1
def t():
    v7 = 10
    def f8(p, q=2):
        if (v7 != 2) is YES:
            return {v7: 5 for a, b in {1: 2}.items()}
        return {v7: 6 for c in [1]}
    def f9(p):
        return {v7: 5 for a, b in dict(zip([(-5, 'x')], [{10: 0.0}])).items()}
    def f10(p):
        return {v7: 5 for a in [1]}, [v7 for a in [2]], v7 != 2, (v7 != 2) is YES
    print(f8(1), f9(2), f10(3))
t()

class R:
    def __init__(self):
        self.n = 0
    def go(self, args):
        self.n += len(args)
        print("go", self.n)
def run(r, name, args):
    h = (lambda a: r.go(a)) if name == "go" else None
    if not h is not None:
        print("bad", name)
        return
    h(args)
r = R()
run(r, "go", [1])
run(r, "no", [1])
def f(x):
    if not not x:
        return 1
    return 2
print(f([]), f([1]), f(None))
