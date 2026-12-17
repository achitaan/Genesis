"""Paired numeric regression check using independent expected answers and an identical driver."""
import tarfile,tempfile,json,sys,subprocess as sp,hashlib,time,random,statistics,math
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root.parent))
from baselines import build,runner
from workloads.grade import run
def primes(s):
    n=int(s)
    bits=bytearray([1])*(n+1)
    for p in range(2,math.isqrt(n)+1):
        if bits[p]:
            bits[p*p::p]=bytes((n-p*p)//p+1)
    return f'{sum(bits[2:])} {sum(i for i in range(2,n+1) if bits[i])}'
def grid(s):
    w,h,seed=map(int,s.split())
    # Traverse in the opposite direction to the specified implementation.
    row=[10**12]*(w+1)
    row[w-1]=0
    for r in reversed(range(h)):
        for c in reversed(range(w)):
            row[c]=min(row[c],row[c+1])+1+(r*1237+c*3571+r*c+seed)%1021
    return str(row[0])
def rank(s):
    n,x=map(int,s.split())
    xs=[]
    for _ in range(n):
        x=x*48271%2147483647
        xs.append(x)
    return str(sum((i+1)*a for i,a in enumerate(sorted(xs)))%1000000007)
r=random.Random(6023)
inputs=[
 (primes,[str(n) for n in [0,1,2,3,4,7,10,47,49,100,*r.sample(range(101,3000),20)]],'2500000'),
 (grid,['1 1 20','1 9 0','11 1 42']+[f'{r.randint(1,90)} {r.randint(1,90)} {r.randint(0,1000)}' for _ in range(27)],'2300 2000 71'),
 (rank,['0 1','1 1','2 2147483646']+[f'{r.randint(3,2000)} {r.randint(1,2147483646)}' for _ in range(27)],'600000 478')]

