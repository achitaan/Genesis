"""Fresh submissions and an unchanged-source replay. Run trusted code only."""
import sys, time, json, tempfile, tarfile, hashlib, platform, subprocess as sp
from pathlib import Path
from fixtures import new_cases
from plan import root,ext
perf=root.parent
sys.path.insert(0,str(perf))
from study.cases import all_cases
from baselines import runner,build
from workloads.grade import run, execute_node

def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()

def freeze():
    # The timed candidate and the final tuned backend are both retained.
    with tarfile.open(root/'pilot.tgz') as archive:
        for manifest in [root/'freeze.sha256',perf/'study/inputs.sha256']:
            for line in manifest.read_text().splitlines():
                expected,path=line.split('  ')
                actual=(digest(perf.parent/path) if path.startswith('performance/') else
                        hashlib.sha256(archive.extractfile(path).read()).hexdigest())
                if actual!=expected:raise ValueError('Changed input '+path)

def unpack(folder,archive):
    folder.mkdir()
    with tarfile.open(archive) as t:t.extractall(folder,filter='data')
    (folder/'performance').mkdir()
    emit=folder/'performance/emit.mjs'
    emit.write_bytes((perf/'emit.mjs').read_bytes())
    (folder/'package.json').write_text('{"type":"module"}')
    return emit

def trials():
    for task,small,big in new_cases():
        for w in 'abc':
            files={k:root/'submissions'/w/k/(task+'.'+v) for k,v in ext.items()}
            yield 'new',task,w,dict(files,node=files['genesis']),small,big
    for task,small,big in all_cases():
        for w in 'ab':
            folder=perf/'submissions'/w
            gen=folder/'compact'/(task+'.gen')
            yield 'legacy',task,w,{'genesis':gen,'v04':gen,'rust':folder/'rust'/(task+'.rs')},small,big

def prepare(mode,src,d,emit):
    if src.suffix=='.gen':
        path=d/('program.mjs' if mode=='node' else 'program.rs')
        proc=sp.run(['node',emit,src,path,'js' if mode=='node' else 'library'],capture_output=True,timeout=30)
        if proc.returncode:raise ValueError(proc.stderr.decode()[:1600])
        if mode=='node':return path,execute_node
        src=path
        mode='rust'
    return src,runner(mode,build(mode,src,d),d)

def measure(dest):
    freeze()
    dest.mkdir(parents=True,exist_ok=False)
    env={'host':platform.platform(),'python':platform.python_version()}
    for tool in ['rustc','g++','node',perf.parent/'node_modules/.bin/tsc']:
        env[Path(tool).name]=sp.check_output([tool,'--version'],text=True).splitlines()[0]
    (dest/'environment.json').write_text(json.dumps(env,indent=2)+'\n')
    with tempfile.TemporaryDirectory() as td:
        old=Path(td)/'old'
        before=unpack(old,perf/'genesis-04.tgz')
        pilot=unpack(Path(td)/'pilot',root/'pilot.tgz')
        for line in (perf/'compiler.sha256').read_text().splitlines():
            expected,path=line.split('  ')
            if digest(old/path)!=expected:raise ValueError(path)
        for index,(suite,task,w,files,small,big) in enumerate(trials()):
            with tempfile.TemporaryDirectory() as d:
                entries,programs={},{}
                order=list(files)
                start=index%len(order)
                order=order[start:]+order[:start]
                for mode in order:
                    directory=Path(d)/mode
                    directory.mkdir()
                    row=entries[mode]={'source':digest(files[mode]),'scale':[]}
                    start=time.perf_counter()
                    try:programs[mode]=prepare(mode,files[mode],directory,before if mode=='v04' else pilot)
                    except (ValueError,sp.TimeoutExpired) as e:row['error']=str(e)
                    row['build_ms']=round((time.perf_counter()-start)*1000,3)
                for key,(path,execute) in programs.items():
                    entries[key]['small']=run(path,*small,5,execute)
                for i in range(7):
                    shift=i%len(order)
                    for key in order[shift:]+order[:shift]:
                        if key in programs:
                            path,execute=programs[key]
                            entries[key]['scale'].append(run(path,*big,5,execute))
                (dest/f'{suite}-{task}-{w}.json').write_text(json.dumps(entries,indent=2)+'\n')
                print(suite,task,w,{k:(v.get('small',{}).get('passed'),sum(r['status']=='passed' for r in v['scale'])) for k,v in entries.items()},flush=True)
if __name__=='__main__':measure(Path(sys.argv[1]))
