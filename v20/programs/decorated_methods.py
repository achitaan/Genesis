"""Decorated methods that are looked up by name, kept in a table or passed on as values."""
from functools import wraps
class E(Exception): pass
def traced(f):
    @wraps(f)
    def inner(*args, **more):
        return f(*args, **more)
    return inner
class B:
    def __init__(self): self.n = 0
    def do_add(self, a):
        self.n += int(a)
        return [str(self.n)]
    @traced
    def do_swap(self, a, b): return [b, a]
    def do_none(self): return ["x"]
    def run(self, words):
        action = getattr(self, "do_" + words[0], None)
        if action is None: raise E("unknown " + words[0])
        return action(*words[1:])
b = B()
for line in ["add 3", "swap a b", "none", "bad 1"]:
    try: print(b.run(line.split()))
    except E as e: print("E", e)


def logged(f):
    def run(self, *args):
        self.n += 1
        return f(self, *args)
    return run
class Table:
    def __init__(self):
        self.n = 0
        self.table = {"add": self.add, "swap": self.swap, "none": self.none, "opt": self.opt}
    def add(self, a):
        self.n += int(a)
        return [str(self.n)]
    @traced
    def swap(self, a, b): return [b, a]
    @logged
    def none(self): return ["x"]
    @traced
    def opt(self, a, b="z"): return [a + b]
    @traced
    def run(self, words):
        action = self.table[words[0]]
        return action(*words[1:])
t = Table()
for line in ["add 3", "swap a b", "none", "opt 1", "opt 1 2", "add 0"]:
    print(t.run(line.split()))
try: t.run(["swap", "a"])
except TypeError as e: print(e)


class P:
    def __init__(self, ts): self.ts, self.i = ts, 0
    def at(self, *texts): return self.ts[self.i] in texts
    def go(self):
        f = self.at
        return (lambda f_: f_)(self.at)(*("a", "b")), f("b"), f(*["c", "a"])
print(P(["a"]).go())
