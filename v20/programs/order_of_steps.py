"""The order in which arguments, bounds, formats and items are computed."""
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
d = {}
d[gs("k")] = g(1)
show(d)
d[gs("k")] += g(2)
show(d)
xs = [1, 2, 3, 4]
xs[g(0)], xs[g(1)] = g(5), g(6)
show(xs)
xs[g(1):g(3)] = [g(7)]
show(xs)
show({gs("a"): g(1), gs("b"): g(2)}, {g(3), g(3)}, [*[g(1)], g(2)])
show(g(2) if g(0) else g(4))
show(f"{gs('q'):>{g(5)}}{g(2)}", "%s %s" % (g(1), g(2)), "{} {}".format(g(1), g(2)))
show(gs("abc")[g(0):g(2)], gl([1, 2])[g(1)], min(g(3), g(2), key=lambda q: g(-q)))
show({**{gs("a"): 1}, gs("b"): g(2)}, dict(a=g(1), b=g(2)), "x".join([gs("a"), gs("b")]))
xs.insert(g(0), g(9)); show(xs)
print(gs("a"), gs("b"), sep=gs("-"), end=gs("\n")); show()
show([(g(a), g(b)) for a in range(2) for b in range(g(1), g(3))])
a = b = g(4); show(a, b)
show(divmod(7, 2), pow(2, 3, 5), g(1) + g(2) * g(3), (g(1) or g(2)) and g(3))
x = [gl([1]), gl([2])][g(1)][g(0)] = g(5); show(x)
show("abc".replace(gs("a"), gs("b")), d.get(gs("z"), g(5)), d.setdefault(gs("y"), g(6)), d.pop(gs("w"), g(7)), list(enumerate(gl([1]), g(3))), list(range(g(0), g(5), g(2))), list(zip(gl([1]), gl([2]))))
def up(*a, **k):
    return a
show(up(g(1), *gl([2, 3]), g(4)))
show(sum(gl([1]), g(2)), sorted(gl([2, 1]), key=lambda q: g(q), reverse=g(1)))
assert g(1) == g(1), gs("m")
show(isinstance(g(1), int), g(2) in gl([1, 2]), g(1) is g(1))
