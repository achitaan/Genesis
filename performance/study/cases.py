import random
from itertools import groupby
def levels(data):
    lim,*xs=map(int,data.split())
    i,start,best=0,-1,0
    for yes,items in groupby(xs,lambda x:x>lim):
        length=len(list(items))
        if yes and length>best:start,best=i,length
        i+=length
    return f'{start} {best} {sum(max(0,x-lim) for x in xs)}'
def stock(data):
    d={};bad=0
    for row in data.splitlines():
        key,value=row.split()
        after=d.setdefault(key,0)+int(value)
        if after<0:bad+=1
        else:d[key]=after
    return ' '.join([str(bad)]+[f'{key}={d[key]}' for key in sorted(d)])
def digest(data):
    n,x=map(int,data.split())
    for _ in range(n):
        x^=(x<<13)&4294967295
        x^=x>>17
        x^=(x<<5)&4294967295
    return str(x)
def schedule(data):
    n,x=map(int,data.split())
    # Separate states for best solution including / excluding current position.
    a=b=(0,0)
    for _ in range(n):
        x=x*16807%2147483647
        a,b=max(a,b),(a[0]+x%31,a[1]+1)
    return '%s %s'%max(a,b)
def fixtures(name):
    r=random.Random(988392)
    if name=='levels':
        cases=['3 1 4 5 3 9 5','0 0','0 -1 0 1','-2 0 5 0 0','1 2 1 2','-99 -100 -100']
        def make(n):return ' '.join(map(str,[r.randint(-100,100) for _ in range(n+1)]))
        scale=make(100000)
    elif name=='stock':
        cases=['z -1\na 2\nz 1\na -3','x 0','__proto__ 10\nconstructor -1','2 1\n10 4\n01 3\n1 0','a 9\na -10\na -9']
        def make(n):
            keys=['a','x','0','9','_','a2','__proto__','constructor']+['t'+str(i) for i in range(min(1000,n//3))]
            return '\n'.join(f'{r.choice(keys)} {r.randint(-100,100)}' for _ in range(n))
        scale=make(50000)
    elif name=='digest':
        cases=['3 1','0 0','0 4294967295','1 2147483648','2 4294967295','2 1','5 0']
        def make(n):return f'{n} {r.randint(0,4294967295)}'
        scale='4000000 3792910721'
    elif name=='schedule':
        cases=['1 1','0 1','2 31','1 31','3 17','10 2147483646','100 31']
        def make(n):return f'{n} {r.randint(1,2147483646)}'
        scale='2000000 1923483'
    while len(cases)<101:
        x=make(r.randint(1,200))
        if x not in cases:cases.append(x)
    return cases,scale
def all_cases():
    for f in (levels,stock,digest,schedule):
        a,b=fixtures(f.__name__)
        yield f.__name__,(a,list(map(f,a))),([b],[f(b)])
if __name__=='__main__':
    for name,(xs,ys),(big,ys2) in all_cases():print(name,len(xs),ys[0],len(big[0]),ys2[0][:30])
