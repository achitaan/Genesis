from collections import Counter
from itertools import accumulate,pairwise
from random import Random
def latency(s):
    a=sorted(map(int,s.split()))
    return a[0],a[len(a)//2],a[(len(a)-1)*95//100],a[-1]
def balance(s):
    a=list(accumulate(map(int,s.split())))
    return a[-1],min(a),a.index(min(a))
def climb(s):
    d=[y-x for x,y in pairwise(map(int,s.split()))]
    return sum(max(0,x) for x in d),max(d),d.index(max(d))
def mode(s):
    counts=Counter(s.split())
    best=min(counts,key=lambda k:(-counts[k],k))
    return best,counts[best]
def tank(s):
    n,x=map(int,s.split())
    level=zeros=0
    for _ in range(n):
        x=x*48271%2147483647
        level=max(0,min(500,level+x%101-50))
        zeros+=level==0
    return level,zeros
def new_cases():
    rng=Random(98105)
    vocab=['__proto__','constructor','0','01','a','999','10','2']+['val'+str(i) for i in range(2000)]
    for f,limit,examples in [
        (latency,300000,['3 9 -1 7','-20000','20000 -20000','0 0 0']),
        (balance,250000,['5 -7 3 -3','100','1 2 3','-1 -1 2 -2','0 0']),
        (climb,250000,['7 2 4 6 5','4 3 1','1 1','-10000 10000','2 2 2 2']),
        (mode,120000,['d a d 9 9','2 10','__proto__ constructor __proto__','01 1','5 50 500','z']),
        (tank,2000000,['0 7','1 1','100 2147483646','0 2147483646','200 900'])]:
        def make(n):
            if f==tank:return f'{n} {rng.randint(1,2147483646)}'
            if f==mode:return ' '.join(rng.choices(vocab[:max(10,n//4)],k=n))
            z=20000 if f==latency else 10000
            return ' '.join(str(rng.randint(-z,z)) for _ in range(n))
        while len(examples)<101:
            s=make(rng.randint(2,210))
            if s not in examples:examples.append(s)
        def group(xs):return xs,[' '.join(map(str,f(s))) for s in xs]
        yield f.__name__,group(examples),group([make(limit)])
