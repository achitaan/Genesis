class A: pass
class B: pass
U = A | B
T = (A, B)
for x in (A(), B()): print(isinstance(x, U), isinstance(x, T), isinstance(x, A | None))
