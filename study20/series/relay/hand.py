#!/usr/bin/env python3
# hand NAME, in the folder of the programs: hand in the finished change of one program.
import glob,os,shutil,subprocess,sys,time
G="/tmp/w/frozen28/v20/genesis.py"; N=("library","rules"); n=sys.argv[1] if len(sys.argv)==2 else ""
d=os.getcwd().split("/")
if n not in N or d[:3]!=["","tmp","trial22"] or len(d)!=6 or not os.path.exists(n+".py"): sys.exit("usage: hand library, or hand rules, in the folder of the programs")
g,c,k=d[3:]; P=f"/tmp/trial22/log/{g}.{c}."
def log(*a):
    with open(P+k+".events","a") as f: print(round(time.time(),1),*a,file=f)
if os.path.exists(".done"): sys.exit("Both programs are handed in already.")
if g=="n" and not os.path.exists(f"{n}.{k}.in"): sys.exit(f"First put the example input of this request in {n}.{k}.in")
log("hand",n); shutil.copy(n+".py",f"{P}{n}.{k}.py")
if not os.path.exists(f"{P}{n}.{k}.first.py"): shutil.copy(n+".py",f"{P}{n}.{k}.first.py")
open(f".handed.{n}","w").close()
if g=="n":
    s=[x for f in sorted(glob.glob(n+".[0-9].in")) for x in("--sample",f)]
    subprocess.run([sys.executable,G,"build","--background","--check",*s,n+".py","-o",n],capture_output=True)
rest=[x for x in N if not os.path.exists(f".handed.{x}")]
if rest: sys.exit(print(f"{n} is handed in. Still to do: {rest[0]}."+(" The build runs in the background; you get its result when you hand in "+rest[0]+"." if g=="n" else "")))
bad=0
if g=="n":
    for x in N:
        t=time.time(); r=subprocess.run([sys.executable,G,"wait",x+".py","-o",x],capture_output=True,text=True)
        log("wait",x,round(time.time()-t,1),r.returncode,repr(r.stderr[:1200]))
        if r.returncode: bad=1; print(f"{x} does not build:\n{r.stderr.strip()[:1500]}\nCorrect this in {x}.py and run `hand {x}` again.")
        else: print(f"{x} builds and matches Python.")
if bad: sys.exit(1)
open(".done","w").write(str(time.time())); log("done"); print("Both programs are handed in. The work is finished.")
