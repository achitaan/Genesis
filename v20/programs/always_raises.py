"""Calls that always raise, inside conditions, comprehensions and and/or, keep their own exception."""
class E(Exception):
    pass
class A:
    def go(self, x):
        return x + 1
class B:
    def go(self, x):
        raise E("b" + str(x))
def bad(m):
    raise E("bad " + m)
def t(f):
    try:
        print(f())
    except E as e:
        print("E", e)
t(lambda: [o.go(1) for o in [A(), A()]])
t(lambda: [o.go(1) for o in [A(), B()]])
def a(x):
    return x if x > 1 else bad("small")
t(lambda: a(1))
t(lambda: a(2))
def b(x):
    return x and bad("yes")
t(lambda: b(0))
t(lambda: b(3))
def c(x):
    if x > 0 and bad("cond"):
        return 1
    return 2
t(lambda: c(0))
t(lambda: c(3))
t(lambda: [bad(str(i)) for i in range(3)])
t(lambda: sum(bad(str(i)) for i in range(0)))
