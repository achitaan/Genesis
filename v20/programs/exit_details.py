import sys
from contextlib import contextmanager
class Tx:
    def __init__(self, db): self.db = db; self.saved = None
    def __enter__(self): self.saved = dict(self.db.data); return self
    def __exit__(self, t, v, tb):
        if t is not None: self.db.data = self.saved; print("rolled back:", v)
        return t is not None and issubclass(t, ValueError)
class DB:
    def __init__(self): self.data = {}
    def tx(self): return Tx(self)
    def __contains__(self, k): return k in self.data
    def __len__(self): return len(self.data)
    get_a = property(lambda self: self.data.get("a"))
@contextmanager
def section(name, out):
    out.append(f"<{name}>"); 
    try: yield out
    finally: out.append(f"</{name}>")
db = DB()
with db.tx(): db.data["a"] = 1
with db.tx(): db.data["b"] = 2; raise ValueError("no b")
print(db.data, "a" in db, len(db), db.get_a)
o = []
with section("x", o) as q, section("y", o): q.append("body")
print(o)
try:
    with db.tx(): db.data["c"] = 3; raise KeyError("c")
except KeyError as e: print("outer", e)
print(db.data)
