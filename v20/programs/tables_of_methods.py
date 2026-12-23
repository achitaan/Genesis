"""Methods with optional and repeated arguments kept in a table."""
class R:
    def __init__(self):
        self.out = []
        self.t = {"go": (self.go, 1, None), "undo": (self.undo, 0, 1), "st": (self.st, 0, 0), "two": (self.two, 0, 9)}
    def go(self, *moves):
        for m in moves:
            self.out.append("go " + m)
        return len(moves)
    def undo(self, n="1"):
        self.out.append("undo %d" % int(n))
        return 0
    def st(self):
        self.out.append("st")
        return 7
    def two(self, a, b, c="x", d="y"):
        self.out.append(a + b + c + d)
        return 2
    def run(self, line):
        w = line.split()
        h, lo, hi = self.t[w[0]]
        if len(w) - 1 < lo or hi is not None and len(w) - 1 > hi:
            print("bad", line)
            return
        print(h(*w[1:]))
r = R()
for l in ["go a b c", "go", "undo", "undo 5", "undo 1 2", "st", "st x", "two 1 2", "two 1 2 3", "two 1 2 3 4", "two 1", "two", "two 1 2 3 4 5"]:
    try:
        r.run(l)
    except TypeError as e:
        print("TypeError", e)
print(r.out)
