"""The work behind the hand-in commands: next26.py GROUP NAME, in the folder of the programs."""
import glob,hashlib,os,shutil,subprocess,sys,time
G="/tmp/w/frozen33/v20/genesis.py"; T="/tmp/tasks26"; L="/tmp/trial26/log"
g=sys.argv[1]; n=sys.argv[2] if len(sys.argv)==3 else ""; d=os.getcwd(); w=os.path.basename(d)
if n not in("tracker","migrate") or not os.path.exists(n+"/main.py") or os.path.dirname(d)!="/tmp/trial26/"+g: sys.exit("usage: ../next tracker, or ../next migrate, in the folder that holds the folders of the programs")
P=f"{L}/{g}.{w}.{n}"; k=len(glob.glob(n+".change*.txt")); fixing=P+".fixing"; t0=time.time()
def log(*a):
    with open(P+".events","a") as f: print(round(time.time(),1),k,*a,file=f)
def save(to): shutil.rmtree(to,ignore_errors=True); shutil.copytree(n,to,ignore=shutil.ignore_patterns("__pycache__"))
def key():
    h=hashlib.sha256()
    for root in (n,f"cases/{n}"):
        for r,ds,fs in sorted(os.walk(root)):
            if "__pycache__" in r: continue
            for f in sorted(fs): h.update(os.path.join(r,f).encode()+b"\0"+open(os.path.join(r,f),"rb").read()+b"\0")
    return h.hexdigest()
def wait(*opt):
    s=time.time(); r=subprocess.run([sys.executable,G,"wait",n+"/main.py","-o",".built/"+n,*opt],capture_output=True,text=True)
    log("wait",*(opt or ["all"]),round(time.time()-s,1),r.returncode,repr(r.stderr[:1200])); return r.returncode,r.stderr.strip()[:1500]
def refuse(said,which):
    open(fixing,"w").close()
    sys.exit(f"{which} does not build:\n{said}\nCorrect this in {n}/ as it is now, then run the same command again. The next request is only handed out when the program builds.")
if os.path.exists(P+".done"): sys.exit(f"All changes of {n} are handed over.")
if k:
    log("hand"); save(f"{P}.{k}")
    if not os.path.exists(f"{P}.{k}.first"): save(f"{P}.{k}.first")
    if not os.path.exists(f"{P}.{k}.end"): open(f"{P}.{k}.end","w").write(str(t0))
    if g=="n":
        os.makedirs(".built",exist_ok=True); last=P+".last"; h=key()
        if not os.path.exists(last) or open(last).read()!=h:
            r=subprocess.run([sys.executable,G,"build","--background","--check",*[x for c in sorted(os.listdir(f"cases/{n}")) for x in("--case",f"cases/{n}/{c}")],n+"/main.py","-o",".built/"+n],capture_output=True,text=True)
            log("start",h[:8],r.returncode,repr(r.stderr[-300:])); (not r.returncode) and open(last,"w").write(h)
            if r.returncode: sys.exit("The build could not start:\n"+r.stderr[-800:])
        if os.path.exists(fixing):
            c,said=wait()
            if c: refuse(said,"This version")
            os.remove(fixing); print("The corrected version builds and matches Python.")
        else:
            c,said=wait("--earlier")
            if c: refuse(said,f"The version that you handed in for request {k-1}")
            if k>1: print(f"The build of request {k-1} is good.")
        if k==8:
            c,said=wait()
            if c: refuse(said,"The last version")
            print("The build of the last version is good.")
if k==8:
    open(P+".done","w").write(str(time.time())); print(f"That was the last change for {n}. Everything is handed over."); sys.exit()
shutil.copy(f"{T}/{n}/change{k+1}.txt",f"{n}.change{k+1}.txt")
for c in ("01","02"): shutil.copytree(f"{T}/{n}/cases/{k+1}/{c}",f"cases/{n}/{k+1}-{c}")
open(f"{P}.{k+1}.start","w").write(str(time.time())); print(f"The next request is in {n}.change{k+1}.txt, with two examples in cases/{n}/{k+1}-01 and {k+1}-02")
