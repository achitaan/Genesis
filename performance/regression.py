"""Regrade all 27 archived Genesis solutions directly against their original answers."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json,subprocess as sp,tempfile,sys
from baselines import build,runner
from workloads.grade import run
root=Path(__file__).resolve().parent
cases=json.loads((root/'regression/cases.json').read_text())
def grade(key):
    src=root/'regression'/key/'solution.gen'
    with tempfile.TemporaryDirectory() as td:
        d=Path(td)
        rs=d/'program.rs'
        p=sp.run(['node',root/'emit.mjs',src,rs],capture_output=True,text=True)
        if p.returncode: return {'status':'front_error','error':p.stderr[:1000]}
        try: cmd=build('rust',rs,d)
        except ValueError as e: return {'status':'build_error','error':str(e)}
        xs,ys=zip(*cases[key])
        return run(rs,list(xs),list(ys),5,runner('rust',cmd,d))
with ThreadPoolExecutor(max_workers=3) as pool:
    rows=dict(zip(cases,pool.map(grade,cases)))
for task,row in rows.items():
    if row['status']!='passed':print(task,row)
print('Passed',sum(row.get('passed',0) for row in rows.values()),'of',sum(map(len,cases.values())))
Path(sys.argv[1]).write_text(json.dumps(rows,indent=2)+'\n')
if not all(r['status']=='passed' for r in rows.values()):sys.exit(1)
