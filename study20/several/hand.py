"""The work behind the hand-in commands of the test: hand25.py GROUP NAME, in the folder of the programs."""
import os,shutil,subprocess,sys,time
G="/tmp/w/frozen32/v20/genesis.py"; N=("kitchen","migrate","tracker","sheet"); g=sys.argv[1]; n=sys.argv[2] if len(sys.argv)==3 else ""
w=os.path.basename(os.getcwd()); P=f"/tmp/trial25/log/{g}.{w}."
if n not in N or os.path.dirname(os.getcwd())!=f"/tmp/trial25/{g}" or not os.path.exists(n+"/main.py"): sys.exit("usage: hand NAME, in the folder that holds the folders of the programs")
def log(*a):
    with open(P+"events","a") as f: print(round(time.time(),1),*a,file=f)
def save(to): shutil.rmtree(to,ignore_errors=True); shutil.copytree(n,to,ignore=shutil.ignore_patterns("__pycache__"))
if os.path.exists(".done"): sys.exit("All programs are handed in already.")
log("hand",n); save(f"{P}{n}")
if not os.path.exists(f"{P}{n}.first"): save(f"{P}{n}.first")
open(f".handed.{n}","w").close(); os.makedirs(".built",exist_ok=True)
if g=="n":
    c=[x for d in sorted(os.listdir(f"cases/{n}")) for x in("--case",f"cases/{n}/{d}")]
    r=subprocess.run([sys.executable,G,"build","--background","--check",*c,n+"/main.py","-o",".built/"+n],capture_output=True,text=True)
    if r.returncode: log("start failed",repr(r.stderr[-500:])); sys.exit(r.stderr[-500:])
bad=0; rest=[x for x in N if not os.path.exists(f".handed.{x}")]
if g=="n":
    for x in N:
        if x in rest or rest and x==n: continue
        t=time.time(); r=subprocess.run([sys.executable,G,"wait",x+"/main.py","-o",".built/"+x],capture_output=True,text=True)
        log("wait",x,round(time.time()-t,1),r.returncode,repr(r.stderr[:1500]))
        if r.returncode: bad=1; print(f"{x} does not build:\n{r.stderr.strip()[:1500]}\nCorrect this in {x}/ and hand it in again.")
        else: print(f"{x} builds and matches Python.")
if rest: print(f"{n} is handed in. Still to do: {', '.join(rest)}."+(" Its build runs in the background; you get the result at the next hand-in." if g=="n" else "")); sys.exit(bad)
if bad: sys.exit(1)
open(".done","w").close(); log("done"); print("All programs are handed in. The work is finished.")
