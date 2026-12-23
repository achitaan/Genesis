import sys, io
from collections import defaultdict
class Bus:
    def __init__(self, size=16): self.mem = [0] * size
    def __len__(self): return len(self.mem)
    def read(self, a):
        if not 0 <= a < len(self): raise MemoryError(f"bad address {a}")
        return self.mem[a]
    def write(self, a, v): self.read(a); self.mem[a] = v & 0xFF
OPS = {}
def op(name, table=OPS):
    def wrap(fn): table[name] = fn; return fn
    return wrap
class Cpu:
    REGS = "ABCD"
    def __init__(self, bus): self.bus, self.pc, self.flags = bus, 0, {"Z": False, "C": False}; self.r = dict.fromkeys(self.REGS, 0); self.stack = []
    @op("MOV")
    def mov(self, d, s): self.put(d, self.val(s))
    @op("ADD")
    def add(self, d, s):
        v = self.val(d) + self.val(s); self.flags["C"] = v > 255; self.put(d, v & 255); self.flags["Z"] = v & 255 == 0
    @op("DEC")
    def dec(self, d): v = (self.val(d) - 1) & 255; self.put(d, v); self.flags["Z"] = not v
    @op("JNZ")
    def jnz(self, t): self.pc = self.pc if self.flags["Z"] else self.labels[t]
    @op("OUT")
    def out(self, *xs): print("out", *(self.val(x) for x in xs))
    @op("PUSH")
    def push(self, s): self.stack.append(self.val(s))
    @op("POP")
    def pop(self, d): self.put(d, self.stack.pop())
    def val(self, x):
        if x in self.r: return self.r[x]
        if x.startswith("["): return self.bus.read(self.val(x[1:-1]))
        return int(x, 0)
    def put(self, d, v):
        if d.startswith("["): self.bus.write(self.val(d[1:-1]), v)
        else: self.r[d] = v
    def load(self, src):
        self.labels, self.prog = {}, []
        for l in src.splitlines():
            l = l.split(";")[0].strip()
            if l.endswith(":"): self.labels[l[:-1]] = len(self.prog)
            elif l: n, _, a = l.partition(" "); self.prog.append((n.upper(), [x.strip() for x in a.split(",")] if a else []))
        return self
    def run(self):
        while self.pc < len(self.prog):
            n, a = self.prog[self.pc]; self.pc += 1
            if n == "HLT": break
            OPS[n](self, *a)
        return self
c = Cpu(Bus(8)).load("mov A, 250\nmov B, 3\nloop: \nadd A, B ; x\nout A, B\ndec B\njnz loop\nmov [2], A\npush [2]\npop C\nout C, 0x10\nhlt\nout 1").run()
print(c.r, c.bus.mem, c.flags)
for bad in ("mov [9], 1", "pop A", "jmp x", "mov A, zz"):
    try: Cpu(Bus()[:0] if False else Bus(8)).load(bad).run()
    except (MemoryError, IndexError, ValueError) as e: print(type(e).__name__, e)
    except KeyError as e: print("no op", e)
buf = io.StringIO(); print("x", 1, file=buf); buf.write("tail"); print(repr(buf.getvalue()))
