"""The order of values, objects and indexes in assignments, += and del."""
log = []
def g(x):
    log.append(str(x))
    return x
def gs(x):
    log.append(x)
    return x
def gl(x):
    log.append(str(x))
    return x
def show(*a):
    print(*a, log)
    log.clear()
def gm(x):
    log.append(str(x))
    return x
class A:
    def __init__(self, v):
        self.v = v
        self.xs = [v]
def ga(x):
    log.append("A" + str(x))
    return A(x)
ga(1).v = g(2)
ga(1).v += g(2)
ga(1).xs[g(0)] = g(3)
ga(1).xs[g(0)] += g(3)
del ga(1).xs[g(0)]
del gl([1, 2, 3])[g(0):g(1)]
show(ga(1).xs + [g(1)], ga(2).xs.index(g(2)), ga(3).v if g(0) else ga(4).v)
for i in range(g(0), g(2)):
    show(i)
while g(0) or g(0):
    pass
show(gs("a") + gs("b") == gs("ab"), not g(1), -g(2), g(1) in gl([1]), {g(1), g(2)} | {g(3)}, gs("a,b").split(gs(","))[g(0)])
show(gs("abc").find(gs("c"), g(1)), gs("a").rjust(g(3), gs("*")))
def yy(n):
    yield g(n)
    yield g(n + 1)
show(list(zip(yy(1), yy(5))), [x for x in yy(g(3)) if g(x) > 3], next(yy(1)))
t = (g(1), g(2)) + (g(3),)
(a, b), c = (g(1), g(2)), g(3)
show(t, a, b, c, *gl([1, 2]), g(4))
