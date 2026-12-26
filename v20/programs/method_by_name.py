class Sh:
    def do_add(self, a, b="2"): return int(a) + int(b)
    def do_say(self, *w): return " ".join(w)
    def do_quit(self): return None
    def run(self, line):
        c, *a = line.split()
        fn = getattr(self, "do_" + c, None)
        if fn is None: return "unknown " + c
        try: return fn(*a)
        except TypeError: return "usage"
s = Sh()
for l in ("add 1 2", "add 5", "say hi you", "quit", "x", "add"): print(s.run(l))
for l in ("add 1", "zz"):
    c, *a = l.split(); h = getattr(s, f"do_{c}", None); print(h(*a) if h else "none", hasattr(s, "do_" + c), callable(h))
