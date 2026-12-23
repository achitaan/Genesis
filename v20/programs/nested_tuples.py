import sys
def parse(ts):
    t = ts.pop(0)
    if t in "+*":
        a = parse(ts)
        b = parse(ts)
        return (t, a, b)
    return int(t)
def ev(n):
    if isinstance(n, tuple):
        op, a, b = n
        return ev(a) + ev(b) if op == "+" else ev(a) * ev(b)
    return n
def show(n):
    if isinstance(n, int):
        return str(n)
    return f"({show(n[1])} {n[0]} {show(n[2])})"
e = parse("+ 1 * 2 + 3 4".split())
print(ev(e), show(e), e, e == e)
print(e == parse("+ 1 * 2 + 3 4".split()), e != parse(["1"]), {e: 1}[e], sorted([parse(["3"]), 2]) if False else "")
