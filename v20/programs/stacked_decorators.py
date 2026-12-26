"""Functions with several decorators, inside other functions and at the top, and the names they show."""
from functools import wraps
def counted(f):
    calls = {"n": 0}
    @wraps(f)
    def inner(*args):
        calls["n"] += 1
        r = f(*args)
        print(f.__name__, calls["n"], r)
        return r
    return inner
def times(n):
    def deco(f):
        def run(x):
            for _ in range(n): x = f(x)
            return x
        return run
    return deco
k = 4
@counted
def fact(n): return 1 if n < 2 else n * fact(n - 1)
@counted
@times(2)
def down(x): return x - k
@counted
@counted
def two(x): return x - k
print(fact(3), down(9), two(5), fact.__name__, down.__name__)
class A:
    @counted
    @counted
    def m(self): return 5
A().m()


def outer(k):
    @counted
    def fact(n): return 1 if n < 2 else n * fact(n - 1)
    @times(3)
    def up(x): return x + k
    @counted
    @times(2)
    def down(x): return x - k
    return fact(3), up(1), down(9)
print(outer(2)); print(outer(5))
