"""Check the same three numeric kernels before and after the new loop pass."""
from fixtures import root,inputs
from pathlib import Path
from baselines import build,runner
from workloads.grade import run
import sys,subprocess as sp,tempfile,tarfile,json,statistics,hashlib,csv,time

def compare(folder):
    reports={}
    for idx,(oracle,small,big) in enumerate(inputs):
        name=oracle.__name__
        expected=list(map(oracle,small))
        answer=oracle(big)
        reports[name]={}
        with tempfile.TemporaryDirectory() as tmp:
            order=['before','after','rust']
            programs={}
            for mode in order[idx:]+order[:idx]:
                d=Path(tmp)/mode
                d.mkdir()
                src=root/'rust'/(name+'.rs') if mode=='rust' else root/'genesis'/(name+'.gen')
                t=time.perf_counter()
                if mode=='rust':path=src
                else:
                    path=d/'program.rs'
                    emit=(folder/'performance' if mode=='before' else root.parent)/'emit.mjs'
                    sp.run(['node',emit,src,path],check=True)
                run_exe=runner('rust',build('rust',path,d),d)
                programs[mode]=(path,run_exe)
                reports[name][mode]=dict(build_ms=round((time.perf_counter()-t)*1000,3),
                    sha256=hashlib.sha256(src.read_bytes()).hexdigest(),
                    small=run(path,small,expected,5,run_exe),scale=[])
            for j in range(12):
                offset=(idx+j)%len(order)
                for mode in order[offset:]+order[:offset]:
                    path,run_exe=programs[mode]
                    r=run(path,[big]*6,[answer]*6,10,run_exe)
                    reports[name][mode]['scale'].append(r)
    return reports

def summarize(path):
    data=json.loads(path.read_text())
    rows=[]
    for name,report in data.items():
        row={'task':name}
        for mode,d in report.items():
            assert d['small']['passed']==30 and len(d['scale'])==12
            assert all(r['passed']==6 and r['status']=='passed' for r in d['scale'])
            for k in ('solve_ms','wall_ms'):
                row[mode+'_'+k]=round(statistics.median(r[k] for r in d['scale'])/6,4)
        rows.append(row)
    rows.append(dict(task='total',**{k:round(sum(r[k] for r in rows),4) for k in rows[0] if k!='task'}))
    with path.with_suffix('.csv').open('w',newline='') as fh:
        writer=csv.DictWriter(fh,list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(path.with_suffix('.csv').read_text())

if __name__=='__main__':
    path=Path(sys.argv[1]) if len(sys.argv)>1 else root/'results.json'
    if len(sys.argv)>1:
        with tempfile.TemporaryDirectory() as td:
            with tarfile.open(root/'genesis-03.tgz') as t:t.extractall(td,filter='data')
            path.write_text(json.dumps(compare(Path(td)),indent=2)+'\n')
    summarize(path)
