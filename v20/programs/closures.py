def counter():
    n = 0
    def inc(by):
        nonlocal n
        n += by
        return n
    return inc
c, d = counter(), counter()
print(c(1), c(5), d(2))
def late():
    fs = []
    for i in range(3):
        fs.append(lambda x: x * 10 + i)
    k = 1
    g = lambda x: x + k
    k = 5
    return fs, g
fs, g = late()
print([f(1) for f in fs], g(0))
def table(scale):
    return {name: (lambda x, y: x * y + scale) for name in "ab"}
print(table(3)["a"](2, 5))
def compose(f, g):
    return lambda x: f(g(x))
h = compose(lambda x: x + 1, lambda x: x * 2)
print(h(5))
def make_parsers():
    def digit(s):
        return s[:1].isdigit()
    def many(p):
        def run(s):
            n = 0
            while n < len(s) and p(s[n:]):
                n += 1
            return n
        return run
    return many(digit)
print(make_parsers()("123ab"))
k = 1
g2 = lambda x: x + k
k = 7
print(g2(1))
