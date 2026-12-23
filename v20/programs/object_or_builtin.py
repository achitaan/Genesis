"""One variable holds objects and built-in values in turn."""

# Part 1
class Seq:
    def __init__(self, *a): self.a = list(a)
    def __len__(self): return len(self.a)
    def __iter__(self): return iter(self.a)
    def __getitem__(self, i): return self.a[i]
    def __contains__(self, x): return x in self.a
def show(s):
    if not s: return "empty"
    if 3 in s: return f"has3 {len(s)}"
    return " ".join(str(x) for x in s) + f" last {s[-1]}"
for s in [Seq(), [], Seq(1, 2), (1, 2), [3], Seq(3, 4)]: print(show(s))

# Part 2
class V:
    def __init__(self, n): self.n = n
    def __sub__(self, o): return V(self.n - o)
    def __rsub__(self, o): return V(o - self.n)
    def __lt__(self, o): return self.n < (o.n if isinstance(o, V) else o)
    def __gt__(self, o): return self.n > (o.n if isinstance(o, V) else o)
    def __repr__(self): return f"V{self.n}"
def pop(q): print("pop"); return q.pop()
q = [V(1), 5, V(9), 4]
while q:
    x = pop(q)
    print(x - 1, 10 - x, x < 5, 3 > x)
    y = q[0]
    y -= 1
    print(y, pop(q) - 2)
