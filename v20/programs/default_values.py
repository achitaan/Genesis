def f(x, acc=[]): acc.append(x); return acc
print(f(1), f(2), f(3, []))
def g(x, seen=None, opts={"a": 1}): return opts.get(x, seen)
print(g("a"), g("b"))

from datetime import timedelta
N = 3
def f(gap=timedelta(minutes=2), k=N * 2, t=tuple([1, 2]), z=(1, 2), s=set()): return gap.total_seconds() + k + len(t) + len(z) + len(s)
class A:
    def m(self, d=timedelta(hours=1), q=max(1, 5)): return d.total_seconds() + q
print(f(), f(timedelta(1)), A().m(), A().m(q=2))
