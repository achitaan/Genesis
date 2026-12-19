"""Exercise the native release and verify failures never reach the backend."""
import subprocess as sp
from pathlib import Path
import tempfile
import random
import itertools

root=Path(__file__).resolve().parent
compiler=root/'genesis'
if not __debug__:raise SystemExit('assertions required')

with tempfile.TemporaryDirectory() as dir:
    tmp=Path(dir)
    source=tmp/'main.gen'
    def invoke(*args,ok=True):
        p=sp.run([compiler,*args],capture_output=True,text=True,cwd=tmp,timeout=30)
        assert p.returncode==int(not ok),(args,p.stderr,p.stdout)
        return p.stdout if ok else p.stderr
    for d in ('verified','pairs','certified','meter','tiered','samples','native07','transfer07'):
        print(d,invoke('test',root.parent/'applications'/d).strip(),flush=True)
    source.write_text(r'test "parse" {assertEq(unwrapOr(parseIntOpt("\n5"),0),5)}')
    assert invoke('test',source)=='1 passed\n'
    negative=[
        r'test "bad parser" {assertEq(unwrapOr(parseIntOpt("\n5"),0),0)}',
        (root.parent/"applications/transfer07/main.gen").read_text().split("test ")[0].replace("cents:b.cents+amount","cents:b.cents"),
        "type Row { n:Int } @f(x:Row)I=x.n+1",
        "type Row { n:Int } @f(x:Row)B=x==x",
        '@f(x:I)I=x+1',
        '@f(x:I)I=x/0',
        '@f(x:I)I ensures result==x {if x==123456 {return 42} x}',
        '@f(x:I)I requires x>1 && x<1 {x}',
        '@f(xs:[I])I=xs[0]',
        '@f(xs:[I])I {ys:=xs ys[len(xs)]=0 1}',
        '@f(x:I)I requires x>2 {x} @main{f(0)}',
        '@f(x:I)I requires x>=0 ensures result==x decreases x {f(x)}',
        '@f(x:I)I requires x>=0 ensures result==x decreases x {if x==0 {return 1} f(x-1)+1}',
        '@f(x:I)I=f(x)',
        '@f(){while true {}}',
        '@f(){x:=1 while x>0 invariant x>=0 decreases x {x=x}}',
        '@f(){x:=1 while x>0 invariant x>=0 decreases x {x-=2}}',
        '@f(){x:=1 while x>0 invariant x>=2 decreases x {x-=1}}',
        '@f(){x:=9007199254740991 for i:0..1 {x+=1}}',
        '@f(){x:=0 for i:0..10000001 {x+=1}}',
        '@f(){x:=0 for i:0..3 {x+=x}}',
        '@f(){let n=2 n+=1}',
        '@f(n:I)I=sum(fill(n,n))',
        '@f(xs:[I])I=sum(xs)',
        '@f(s:S)S=readTextOr(s,"")',
        '@f()I=await g() @g()I=1',
        'async fn f()->Int {1} @main{f()}',
        '@main{} test "bad" {assert(false)}',
        '@unused()I ensures false {1} @main{}',
        '@f()I {let x:Bool=4 x}',
        '@f(a:I)I requires a>=0 {a} @main{f(-1)}',
        '@f(n:I)I requires n>0 ensures result>0 {if n>1 {return 1} 0}',
    ]
    (tmp/'bad.gen').write_text('@unsafe(x:I)I=x*x')
    negative.append('import "./bad.gen" @main{}')
    for src in negative:
        source.write_text(src)
        error=invoke('build',source,'-o','artifact',ok=False)
        assert 'native backend' not in error and not (tmp/'artifact').exists(),src
    print(len(negative),'rejected before emission')
    source.write_text('import "./ok.gen" @main!io{print(absval(-1))}')
    (tmp/'ok.gen').write_text('@absval(x:I)I ensures result>=0 {if x<0 {-x} else {x}}')
    assert invoke('run',source)=='1\n'
    source.write_text('''@main!io{
      if tryWriteText("data","test"){print(readTextOr("data",""))}
      print(len(readBytesOrEmpty("data")))
      print(readTextOr("missing","default"))
    }''')
    assert invoke('run',source)=='test\n4\ndefault\n'
    source.write_text('@=pack(numbers(s))')
    invoke('build',source,'-o','values')
    rng=random.Random(308)
    for n in [1,2,100,10000]:
        xs=[rng.randint(-100000000,100000000) for _ in range(n)]
        data='\t '.join(map(str,xs))
        assert sp.check_output([tmp/'values'],text=True,input=data)==' '.join(map(str,xs))
    for text in ['bad','-','+++1','100000001','-100000001','1 2 3x','+','--1','']:
        assert sp.check_output([tmp/'values'],text=True,input=text)==''
    print('imports, file effects, decimal parser and buffered output passed')
