"""Operations written once but looked at more than once by the compiler. Each failure must still be caught."""


def t1(units, row):
    units["a"][row["product"]] += 1
    return units["a"]


def t2(a, b, i):
    a[b[i]] += 5
    return a


def t3(d, k):
    print("value", d[k], d[k] + 1)
    return max(d[k], 3)


def t4(x):
    print(x + 1, -x)
    return abs(x)


def t5(g, seen, k):
    return min(v for v in g[k] if v in seen)


def t6(xs):
    return max(xs[0], xs[1]), sum(range(xs[2])), sorted([xs[3], xs[1]])


def t7(x):
    return max(x, 3) + min(2, x)


def t9(d, a, b):
    d["list"] += d[a] + d[b]
    return str(([d[a], d[a]], [[d["list"]], [d[b]]], list(zip(d[a], d[b])), d[a][0] < d[a][0] + 1 < d[b][0]))


def t10(s, sep, n):
    return str((s.split(sep, n), s.replace(sep, "-").rsplit("-", n), s.startswith((sep, "a")), int(s[0], n + 9)))


def t11(d, k):
    for x in (d[k], d[k] + 1):
        print(x)
    s = {1, 2}
    s |= {d[k], d[k]}
    s &= {d[k], 1}
    return str((pow(d[k], d[k], d[k] + 1), len(s), f"{d[k]}{d[k]}", (d[k], d[k]), {d[k]: d[k]}))


def maybe(n):
    return None if n == 0 else n


for f in (lambda: t1({"a": {"p": 1}}, {"product": "p"}), lambda: t1({"a": {"p": 1}}, {"other": "p"}), lambda: t2([1, 2], [0, 7], 0), lambda: t2([1, 2], [0, 7], 1), lambda: t2([1, 2], [0, 7], 2),
          lambda: t3({1: 2}, 1), lambda: t3({1: 2}, 5), lambda: t4(maybe(3)), lambda: t4(maybe(0)), lambda: t5({"a": [3, 4]}, {4}, "a"), lambda: t5({"a": [3, 4]}, {4}, "b"), lambda: t5({"a": [3, 4]}, {9}, "a"),
          lambda: t6([4, 5, 3, 2]), lambda: t6([4, 5, 3]), lambda: t6([4, 5]), lambda: t6([4]), lambda: t6([]), lambda: t9({"list": [1], "a": [5], "b": [7]}, "a", "b"), lambda: t9({"list": [1], "a": [5], "b": [7]}, "a", "c"), lambda: t9({"list": [1], "a": [5], "b": []}, "a", "b"),
          lambda: t10("1-2", "-", 1), lambda: t10("x", "-", 1), lambda: t10("", "-", 1), lambda: t10("5", " ", 1), lambda: t11({1: 2}, 1), lambda: t11({1: 2}, 2), lambda: t11({1: -1}, 1), lambda: t7(maybe(1)), lambda: t7(maybe(0))):
    try:
        print(f())
    except KeyError:
        print("KeyError")
    except IndexError:
        print("IndexError")
    except ValueError:
        print("ValueError")
    except TypeError:
        print("TypeError")
