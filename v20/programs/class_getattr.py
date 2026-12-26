"""Methods looked up on a class by a computed name."""
class S:
    def __init__(self): self.o = []
    def cmd_a(self, f): self.o.append(f[0])
    def cmd_b(self, f, n=1): self.o.append(f[-1] + "b" * n)
    def end(self): return 1
C = {name: getattr(S, "cmd_" + name) for name in ("a b").split()}
s = S()
for w in ("a", "b"): C[w](s, [w, "x"])
getattr(S, f"cmd_{'b'}")(s, ["q"], 3)
getattr(s, f"cmd_{'b'}")(["q"], 3)
print(s.o)
