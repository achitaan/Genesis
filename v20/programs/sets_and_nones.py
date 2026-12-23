d = {}
d["a"] = None
print(d, {}, len(d), d == {"a": None}, {1: None} == {1: None})
e = dict()
print(e, set(), {1}, {1} | {2}, frozenset())
s = {3, 4}
s.discard(3)
print(s == {4}, d.pop("a"), d, dict.fromkeys("ab"), [x for x in s], s.pop())
t = set("hello")
t.update("xy")
t.remove("x")
print(sorted(t), len(t & {"h"}), sorted(t ^ {"h", "z"}), {"h"} <= t)
f = frozenset([1])
g = f | {2}
print(f, g, g - {1}, g & {2}, {1} | f, set(g), f in {f}, {g: 1}, g ^ {5}, f == {1})
