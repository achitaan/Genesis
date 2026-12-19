"""Grade frozen first attempts and time whole executable invocations."""
import hashlib, itertools, json, random, runpy, statistics, subprocess, tempfile, time
from pathlib import Path
root=Path(__file__).resolve().parent
langs={'genesis':'gen','python':'py','rust':'rs'}
tasks='order net travel balance groups'.split()
def stamp():
    stats={}
    for language,ext in langs.items():
        folder=root/language
        files=[folder/(t+'.'+ext) for t in tasks]
        start=int((folder/'start').read_text())
        ends={f.name:f.stat().st_mtime_ns for f in files}
        stats[language]={'start_ns':start,'end_ns':ends,'seconds':(max(ends.values())-start)/1e9,
            'sha256':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in files}}
    with (root/'generation.json').open('x') as f:json.dump(stats,f,indent=2)
def oracle(t,x):
    if t=='order':out=sorted(x)
    if t=='net':out=[sum(x),len(x)]
    if t=='travel':out=[b-a for a,b in zip(x,x[1:])]
    if t=='balance':out=itertools.accumulate(x)
    if t=='groups':out=[len(list(g)) for _,g in itertools.groupby(x)]
    return ' '.join(map(str,out))
def run():
    if not __debug__:raise SystemExit('enable assertions')
    stats=json.loads((root/'generation.json').read_text())
    for lang,v in stats.items():
        for f,d in v['sha256'].items():
            assert hashlib.sha256((root/lang/f).read_bytes()).hexdigest()==d
    rng=random.Random(48329)
    cases=[[0],[-10000,10000],[-5,-5,4,4,4,8,4],[1]*50]
    cases+=[[rng.randint(-30,30) for _ in range(n)] for n in (3,6,17,123,413)]
    large=[rng.randint(-10000,10000) for _ in range(250000)]
    samples={}
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        for t in tasks:
            py=runpy.run_path(str(root/'python'/(t+'.py')))['solve']
            rust=d/'main.rs'
            rust.write_text((root/'rust'/(t+'.rs')).read_text()+'''
fn main(){let s=std::io::read_to_string(std::io::stdin()).unwrap();print!("{}",solve(&s));}''')
            g=d/(t+'-g')
            r=d/(t+'-r')
            subprocess.run([root.parent/'v07/genesis','build',root/'genesis'/(t+'.gen'),'-o',g],check=True)
            subprocess.run(['rustc','--edition=2021','-O',rust,'-o',r],check=True)
            for xs in cases+[large]:
                text=' '.join(map(str,xs))
                expected=oracle(t,xs)
                assert py(text)==expected
                data=text.encode()
                answer=expected.encode()
                for exe in [g,r]:assert subprocess.check_output([exe],input=data)==answer
            times={'genesis':[],'rust':[]}
            for i in range(12):
                for key,exe in [('genesis',g),('rust',r)][::(-1)**i]:
                    start=time.perf_counter_ns()
                    actual=subprocess.check_output([exe],input=data)
                    elapsed=(time.perf_counter_ns()-start)/1e6
                    assert actual==answer
                    times[key].append(elapsed)
            samples[t]=times
            print(t,{k:statistics.median(a) for k,a in times.items()},flush=True)
    print('sum of medians', {k:sum(statistics.median(a[k]) for a in samples.values()) for k in ['genesis','rust']})
    return samples
if __name__=='__main__':
    import sys
    if sys.argv[1:]==['--capture']:stamp()
    else:
        result=run()
        if len(sys.argv)==2:
            with open(sys.argv[1],'x') as f:json.dump(result,f,indent=2)
