"""Recheck identities, recompute counts and times, and build comparable summaries."""
import json,csv,statistics,sys,hashlib
from pathlib import Path
from bench import perf,root,submission,modes,digest
from plan import tasks,ext,prompt
from cases import all_cases
from workloads.grade import sha

if not __debug__:raise SystemExit('Use Python without -O')
dest=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else root/'results'
def save(name,rows):
    with (dest.parent/(name+'.csv')).open('w',newline='') as f:
        table=csv.DictWriter(f,list(rows[0]))
        table.writeheader();table.writerows(rows)
def med(xs):return round(statistics.median(xs),4) if xs else ''
def validate(r,case):
    ins,ys=case
    assert r['cases']==len(ins) and r['timeout_s']==5
    assert r['input_sha256']==sha(json.dumps(ins,ensure_ascii=False,separators=(',',':')))
    assert r['expected_sha256']==sha(json.dumps(ys))
    return r['passed']==len(ins) and r['status']=='passed'
# The working tree now holds a newer compiler. Check the exact archived
# version used in this study, without extracting files onto the host.
import tarfile
with tarfile.open(perf/'genesis-04.tgz') as archive:
    for line in (perf/'compiler.sha256').read_text().splitlines():
        expected,name=line.split('  ')
        assert hashlib.sha256(archive.extractfile(name).read()).hexdigest()==expected,name
for path in [root/'inputs.sha256']:
    for line in path.read_text().splitlines():
        expected,name=line.split('  ')
        assert digest(perf.parent/name)==expected,name
series=[]
for name,small,large in all_cases():
    for wave in 'ab':
        entries=json.loads((dest/f'{wave}-{name}.json').read_text())
        assert set(entries)==set(modes)
        for mode,d in entries.items():
            assert d['source']==digest(submission(wave,mode,name))
            built='error' not in d
            if built:assert len(d['scale'])==7
            passed=built and validate(d['small'],small)
            large_n=sum(validate(r,large) for r in d['scale'])
            ok=passed and large_n==7
            series.append(dict(wave=wave,task=name,mode=mode,ok=int(ok),small=d.get('small',{}).get('passed',0),
                large=large_n,build_ms=d['build_ms'],**{key:med([r[key] for r in d['scale']]) if ok else ''
                for key in ['wall_ms','solve_ms']}))
save('programs',series)
lengths={(r['wave'],r['language']):r for r in csv.DictReader((root/'tokens.csv').open())}
sessions=[]
for w in 'ab':
    events=[json.loads(line) for line in (root/(w+'.jsonl')).read_text().splitlines()]
    for mode in modes:
        lang=mode.split('-')[0]
        assert (perf/'submissions'/w/lang/'PROMPT.md').read_text()==prompt(lang)
        trace=[e for e in events if e['lang']==lang]
        assert {e['file'] for e in trace if e['action']=='save'}=={n+'.'+ext[lang] for n in tasks}
        elapsed=round((max(e['ns'] for e in trace if e['action']=='save')-min(e['ns'] for e in trace if e['action']=='read'))/1e9,6)
        data=[x for x in series if x['wave']==w and x['mode']==mode]
        assert len(data)==4
        passed=sum(x['ok'] for x in data)
        count=lengths[w,lang]
        sessions.append(dict(wave=w,mode=mode,passed=passed,write_s=elapsed,source_tokens=int(count['source_tokens']),
            brief_tokens=int(count['brief_tokens']),**{k:round(sum(x[k] for x in data),4) if passed==4 or k=='build_ms' else ''
                for k in ['build_ms','wall_ms','solve_ms']}))
save('sessions',sessions)
summary=[]
for mode in modes:
    rows=[x for x in sessions if x['mode']==mode]
    summary.append(dict(mode=mode,solved=sum(r['passed'] for r in rows),**{key:
        med([r[key] for r in rows]) if all(r[key]!='' for r in rows) else '' for key in list(rows[0])[3:]}))
save('summary',summary)
print((dest.parent/'summary.csv').read_text())
print('Checks',sum(r['small'] for r in series),'small,',sum(r['large'] for r in series),'scale.')
print('Unique agent-authored programs passing:',sum(r['ok'] for r in series if not r['mode'].endswith('-js')),'/48')
for task in tasks:
    print(task,*[(m,med([x['wall_ms'] for x in series if x['mode']==m and x['task']==task and x['ok']])) for m in ['compact','classic','rust','cpp']])

