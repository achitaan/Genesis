"""Hand in a program: hand NAME, in the folder of the programs."""
import os,shutil,sys,time
N=("journey","campsite","reactions","concord","zonebook","subtitles"); FOLDERS=("campsite","zonebook"); n=sys.argv[1] if len(sys.argv)==2 else ""
w=os.path.basename(os.getcwd()); P=f"/tmp/trial28/log/{w}."
main=n+"/main.py" if n in FOLDERS else n+".py"
if n not in N or os.path.dirname(os.getcwd())!="/tmp/trial28/p" or not os.path.exists(main): sys.exit("usage: hand NAME, in the folder that holds the programs")
def save(to):
    if n in FOLDERS: shutil.rmtree(to,ignore_errors=True); shutil.copytree(n,to,ignore=shutil.ignore_patterns("__pycache__"))
    else: shutil.copy(n+".py",to+".py")
if os.path.exists(".done"): sys.exit("All programs are handed in already.")
with open(P+"events","a") as f: print(round(time.time(),1),"hand",n,file=f)
save(P+n)
if not os.path.exists(f"{P}{n}.first") and not os.path.exists(f"{P}{n}.first.py"): save(f"{P}{n}.first")
open(f".handed.{n}","w").close(); rest=[x for x in N if not os.path.exists(f".handed.{x}")]
if rest: print(f"{n} is handed in. Still to do: {', '.join(rest)}.")
else: open(".done","w").close(); print("All programs are handed in. The work is finished.")
