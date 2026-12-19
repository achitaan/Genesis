import sys,time,pathlib
root=pathlib.Path(__file__).resolve().parent
lang=sys.argv[1]
p=root/lang
p.mkdir()
print((root/(lang+'.txt')).read_text(),(root/'tasks.txt').read_text())
(p/'start').write_text(str(time.time_ns()))
