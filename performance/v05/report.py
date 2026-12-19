"""Check the frozen inputs, oracle hashes, source identities and clock records."""
import json, csv, sys
from collections import defaultdict
from statistics import median
from measure import digest, freeze, root, trials, Path
from plan import tasks, ext, prompt
from workloads.grade import sha

if not __debug__:
    raise SystemExit('Enable assertions before checking evidence')
dest=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else root/'results'
freeze()
def save(name,rows):
    with (dest/(name+'.csv')).open('w',newline='') as f:
        writer=csv.DictWriter(f,rows[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)

def check(row,fixture):
    xs,ys=fixture
    assert row['timeout_s']==5 and len(xs)==row['cases']
    assert row['input_sha256']==sha(json.dumps(xs,ensure_ascii=False,separators=(',',':')))
    assert row['expected_sha256']==sha(json.dumps(ys))
    assert 0<=row['passed']<=len(xs)
    if row['status']!='passed':
        assert row['passed']<len(xs)
        return False
    assert row['passed']==len(xs) and not row['examples']
    assert 0<=row['solve_ms']<=row['wall_ms']+0.02
    return True

counts={(x['wave'],x['language']):x for x in csv.DictReader((root/'tokens.csv').open())}
clocks={}
for w in 'abc':
    events=[json.loads(line) for line in (root/(w+'.jsonl')).read_text().splitlines()]
    assert [e['ns'] for e in events]==sorted(e['ns'] for e in events)
    for lang,suffix in ext.items():
        folder=root/'submissions'/w/lang
        assert (folder/'PROMPT.md').read_text()==prompt(lang)
        trace=[e for e in events if e['lang']==lang]
        assert trace[0]['action']=='read' and trace[0]['file']=='PROMPT.md'
        assert len(trace)==1+len(tasks)
        names={t+'.'+suffix for t in tasks}
        assert {e['file'] for e in trace if e['action']=='save'}==names
        assert sum((folder/f).stat().st_size for f in names)==int(counts[w,lang]['bytes'])
        seconds=(trace[-1]['ns']-trace[0]['ns'])/1e9
        assert 0<seconds<900
        clocks[w,lang]=round(seconds,5)

rows=[]
sessions=defaultdict(list)
metrics=['wall_ms','solve_ms']
for suite,task,w,files,small,big in trials():
    data=json.loads((dest/f'{suite}-{task}-{w}.json').read_text())
    assert data.keys()==files.keys()
    for lang,source in files.items():
        r=data[lang]
        assert r['source']==digest(source)
        ok=False
        if 'error' not in r:
            assert len(r['scale'])==7
            small_ok=check(r['small'],small)
            large_ok=[check(x,big) for x in r['scale']]
            ok=small_ok and all(large_ok)
        else:
            assert not r['scale']
        row=dict(suite=suite,task=task,wave=w,language=lang,passed=int(ok),
            small=r.get('small',{}).get('passed',0),large=sum(a['status']=='passed' for a in r['scale']),
            build_ms=r['build_ms'],**{k:median(a[k] for a in r['scale']) if ok else '' for k in metrics})
        rows.append(row)
        sessions[suite,w,lang].append(row)
save('programs',rows)
summary=[]
for (suite,w,lang),group in sessions.items():
    new=suite=='new' and lang!='node'
    item=counts[w,lang] if new else {}
    summary.append(dict(suite=suite,wave=w,language=lang,passed=sum(x['passed'] for x in group),
        writing_s=clocks[w,lang] if new else '',source_tokens=int(item['source_tokens']) if new else '',
        brief_tokens=int(item['brief_tokens']) if new else '',
        **{k:round(sum(r[k] for r in group),4) if all(r[k]!='' for r in group) else '' for k in ['build_ms']+metrics}))
save('sessions',summary)
def med(group,k):
    return round(median(e[k] for e in group),4) if all(e[k]!='' for e in group) else ''
totals=[]
for suite in ['new','legacy']:
    langs=list(ext)+['node'] if suite=='new' else ['genesis','v04','rust']
    for lang in langs:
        group=[r for r in summary if r['suite']==suite and r['language']==lang]
        totals.append(dict(suite=suite,language=lang,passed=sum(x['passed'] for x in group),
            **{k:med(group,k) for k in list(group[0])[4:]}))
    # Secondary comparison includes only tasks passed in every wave by both.
    pair=[r for r in rows if r['suite']==suite and r['language'] in ('genesis','rust')]
    shared=sorted({r['task'] for r in pair}-{r['task'] for r in pair if not r['passed']})
    print(suite,'shared correct tasks',shared)
    for lang in ['genesis','rust']:
        waves=sorted({r['wave'] for r in pair})
        group=[{k:sum(r[k] for r in pair if r['task'] in shared and r['wave']==w and r['language']==lang)
                for k in metrics} for w in waves]
        print(lang,{k:med(group,k) for k in metrics})
save('summary',totals)
print((dest/'summary.csv').read_text())
print(sum(r['small'] for r in rows),'small checks and',sum(r['large'] for r in rows),'large runs passed')
