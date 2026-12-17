"""Run per wave before dispatching the six timed agents. Linux, Python 3.12."""
import ctypes as c, json, os, select, struct, sys, time
from pathlib import Path
from shutil import copyfile
root=Path(__file__).resolve().parent
from plan import ext,tasks,prompt
wave=sys.argv[1]
staging=Path('/tmp')/('genesis4-'+wave)
staging.mkdir()
lib=c.CDLL(None,use_errno=True)
fd=lib.inotify_init1(os.O_CLOEXEC)
if fd<0:raise OSError(c.get_errno())
WATCH_OPEN=0x20
WATCH_CLOSE=8
WATCH_MOVED_TO=128
watch={}
expected=set()
for lang,extension in ext.items():
    d=staging/lang
    d.mkdir()
    (d/'PROMPT.md').write_text(prompt(lang))
    wd=lib.inotify_add_watch(fd,os.fsencode(d),WATCH_OPEN|WATCH_CLOSE|WATCH_MOVED_TO)
    if wd<0:raise OSError(c.get_errno())
    watch[wd]=lang
    for t in tasks:expected.add((lang,t+'.'+extension))
print('ready',staging,flush=True)
start=time.monotonic_ns()
seen=set()
with (root/f'{wave}.jsonl').open('x') as trace:
    while time.monotonic_ns()-start<1_200_000_000_000 and seen!=expected and not (staging/'STOP').exists():
        if not select.select([fd],[],[],0.25)[0]:continue
        buf=os.read(fd,65536)
        tick=time.monotonic_ns()-start
        i=0
        while i<len(buf):
            wd,mask,cookie,n=struct.unpack_from('iIII',buf,i)
            name=os.fsdecode(buf[i+16:i+16+n].split(b'\0')[0])
            i+=16+n
            if wd not in watch:raise RuntimeError("Unexpected watch event")
            lang=watch[wd]
            if name=='PROMPT.md' and mask & WATCH_OPEN: action='read'
            elif (lang,name) in expected and mask & (WATCH_CLOSE|WATCH_MOVED_TO):
                action='save'
                seen.add((lang,name))
            else:continue
            print(json.dumps(dict(ns=tick,lang=lang,action=action,file=name)),file=trace,flush=True)
    print('missing writes',expected-seen)
os.close(fd)

for lang in ext:
    target=root.parent/'submissions'/wave/lang
    target.mkdir(parents=True)
    for file in (staging/lang).iterdir():
        if file.name=='PROMPT.md' or (lang,file.name) in expected:
            copyfile(file,target/file.name)
