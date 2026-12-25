"""The work behind the hand-in commands of the test: hand23.py GROUP NAME, in the folder of the programs."""
import os,shutil,subprocess,sys,time
G="/tmp/w/frozen30/v20/genesis.py"; N=("render","relnotes","logwatch","locales"); g=sys.argv[1]; n=sys.argv[2] if len(sys.argv)==3 else ""
w=os.path.basename(os.getcwd()); P=f"/tmp/trial24/log/{g}.{w}."
if n not in N or os.path.dirname(os.getcwd())!=f"/tmp/trial24/{g}" or not os.path.exists(n+".py"): sys.exit("usage: hand NAME, in the folder of the programs")
def log(*a):
    with open(P+"events","a") as f: print(round(time.time(),1),*a,file=f)
if os.path.exists(".done"): sys.exit("All programs are handed in already.")
log("hand",n); shutil.copy(n+".py",f"{P}{n}.py")
if not os.path.exists(f"{P}{n}.first.py"): shutil.copy(n+".py",f"{P}{n}.first.py")
open(f".handed.{n}","w").close()
if g=="n":
    c=[x for d in sorted(os.listdir(f"cases/{n}")) for x in("--case",f"cases/{n}/{d}")]
    r=subprocess.run([sys.executable,G,"build","--background","--check",*c,n+".py","-o",n],capture_output=True,text=True)
    if r.returncode: log("start failed",repr(r.stderr[-500:])); sys.exit(r.stderr[-500:])
bad=0; rest=[x for x in N if not os.path.exists(f".handed.{x}")]
if g=="n":
    for x in N:
        if x in rest or rest and x==n: continue
        t=time.time(); r=subprocess.run([sys.executable,G,"wait",x+".py","-o",x],capture_output=True,text=True)
        log("wait",x,round(time.time()-t,1),r.returncode,repr(r.stderr[:1500]))
        if r.returncode: bad=1; print(f"{x} does not build:\n{r.stderr.strip()[:1500]}\nCorrect this in {x}.py and hand it in again.")
        else: print(f"{x} builds and matches Python.")
if rest: print(f"{n} is handed in. Still to do: {', '.join(rest)}."+(" Its build runs in the background; you get the result at the next hand-in." if g=="n" else "")); sys.exit(bad)
if bad: sys.exit(1)
open(".done","w").close(); log("done"); print("All programs are handed in. The work is finished.")
