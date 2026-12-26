import sys
for l in sys.stdin.buffer.read().decode("utf-8", errors="replace").splitlines():
    print(l.lower(), l.upper(), l.lower() == l, len(l))
