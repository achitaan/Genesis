"""Truth of dictionary views and ranges."""
def f(d):
    v = d.values()
    if v: print("yes", len(v))
    else: print("no")
    for k in v: print(k)
    for k in v: print(k)
f({}); f({"a": 1})
def g(d, n):
    k, i, r = d.keys(), d.items(), range(n)
    print(bool(k), not i, 1 if r else 2, bool(range(1, 0)))
g({}, 0); g({1: 2}, 3)
