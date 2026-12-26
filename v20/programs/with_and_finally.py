from contextlib import contextmanager
class T:
    def __init__(self, n): self.n = n
    def __enter__(self): print("in", self.n); return self
    def __exit__(self, *a): print("out", self.n); return self.n == 9
@contextmanager
def tag(n, m="z"):
    print("<", n, m)
    try:
        yield n * 2
    finally:
        print(">", n)
def f(k):
    for i in range(3):
        with T(i) as t:
            if i == k: return t.n * 100
            if k == 7: continue
            if k == 8: break
        with tag("q") as z, T(5):
            for j in range(3):
                if j == k: return z
    return -1
for k in (0, 1, 2, 7, 8): print(f(k))
with T(9): raise ValueError("x")
try:
    with T(1): raise ValueError("y")
except ValueError as e: print("got", e)
def g(x):
    while True:
        try:
            if x == 0: return "zero"
            if x == 1: break
            if x == 2:
                x = 0
                continue
            return 10 // (x - 3)
        except ZeroDivisionError:
            return "div"
        finally:
            print("fin", x)
    return "end"
for i in range(5): print(g(i))
class R:
    def __init__(self, n): self.n = n
    def __iter__(self): return self
    def __next__(self):
        if self.n <= 0: raise StopIteration
        self.n -= 1
        return self.n
r = R(5); print(next(r)); print(list(r)); print(sum(R(4)), [x * 2 for x in R(3)])
def kw(a, *, b=2, **o): return a + b + sum(o.values()), sorted(o)
print(kw(1), kw(1, b=3, c=4, d=5), kw(1, **{"e": 6}))
def add(a, b, c): return a + b * c
row = {"a": 1, "b": 2, "c": 3}
print(add(*[1, 2, 3]), add(**row), add(1, *(4, 5)), add(*map(int, "1 2 3".split())))
try: add(**{"a": 1, "b": 2, "c": 3, "z": 1} if row else row)
except TypeError as e: print(e)
xs = list(range(10)); del xs[1::3]; print(xs); xs[::2] = [0] * len(xs[::2]); print(xs); del xs[::-2]; print(xs)
