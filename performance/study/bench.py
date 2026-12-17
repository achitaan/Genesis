"""Compile submitted programs, grade all outputs and rotate the order of large runs."""
from pathlib import Path
import tempfile,subprocess as sp,time,sys,json,hashlib
from plan import root,ext,tasks
from cases import all_cases
perf=root.parent
sys.path.insert(0,str(perf))
from baselines import build,runner
from workloads.grade import run,execute_node
modes=['compact','classic','rust','cpp','typescript','python','compact-js','classic-js']
def submission(wave,mode,name):
    language=mode.split('-')[0]
    return perf/'submissions'/wave/language/(name+'.'+ext[language])
def digest(file):return hashlib.sha256(file.read_bytes()).hexdigest()
def prepare(src,d,mode):
    js=mode.endswith('-js')
    if src.suffix=='.gen':
        path=d/('program.mjs' if js else 'program.rs')
        p=sp.run(['node',perf/'emit.mjs',src,path,'js' if js else 'library'],capture_output=True,timeout=30)
        if p.returncode:raise ValueError(p.stderr.decode()[:1600])
        if js:return path,execute_node
        lang='rust'
    else:path,lang=src,mode
    return path,runner(lang,build(lang,path,d),d)
def benchmark(dest):
    dest.mkdir(parents=True,exist_ok=False)
    for idx,(name,small,large) in enumerate(all_cases()):
        for wave in 'ab':
            with tempfile.TemporaryDirectory() as td:
                entries,programs={},{}
                start=(idx+ord(wave))%len(modes)
                order=modes[start:]+modes[:start]
                for mode in order:
                    src=submission(wave,mode,name)
                    d=Path(td)/mode
                    d.mkdir()
                    row=entries[mode]={'source':digest(src),'scale':[]}
                    t=time.perf_counter()
                    try:programs[mode]=prepare(src,d,mode)
                    except (ValueError,sp.TimeoutExpired) as err:row['error']=str(err)
                    row['build_ms']=round((time.perf_counter()-t)*1000,3)
                for mode,(path,execute) in programs.items():
                    entries[mode]['small']=run(path,*small,5,execute)
                for k in range(7):
                    shift=(3*k)%len(order)
                    for mode in order[shift:]+order[:shift]:
                        if mode not in programs:continue
                        path,execute=programs[mode]
                        entries[mode]['scale'].append(run(path,*large,5,execute))
                (dest/f'{wave}-{name}.json').write_text(json.dumps(entries,indent=2)+'\n')
                for mode,d in entries.items():
                    ok=sum(x['status']=='passed' for x in d['scale'])
                    print(wave,name,mode,d.get('small',{}).get('passed','build failure'),ok,flush=True)
if __name__=='__main__':benchmark(Path(sys.argv[1]))

