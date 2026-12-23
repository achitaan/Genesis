class A:
    n = 0
    def __init__(self, k): self.k = k
    @staticmethod
    def make(kind, *args, **kw):
        cls = {"b": B, "c": C}[kind]
        return cls(*args, **kw)
class B(A):
    def __init__(self, x, y=2): super().__init__("b"); self.v = x * y
class C(A):
    def __init__(self, x, *, z=5): super().__init__("c"); self.v = x + z
for k in ("b", "c"): o = A.make(k, 3); print(o.k, o.v)

class A2:
    @staticmethod
    def make(kind, *args): return B2(*args) if kind == "b" else A2()
class B2(A2):
    def __init__(self, x=1): self.v = x
print(type(A2.make("b", 3)).__name__, A2.make("b").v)
