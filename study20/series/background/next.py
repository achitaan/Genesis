#!/usr/bin/env python3
# next NAME, in the folder of the program: hand in the finished change and get the next request.
import glob,hashlib,os,shutil,subprocess,sys,time
G="/tmp/w/frozen27/v20/genesis.py"; T="/tmp/tasks20"; L="/tmp/trial21/log"
n=sys.argv[1] if len(sys.argv)==2 else ""; d=os.getcwd(); w=os.path.basename(d); g=os.path.basename(os.path.dirname(d))
if n not in("library","rules") or not os.path.exists(n+".py") or g not in "np": sys.exit("usage: next library, or next rules, in the folder of the programs")
P=f"{L}/{g}.{w}.{n}"; k=len(glob.glob(n+".change*.txt")); fixing=P+".fixing"; t0=time.time()
def log(*a):
    with open(P+".events","a") as f: print(round(time.time(),1),k,*a,file=f)
def wait(*opt):
    s=time.time(); r=subprocess.run([sys.executable,G,"wait",n+".py","-o",n,*opt],capture_output=True,text=True)
    log("wait",*(opt or ["all"]),round(time.time()-s,1),r.returncode,repr(r.stderr[:1200])); return r.returncode,r.stderr.strip()[:1500]
def refuse(said,which):
    open(fixing,"w").close()
    sys.exit(f"{which} does not build:\n{said}\nCorrect this in {n}.py as it is now, then run the same command again. The next request is only handed out when the program builds.")
if os.path.exists(P+".done"): sys.exit(f"All changes of {n} are handed over.")
if k:
    shutil.copy(n+".py",f"{P}.{k}.py")
    if not os.path.exists(f"{P}.{k}.end"): open(f"{P}.{k}.end","w").write(str(t0))
    if g=="n":
        files=sorted(glob.glob(n+".*.in")); key=hashlib.sha256(b"\0".join(open(f,"rb").read() for f in [n+".py",*files])).hexdigest(); last=P+".last"
        if not os.path.exists(last) or open(last).read()!=key:
            r=subprocess.run([sys.executable,G,"build","--background","--check",*[x for f in files for x in("--sample",f)],n+".py","-o",n],capture_output=True,text=True)
            log("start",key[:8],r.returncode); open(last,"w").write(key)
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
shutil.copy(f"{T}/{n}/change{k+1}.txt",f"{n}.change{k+1}.txt"); open(f"{P}.{k+1}.start","w").write(str(time.time())); print(f"The next request is in {n}.change{k+1}.txt")
