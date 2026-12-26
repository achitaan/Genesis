"""Tuples that contain lists of such tuples: unpacking, matching and tests of their type."""
class T:
    def __init__(self, k, t): self.kind, self.text, self.column = k, t, 1
def check(items, names, errors):
    for at_, (kind, token, argument, power) in enumerate(items):
        if kind == "name" and token.text not in names: errors.append((token.column, "unknown " + token.text))
        elif kind == "multi":
            if len(argument) > 1: errors.append((token.column, "more"))
        elif kind == "group":
            check(argument, names, errors)
        if power is not None and not 1 <= int(power.text[1:]) <= 5: errors.append((power.column, power.text))
def item(n):
    t, power = T("x", "a"), None
    if n == 0: kind, argument = "name", None
    elif n == 1: kind, argument = "multi", [T("h", "1"), t]
    else: kind, argument = "group", [item(0), item(1)]
    if n == 2: power = T("p", "^9")
    return (kind, t, argument, power)
e = []
check([item(0), item(1), item(2)], ["b"], e)
print(e)


def tree(n):
    if n == 0: return 7
    if n == 1: return "s"
    if n == 2: return (tree(1), tree(0))
    if n == 3: return [tree(2), tree(1), tree(0)]
    return ("k", tree(n - 1), None)
def show(x, d=0):
    if isinstance(x, tuple): return "(" + " ".join([show(y, d + 1) for y in x]) + ")"
    if isinstance(x, list): return "[" + ",".join(map(show, x)) + "]"
    if x is None: return "-"
    return f"{d}{x!r}"
def total(x):
    match x:
        case (a, b): return total(a) + total(b)
        case (str() as k, v, None): return len(k) + total(v)
        case [*ys] if isinstance(x, list): return sum(total(y) for i, y in enumerate(ys))
        case int(): return x
        case _: return 0
for n in range(6): print(show(tree(n)), total(tree(n)), type(tree(n)).__name__)
xs = [tree(4), tree(5)]
for i, (a, b, c) in enumerate(xs): print(i, a, show(b), c)
print([isinstance(t, tuple) for t in tree(3)], tree(4) == ("k", tree(3), None), tree(4) in xs)
