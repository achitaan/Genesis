"""The name of a value's own class, asked for in an inherited method."""
class S:
    def __init__(self, n):
        self.n = n
    def __repr__(self):
        return f"{type(self).__name__}({self.n})"
    def who(self):
        return self.__class__.__name__
class B(S):
    pass
class C(S):
    def go(self):
        return type(self).__name__
b = B(1); c = C(2); s = S(3)
print(b, c, s, b.who(), s.who(), c.go(), [b, s])
