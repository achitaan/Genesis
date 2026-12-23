"""Items and conditions that always fail must fail when they are reached, and only then."""
class A:
    def __init__(self, k):
        self.k = k
def t(f):
    try:
        print(f())
    except (AttributeError, TypeError, RuntimeError):
        print("failed")
def a():
    return [x.nothing for x in [A(1)]]
def b():
    return {x.nothing for x in [A(1)] if x.k > 5}
def c():
    return {x: 1 for x in []}
def d():
    return [x for x in [1, 2] if x is None]
def e():
    return sum(y.zip for x in [A(1)] for y in [x])
def f():
    for p, q in [1, 2]:
        print(p)
    return 3
def g():
    n = 0
    for p, q in []:
        n += 1
    else:
        n = 9
    return n
def h():
    return [p for p, q in [1, 2]]
def i():
    return [1 for x in [A(1)] if x.wrong]
for z in (a, b, c, d, e, f, g, h, i):
    t(z)
def j():
    return sum([], 5), sum([]), max([], default=3), list(map(str, [])), dict([]), any([]), sorted([]), list(filter(None, [])), next(iter([]), 4)
t(j)
def k():
    try:
        return max([])
    except ValueError as e:
        return str(e)
t(k)
def l():
    try:
        return next(iter([]))
    except StopIteration:
        return "stop"
t(l)
def m():
    return max((x.no for x in [A(1)]), default=4)
t(m)
def o():
    return dict((x.no, 1) for x in [A(1)])
t(o)
def p():
    return any(x.no for x in [A(1)])
t(p)

def pick(c, a, b):
    return a if c else b
def pairs(n, s):
    v3 = pick(n > 1, [(x, -5) for i, x in zip([1, 2], s)], list((dict([('Zed', 2 ** 40)]) if n else {**{'': 0}, 'b': -5}).items()))
    v3.append((pick(n > 0, '12'.upper(), 'x y'[::-1]), 100 * 3 & 3))
    return v3
print(pairs(0, "ab"), pairs(2, "ab"))

def t22():
    if ','.join((i19x[1] for i19, i19x in enumerate([['']]) for i19y in range(1))).startswith('a'):
        pass
try:
    t22()
except IndexError as e:
    print(e)
def f(n):
    def g(p): return p
    v = {**{}, 100 > n: ord}
    return len(v)
print(f(1))
def h(x, n):
    v2 = n
    v15 = [["a"], ["b", x]] if n > 1 else [list("abc")]
    if n > 2:
        v15 = [sorted(v15[-1] if n <= 5 else v15[0], key=lambda s: s[::-1]), ("a,b" or x).split()]
    return v15
print(h("q", 1), h("q", 2), h("q", 3))
