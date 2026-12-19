"""Post-pilot engineering replay. Keep the primary study intact."""
import tempfile, json, csv, time, sys
from statistics import median
from measure import digest, root, freeze, perf, unpack, prepare, run, Path, new_cases
from workloads.grade import sha
modes=['pilot','final','rust']

def sources(w,name):
    folder=root/'submissions'/w
    gen=folder/'genesis'/(name+'.gen')
    rs=(folder/'rust'/(name+'.rs')).read_text()
    if name=='latency':
        # For n==2 the requested ranks are not sorted. Reuse the extrema
        # already collected, preserving all other code and the large path.
        anchor='    let [a, b, c, d] = values;'
        assert rs.count(anchor)==1
        rs=rs.replace(anchor,'    if n == 2 { values[2] = values[0]; }\n'+anchor)
    return dict(pilot=gen.read_text(),final=gen.read_text(),rust=rs)

def replay(dest):
    dest.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory() as temp:
        pilot=unpack(Path(temp)/'pilot',root/'pilot.tgz')
        for i,(name,small,big) in enumerate(new_cases()):
            for j,w in enumerate('abc'):
                table,programs={},{}
                with tempfile.TemporaryDirectory() as tmp:
                    order=modes[(i+j)%3:]+modes[:(i+j)%3]
                    for mode in order:
                        src=Path(tmp)/(mode+('.rs' if mode=='rust' else '.gen'))
                        src.write_text(sources(w,name)[mode])
                        d=Path(tmp)/mode
                        d.mkdir()
                        t=time.perf_counter()
                        programs[mode]=prepare(mode,src,d,pilot if mode=='pilot' else perf/'emit.mjs')
                        table[mode]=dict(source=digest(src),build_ms=round((time.perf_counter()-t)*1000,3),scale=[])
                    for mode,(path,execute) in programs.items():
                        table[mode]['small']=run(path,*small,5,execute)
                    for n in range(12):
                        for mode in order[n%3:]+order[:n%3]:
                            path,execute=programs[mode]
                            table[mode]['scale'].append(run(path,*big,5,execute))
                    (dest/f'{name}-{w}.json').write_text(json.dumps(table,indent=2)+'\n')
                    print(name,w,[median(r['solve_ms'] for r in table[m]['scale']) for m in modes],flush=True)

def verify(dest):
    rows=[]
    for name,small,big in new_cases():
        for w in 'abc':
            table=json.loads((dest/f'{name}-{w}.json').read_text())
            assert set(table)==set(modes)
            for m,src in sources(w,name).items():
                item=table[m]
                assert item['source']==sha(src) and len(item['scale'])==12
                for r,(xs,ys) in [(item['small'],small)]+[(a,big) for a in item['scale']]:
                    assert r['status']=='passed' and r['passed']==r['cases']==len(xs)
                    assert r['input_sha256']==sha(json.dumps(xs,separators=(',',':')))
                    assert r['expected_sha256']==sha(json.dumps(ys))
                    assert 0<=r['solve_ms']<=r['wall_ms']+0.02
                rows.append(dict(task=name,wave=w,mode=m,build_ms=item['build_ms'],**{
                    k:round(median(r[k] for r in item['scale']),4) for k in ['wall_ms','solve_ms']}))
    with (dest/'summary.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,rows[0],lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    for m in modes:
        for key in ['wall_ms','solve_ms','build_ms']:
            waves=[round(sum(r[key] for r in rows if r['mode']==m and r['wave']==w),4) for w in 'abc']
            print(m,key,waves,median(waves))
if __name__=='__main__':
    if not __debug__:raise SystemExit('Run with assertions enabled')
    freeze()
    for line in (root/'final.sha256').read_text().splitlines():
        expected,path=line.split('  ')
        assert digest(perf.parent/path)==expected,path
    dest=Path(sys.argv[1]) if len(sys.argv)>1 else root/'tuned'
    if len(sys.argv)>1:replay(dest)
    verify(dest)
