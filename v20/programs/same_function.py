def a(): return 1
def b(): return 2
class C:
    def m(self): return 3
    def go(self): return [self.m]
xs = [a, b, a]; xs.remove(a); print(xs[0] is b, a in xs, b == a, a == a, xs.count(a), xs.index(a), len({a, b, a}), {a: "x", b: "y"}[b])
c, d = C(), C()
hs = [c.m, d.m]
print(c.m in hs, hs[0] == c.m, c.m == d.m, c.go()[0] == c.m); hs.remove(d.m); print(len(hs), C().m in hs)
f = lambda: 5; g = lambda: 5; ys = [f, g]; ys.remove(g); print(ys == [f], f == g, ys[0]())
ops = {"n": len, "s": sum}
print(ops["n"] is len, ops["s"] is len, ops["n"]([1, 2]))

class Bus:
    def __init__(self): self.subs = {}
    def on(self, k, f): self.subs.setdefault(k, []).append(f)
    def off(self, k, f):
        if f in self.subs.get(k, []): self.subs[k].remove(f); return True
        return False
    def emit(self, k, *a):
        for f in list(self.subs.get(k, ())): f(*a)
class L:
    def __init__(self, bus, n): self.bus, self.n = bus, n; bus.on("e", self.hear)
    def hear(self, x): print(self.n, "heard", x)
    def stop(self): return self.bus.off("e", self.hear)
b = Bus(); p, q = L(b, "p"), L(b, "q")
b.emit("e", 1); print(p.stop(), p.stop()); b.emit("e", 2)

T = {}
def op(name):
    def w(f): T[name] = f; return f
    return w
class A:
    def __init__(self): self.s = []
    @op("push")
    def push(self, x): self.s.append(x)
    @op("add")
    def add(self, *xs, ): self.s.append(sum(xs))
    @op("dup")
    def dup(self, n=2): self.s = self.s * n
a = A()
T["push"](a, 3); T["add"](a, 1, 2, 3); T["dup"](a); T["dup"](a, 1); a.push(9); print(a.s, sorted(T), [T[k].__name__ for k in T])
