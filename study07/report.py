"""Recompute the observations from the saved artifacts."""
import json,statistics,hashlib
from pathlib import Path
root=Path(__file__).resolve().parent
if not __debug__:raise SystemExit('enable assertions')
for lang,trial in json.loads((root/'generation.json').read_text()).items():
    assert len(trial['end_ns'])==5 and trial['sha256'].keys()==trial['end_ns'].keys()
    for f,expected in trial['sha256'].items():
        assert hashlib.sha256((root/lang/f).read_bytes()).hexdigest()==expected
    assert (max(trial['end_ns'].values())-trial['start_ns'])/1e9==trial['seconds']
    print(lang,trial['seconds'])
for f in ['measurements','optimized','release','confirmation']:
    data=json.loads((root/(f+'.json')).read_text())
    assert set(data)=={'order','net','travel','balance','groups'}
    scores=[]
    for name,rows in data.items():
        assert set(rows)=={'genesis','rust'} and all(len(r)==12 and min(r)>0 for r in rows.values())
        medians=[statistics.median(rows[k]) for k in ('genesis','rust')]
        if f=='confirmation':print(name,*medians)
        scores.append(medians)
    g,r=map(sum,zip(*scores))
    print(f,g,r,round((1-g/r)*100,2),'percent less time')
