def seen(x):
    print("seen", x)
    return x


class Shape:
    def __init__(self, n):
        self.n = n

    def add(self, k):
        self.n += k
        return self


class Box(Shape):
    def add(self, k):
        self.n -= k
        return self


def pick(c, a, b):
    return a if c else b


def grow(x):
    print("grow", x.n)
    return x


shape = Box(2)
for yes in (True, False):
    shape = grow(pick(yes, grow(Shape(7)), shape).add(3 * seen(-5)))
    print(shape.n)
for kind in (Shape, Box):
    print(kind(seen(4)).add(seen(1)).n)
for x in ([5, 6], "567"):
    print(x[seen(1)], x.index(x[seen(0)]))
