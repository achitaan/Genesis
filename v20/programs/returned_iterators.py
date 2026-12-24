"""Functions that return an iterator, directly or through a variable, and fields set with setattr()."""
def evens(xs):
    result = (x for x in xs if x % 2 == 0)
    return result
def pairs(xs):
    found = zip(xs, xs[1:])
    return found
class A:
    def __init__(self): self.d = {1: 2, 3: 4}
    def every(self):
        value = iter(self.d.items())
        return value
    def big(self, n):
        value = (k for k, v in self.d.items() if v > n)
        return value
print(list(evens([1, 2, 4])), [a + b for a, b in pairs([1, 2, 3])], list(A().every()), sum(A().big(1)))


class B:
    def __init__(self): self.d = {1: 2, 3: 4}
    def pairs(self):
        return iter(self.d.items())
    def big(self, n):
        return (k for k, v in self.d.items() if v > n)
    def each(self): return iter(self.d)
print(list(B().pairs()), sum(B().big(1)), next(B().each()))


class T:
    def __init__(self, n): self.n = n
    def add(self, k): return self.n + int(k)
    def show(self): return [self.n]
class S:
    def __init__(self): self.t = None
    def deal(self, n): setattr(self, "t", T(int(n)))
    def fresh(self, n):
        t = T(int(n) * 2)
        setattr(self, "t", t)
    def run(self, c, *v):
        if c == "deal": return self.deal(*v)
        if c == "fresh": return self.fresh(*v)
        return getattr(self.t, c)(*v)
s = S()
for w in ["deal 3", "add 4", "show", "fresh 5", "show"]: print(s.run(*w.split()))
