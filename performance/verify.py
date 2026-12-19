"""Verify the saved source and workload identities and recreate benchmark tables."""
from pathlib import Path
import json,subprocess as sp,sys,hashlib,tarfile
from workloads.grade import sha

if not __debug__:raise SystemExit('Remove -O to run the validation checks')
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'study'))
sys.path.insert(0,str(root/'compute'))
from bench import submission,digest
from fixtures import inputs
from cases import all_cases

def confirm(row,xs,ys):
    assert row['status']=='passed' and row['passed']==row['cases']==len(xs)
    assert row['input_sha256']==sha(json.dumps(xs,ensure_ascii=False,separators=(',',':')))
    assert row['expected_sha256']==sha(json.dumps(ys))
def summarize(script):
    sp.run([sys.executable,'-B',root/script],check=True,stdout=sp.DEVNULL)

summarize('study/report.py')
print('Rebuilt the primary tables and verified the compiler freeze, prompts, sources, clock events and fixtures.')
evidence=json.loads((root/'study/mixed.json').read_text())
for name,small,large in all_cases():
    for w in 'ab':
        report=evidence[w+'-'+name]
        assert set(report)=={'js','native','wasm'}
        for mode,d in report.items():
            assert d['source']==digest(submission(w,'compact',name))
            if mode=='native':assert d['correct']
            else:
                confirm(d['small'],*small)
                for r in d['batches']:confirm(r,large[0]*8,large[1]*8)
summarize('study/mixed.py')
print('Verified the supplemental host comparison.')
history=json.loads((root/'compute/results.json').read_text())
for f,small,big in inputs:
    name=f.__name__
    answers=list(map(f,small))
    large=f(big)
    for mode in ('before','after','rust'):
        src=('rust/'+name+'.rs') if mode=='rust' else ('genesis/'+name+'.gen')
        row=history[name][mode]
        assert row['sha256']==digest(root/'compute'/src)
        confirm(row['small'],small,answers)
        for r in row['scale']:confirm(r,[big]*6,[large]*6)
summarize('compute/replay.py')
print('Verified both compiler versions and the Rust reference fixtures.')
cases=json.loads((root/'regression/cases.json').read_text())
results=json.loads((root/'regression.json').read_text())
assert len(cases)==27 and set(cases)==set(results)
for name,values in cases.items():
    xs,ys=zip(*values)
    confirm(results[name],list(xs),list(ys))
print('Verified',sum(map(len,cases.values())),'saved example results.')


print('Checking the 0.5 compiler, timings and post-pilot replay.',flush=True)
sp.run([sys.executable,'-B',root/'v05/report.py'],check=True)
# The new proof checker changes the working tree. Check the frozen final
# compiler against its original manifest before replaying its saved grades.
with tarfile.open(root/'v05/final.tgz') as archive:
    for line in (root/'v05/final.sha256').read_text().splitlines():
        expected,path=line.split('  ')
        assert hashlib.sha256(archive.extractfile(path).read()).hexdigest()==expected,path
        if path.startswith('performance/'):
            assert digest(root.parent/path)==expected,path
sp.run([sys.executable,'-B','-c',
    "import tuning; tuning.freeze(); tuning.verify(tuning.root/'tuned')"],
    cwd=root/'v05',check=True)
current=json.loads((root/'v05/regression.json').read_text())
assert set(current)==set(cases)
for name,values in cases.items():
    xs,ys=zip(*values)
    confirm(current[name],list(xs),list(ys))
print('Genesis 0.5 passed all',sum(map(len,cases.values())),'archived examples.')

print('Checking 0.6 source hashes and timing samples.',flush=True)
sp.run([sys.executable,'-B',root/'v06/bench.py'],check=True)
