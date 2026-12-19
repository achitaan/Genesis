"""Alternate two compilers over the same source, inputs and exact output oracle."""
import json, os, subprocess as sp, sys, tempfile, time, statistics as stats, hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[2]
def oracle(x,app):
    units=max(0,min(10000000,int(x) if x!='invalid' else 0))
    if app in ('pairs','formula'):return str(units*(units-1)//2)
    rate=max(5,100-units//100000) if app=='tiered' else 3
    return str(5+units*rate)
def timed(cmd, data=None):
    start=time.perf_counter_ns()
    result=sp.run(cmd,input=data,stdout=sp.PIPE,stderr=sp.PIPE,check=True,timeout=30)
    return (time.perf_counter_ns()-start)/1e6,result.stdout
def median(rows):
    return {k:round(stats.median(v),4) for k,v in rows.items()}
def measure(previous,source,app):
    dirs={'0.5':previous,'0.6':root}
    inputs=['0','1','42','-12','invalid','9999999','10000000','9007199254740991']
    expected=[oracle(x,app) for x in inputs]
    large=['10000000','8900123','7512345']
    results={k:{n:[] for n in ['check_ms','build_ms','cold_exec_ms','js_exec_ms']} for k in dirs}
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(9):
            for name in list(dirs)[::(-1)**i]:
                cli=['node',dirs[name]/'dist/cli/main.js']
                dest=Path(tmp)/name
                js=Path(str(dest)+'.mjs')
                rows=results[name]
                rows['check_ms'].append(timed([*cli,'check',source])[0])
                if i<3:
                    rows['build_ms'].append(timed([*cli,'build',source,'--native','-o',dest])[0])
                if i==0:
                    timed([*cli,'build',source,'-o',js])
                    for cmd in [[dest],['node',js]]:
                        for x,y in zip(inputs,expected):
                            assert timed(cmd,x.encode())[1].decode()==y
                x=large[i%len(large)]
                for label,cmd in [('cold_exec_ms',[dest]),('js_exec_ms',['node',js])]:
                    elapsed,actual=timed(cmd,x.encode())
                    assert actual.decode()==oracle(x,app)
                    rows[label].append(elapsed)
    return {'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
            'node':sp.check_output(['node','-v'],text=True).strip(),
            'rust':sp.check_output([os.environ.get('RUSTC','rustc'),'--version'],text=True).strip(),
            'inputs':inputs,'timed':large,'observations':results}
if __name__=='__main__':
    if not __debug__:raise SystemExit('Run with assertions enabled')
    report={}
    for app in ['meter','tiered','pairs','formula']:
        source=Path(__file__).with_name('formula.gen') if app=='formula' else root/'applications'/app/'main.gen'
        if len(sys.argv)==3:
            data=measure(Path(sys.argv[1]).resolve(),source,app)
            report[app]=data
        else:
            data=json.loads(Path(__file__).with_name('results.json').read_text())[app]
        assert data['source_sha256']==hashlib.sha256(source.read_bytes()).hexdigest()
        assert set(data['observations'])=={'0.5','0.6'}
        for version,rows in data['observations'].items():
            assert set(rows)=={'check_ms','build_ms','cold_exec_ms','js_exec_ms'}
            assert all(len(v)==(3 if k=='build_ms' else 9) and min(v)>0 for k,v in rows.items())
            print(app,version,median(rows),flush=True)
    if report:Path(sys.argv[2]).write_text(json.dumps(report,indent=2)+'\n')
