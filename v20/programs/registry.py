import sys
class Type:
    registry = {}
    def __init_subclass__(cls, /, code=None, **kw):
        super().__init_subclass__(**kw)
        if code: Type.registry[code] = cls
    def __init__(self, raw): self.raw = raw
    def parse(self): return self.raw
class Int(Type, code="i"):
    def parse(self): return int(self.raw)
class Pair(Type, code="p"):
    def parse(self): a, _, b = self.raw.partition(":"); return a, b
class Bits(Type, code="b"):
    def parse(self): return [c == "1" for c in self.raw]
for line in ("i 42", "p a:b", "b 101", "z 1", "i x"):
    code, raw = line.split(maxsplit=1)
    try: print(code, Type.registry[code](raw).parse())
    except KeyError: print("unknown", code)
    except ValueError as e: print("bad", e)
class Grid:
    DIRS = {"N": (-1, 0), "S": (1, 0), "E": (0, 1), "W": (0, -1)}
    def __init__(self, text): self.g = [list(l) for l in text.split()]; self.h, self.w = len(self.g), len(self.g[0])
    def __getitem__(self, p): r, c = p; return self.g[r][c] if 0 <= r < self.h and 0 <= c < self.w else "#"
    def find(self, ch): return next(((r, c) for r, row in enumerate(self.g) for c, x in enumerate(row) if x == ch), None)
    def near(self, p):
        for d, (dr, dc) in self.DIRS.items():
            q = p[0] + dr, p[1] + dc
            if self[q] != "#": yield d, q
    def path(self):
        s, e = self.find("S"), self.find("E"); q, seen = [(s, "")], {s}
        for p, way in q:
            if p == e: return way
            for d, n in self.near(p):
                if n not in seen: seen.add(n); q.append((n, way + d))
g = Grid("S..#. .#... ...#E"); print(g.path(), g.find("X"), g[9, 9], sep="|")
