"""Secondary check for the complete Node host with and without embedded WebAssembly."""
from pathlib import Path
import tempfile,subprocess as sp,time,sys,json,statistics,csv
from bench import perf,root,submission,digest
from cases import all_cases
from workloads.grade import run
cli=perf.parent/'dist/cli/main.js'
def measure():
    data={}
    for idx,(name,small,(large,answers)) in enumerate(all_cases()):
        for wave in 'ab':
            key=wave+'-'+name
            reports=data[key]={}
            with tempfile.TemporaryDirectory() as tmp:
                programs={}
                folder=Path(tmp)
                cache=folder/'cache'
                origin=submission(wave,'compact',name)
                for mode in ['native','js','wasm']:
                    dest=folder/('native' if mode=='native' else mode+'.mjs')
                    flags={'native':['--native'],'js':[],'wasm':['--wasm','solve']}[mode]
                    r=reports[mode]={'source':digest(origin),'repeat_ms':[]}
                    for rep in range(1 if mode=='js' else 4):
                        args=['node',cli,'build',origin,'--json','-o',dest,*flags]
                        if mode!='js':args+=['--cache',cache]
                        t=time.perf_counter()
                        out=sp.run(args,text=True,capture_output=True,timeout=30)
                        elapsed=round((time.perf_counter()-t)*1000,3)
                        resp=json.loads(out.stdout)
                        assert resp['ok'],resp
                        if mode!='js':assert resp['cache']==('hit' if rep else 'miss'),resp
                        if rep:r['repeat_ms'].append(elapsed)
                        else:r['build_ms']=elapsed
                    r['file_bytes']=dest.stat().st_size
                    if mode=='native':
                        out=sp.run([dest],input=large[0],text=True,capture_output=True,timeout=5,check=True)
                        assert out.stdout==answers[0]
                        r['correct']=True
                        continue
                    programs[mode]=dest
                    r['small']=run(dest,*small,5)
                    r['batches']=[]
                for j in range(5):
                    order=['js','wasm'][::1 if (j+idx+ord(wave))%2==0 else -1]
                    for mode in order:
                        reports[mode]['batches'].append(run(programs[mode],large*8,answers*8,10))
                print(key,'complete',flush=True)
    return data
def summarize(file):
    rows=[]
    data=json.loads(file.read_text())
    for wave in 'ab':
        for mode in ['native','js','wasm']:
            entries=[v[mode] for name,v in data.items() if name.startswith(wave+'-')]
            assert len(entries)==4
            report=dict(wave=wave,mode=mode,build_ms=round(sum(r['build_ms'] for r in entries),3),
                    cache_hit_ms='' if mode=='js' else round(sum(statistics.median(r['repeat_ms']) for r in entries),3))
            if mode=='native':assert all(d['correct'] for d in entries)
            else:
                for d in entries:
                    assert d['small']['passed']==101 and len(d['batches'])==5
                    assert all(r['passed']==r['cases']==8 and r['status']=='passed' for r in d['batches'])
            for k in ('solve_ms','wall_ms'):
                report[k]='' if mode=='native' else round(sum(statistics.median(r[k] for r in d['batches'])/8 for d in entries),3)
            rows.append(report)
    with file.with_suffix('.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]))
        w.writeheader();w.writerows(rows)
    print(file.with_suffix('.csv').read_text())
if __name__=='__main__':
    path=Path(sys.argv[1]) if len(sys.argv)>1 else root/'mixed.json'
    if len(sys.argv)>1:path.write_text(json.dumps(measure(),indent=2)+'\n')
    summarize(path)

