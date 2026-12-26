"""The work behind the hand-in commands of the test: hand27.py GROUP NAME, in the folder of the programs."""
import os,shutil,subprocess,sys,time
G="/tmp/w/frozen35/v20/genesis.py"; N=("regatta","gates","timeclock","soundlaw","fence","orient"); FOLDERS=("gates","fence"); g=sys.argv[1]; n=sys.argv[2] if len(sys.argv)==3 else ""
w=os.path.basename(os.getcwd()); P=f"/tmp/trial27/log/{g}.{w}."
main=lambda x: x+"/main.py" if x in FOLDERS else x+".py"
if n not in N or os.path.dirname(os.getcwd())!=f"/tmp/trial27/{g}" or not os.path.exists(main(n)): sys.exit("usage: hand NAME, in the folder that holds the programs")
def log(*a):
    with open(P+"events","a") as f: print(round(time.time(),1),*a,file=f)
def save(to):
    if n in FOLDERS: shutil.rmtree(to,ignore_errors=True); shutil.copytree(n,to,ignore=shutil.ignore_patterns("__pycache__"))
    else: shutil.copy(n+".py",to+".py")
if os.path.exists(".done"): sys.exit("All programs are handed in already.")
log("hand",n); save(f"{P}{n}")
if not os.path.exists(f"{P}{n}.first") and not os.path.exists(f"{P}{n}.first.py"): save(f"{P}{n}.first")
open(f".handed.{n}","w").close(); os.makedirs(".built",exist_ok=True)
if g=="n":
    c=[x for d in sorted(os.listdir(f"cases/{n}")) for x in("--case",f"cases/{n}/{d}")]
    r=subprocess.run([sys.executable,G,"build","--background","--check",*c,main(n),"-o",".built/"+n],capture_output=True,text=True)
    if r.returncode: log("start failed",repr(r.stderr[-500:])); sys.exit(r.stderr[-500:])
bad=0; rest=[x for x in N if not os.path.exists(f".handed.{x}")]
if g=="n":
    for x in N:
        if x in rest or rest and x==n: continue
        t=time.time(); r=subprocess.run([sys.executable,G,"wait",main(x),"-o",".built/"+x],capture_output=True,text=True)
        log("wait",x,round(time.time()-t,1),r.returncode,repr(r.stderr[:1500]))
        if r.returncode: bad=1; print(f"{x} does not build:\n{r.stderr.strip()[:1500]}\nCorrect this in {main(x) if x not in FOLDERS else x+'/'} and hand it in again.")
        else: print(f"{x} builds and matches Python.")
if rest: print(f"{n} is handed in. Still to do: {', '.join(rest)}."+(" Its build runs in the background; you get the result at the next hand-in." if g=="n" else "")); sys.exit(bad)
if bad: sys.exit(1)
open(".done","w").close(); log("done"); print("All programs are handed in. The work is finished.")
