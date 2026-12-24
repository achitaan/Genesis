# writes programs in which a class has methods named like those of the builtin types, used in many forms
import random
M0="items keys values copy clear popitem upper lower strip split title sort reverse read readline readlines close popleft isdigit splitlines getvalue total elements most_common hexdigest digest groups group start end span as_tuple conjugate bit_length date time isoformat weekday year popall send throw resolve stem parent exists is_file name result cancel done submit run notify acquire release".split()
M1="get pop append add remove discard index count find replace join split format update extend startswith endswith encode setdefault insert match search findall sub fullmatch write writerow union intersection difference issubset rjust center zfill strftime quantize isdisjoint heappush put partition removeprefix translate rotate appendleft".split()
F0=["x = o.{m}()\n    n = o.n\n    print(x, n)","for y in o.{m}(): print(y, o.n)","print([y for y in o.{m}()], o.n)","print(sorted(o.{m}()), o.n)","x, y = o.{m}()\n    print(x, y, o.n)","print(len(o.{m}()), o.n)","if o.{m}(): print('t', o.n)","r = [o.{m}(), o.n, o.{m}()]\n    print(r)","f = o.{m}\n    a = o.n\n    b = f()\n    print(a, b, o.n)","o.{m}()\n    print(o.n)","print(f'{{o.{m}()}} {{o.n}}')","print(*o.{m}())","x = list(o.{m}()) + [o.n]\n    print(x)","print(1 in o.{m}(), o.n)","print(sum(o.{m}()), max(o.{m}()), o.n)","print(dict([(1, o.{m}())]), o.n)","print({{k: v for k, v in enumerate(o.{m}())}}, o.n)","print(list(map(lambda q: q.{m}(), [o, o])), o.n)","print(next(iter(o.{m}())), o.n)","print(o.{m}()[0], o.{m}()[-1:], o.n)","print(o.{m}() == o.{m}(), o.n)"]
F1=["x = o.{m}(o.n)\n    n = o.n\n    print(x, n)","for y in o.{m}(2): print(y, o.n)","r = [o.{m}(1), o.n, o.{m}(o.n)]\n    print(r)","f = o.{m}\n    a = o.n\n    print(a, f(3), o.n)","o.{m}(4)\n    print(o.n)","print([o.{m}(y) for y in range(3)], o.n)","print(list(map(o.{m}, [1, 2])), o.n)","print(sorted([3, 1, 2], key=o.{m}), o.n)","if o.{m}(1) and o.n: print(o.n)","x = o.{m}(o.{m}(1)[0])\n    print(x, o.n)","print(sum(o.{m}(2)), o.n)","x = o.{m}(1) or [9]\n    x += [1]\n    print(x, o.n)"]
F2=["print(o.{m}(1, 2), o.n)","print(o.{m}(1, b=3), o.n)","print(o.{m}(b=1, a=2, k=3))","o.{m}(3, 4)\n    print(o.n)","o.{m}(a=3)\n    print(o.n)","o.{m}(3, k=o.n)\n    print(o.n)","print(o.{m}(*[7, 8]), o.{m}(9))"]
def prog(r):
    ms=r.sample(M0,4); ns=r.sample(M1,4)
    t="class T:\n    def __init__(self):\n        self.n = 0\n"
    for i,m in enumerate(ms): t+=f"    def {m}(self):\n        self.n += {i+1}\n        return [self.n, {i}]\n"
    for i,m in enumerate(ns):
        if m not in ms: t+=f"    def {m}(self, a):\n        self.n += {i+2}\n        return [self.n, a]\n"
    ws=[m for m in r.sample(M1,4) if m not in ms+ns]
    for i,m in enumerate(ws): t+=f"    def {m}(self, a, b=5, *, k=1):\n        self.n += {i+2}\n        return [self.n, a, b, k]\n"
    k=0
    for m in ws:
        for f in r.sample(F2,3): t+=f"def f{k}(o):\n    "+f.format(m=m)+"\n"; k+=1
    for m in ms:
        for f in r.sample(F0,3): t+=f"def f{k}(o):\n    "+f.format(m=m)+"\n"; k+=1
    for m in ns:
        if m in ms: continue
        for f in r.sample(F1,3): t+=f"def f{k}(o):\n    "+f.format(m=m)+"\n"; k+=1
    return t+"".join(f"f{i}(T())\n" for i in range(k))
import sys
r=random.Random(int(sys.argv[1])); n=int(sys.argv[2])
for i in range(n): print(f"### n{sys.argv[1]}_{i}\n"+prog(r),end="")
