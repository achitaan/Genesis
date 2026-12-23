R = {}
def reg(name):
    def deco(fn):
        def inner(*a):
            print("run", name, fn.__name__, len(a)); return fn(*a)
        R[name] = inner
        return inner
    return deco
@reg("one")
def one(x): return x + 1
@reg("two")
def two(x, y): return x * y
print(one(1), R["two"](3, 4), two(5, 6))

def twice(fn): return lambda x: fn(fn(x))
def tag(t):
    def d(fn): return lambda x: f"<{t}>{fn(x)}</{t}>"
    return d
@twice
def inc(x): return x + 1
@tag("b")
@tag("i")
def show(x): return str(x)
print(inc(3), show(5))

class A:
    def __init__(self): self.x = 1
class B: pass
class C:
    def __init__(self): self.y = 2
for o in (A(), None): print(getattr(o, "x", "none"))
print(getattr(C(), "x", 0), getattr(C(), "y", 0))
