"""A class made from a named tuple, told apart from an ordinary tuple."""
from collections import namedtuple
class Net(namedtuple("Net", "a n")):
    __slots__ = ()
    def __contains__(self, x):
        return x >= self.a
P = namedtuple("P", "net k")
def show(xs):
    for x in xs:
        if isinstance(x, Net):
            a, n = x
            print("net", a, n, x, 5 in x, isinstance(x, tuple))
        elif isinstance(x, tuple):
            print("tuple", x)
        else:
            print("name", x)
show(["a", Net(1, 2), (1, 2, 3)])
p = P(Net(3, 4), "z")
q = p._replace(k="y")
print(q, p < P(Net(3, 5), "a"), q == p, Net(1, 2) == (1, 2), {Net(1, 2): 5}[Net(1, 2)])
d = {Net(1, 2): 1, (3, 4): 2}
print(d[(1, 2)], d[Net(3, 4)], len(d), Net(1, 2) in d, (3, 4) in d, len(p), sorted([Net(2, 1), Net(1, 9)]))
(a, n), k = p
print(a, n, k, bool(p))
for net, k in [p, q]:
    print(net, k)
