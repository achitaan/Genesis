"""Deterministic inputs: ten checks for each task."""

import random


def cases():
    r = random.Random(1803)
    out = []

    def add(task, lines, end="\n"):
        out.append((task, end.join(map(str, lines)) + ("" if r.random() < 0.3 else end)))

    sizes = ((30, 3, "\n"), (200, 5, "\r\n"), (900, 20, "\n"), (900, 2, "\n"), (2500, 100, "\n"), (5000, 40, "\n"))
    add("stock", ["buy a 1 5"])
    add("stock", ["buy a 10 5", "buy a 5 7", "sell a 12 6", "sell a 4 9", "sell b 1 1", "", "sell a 3 0", "buy a 1 0"])
    add("stock", ["sell z 1 1", "buy z 1000 1000000", "sell z 1000 0", "buy Z 2 3", "sell Z 1 3", "sell Z 1 4"])
    add("stock", ["buy q 1 1", "buy q 1 2", "buy q 1 3", "sell q 2 10", "sell q 2 10", "buy q 3 4", "sell q 4 5"])
    for n, k, end in sizes:
        add("stock", [f"{r.choice(('buy', 'buy', 'sell'))} {r.choice('iI')}{r.randrange(k)} {r.randint(1, r.choice((5, 100, 1000)))} {r.randint(0, r.choice((9, 5000, 1000000)))}" for _ in range(n)], end)

    add("standings", ["3 1"])
    add("standings", ["3 1", "a 1 a 1", "a 0 b 0"])
    add("standings", ["3 1", "a 2 b 1", "b 5 a 0", "c 1 a 1", "", "b 0 c 0", "c 9 c 1", "D 1 a 0", "D 3 b 0"])
    add("standings", ["0 100", "x 1 y 0", "y 0 x 2", "z 4 y 4", "y9 1 y10 0", "y9 3 x 1", "y9 1 z 0", "x 3 z 0", "x 7 z 0", "x 2 y 0"])
    for n, k, end in ((30, 3, "\n"), (200, 5, "\r\n"), (900, 20, "\n"), (900, 2, "\n"), (4000, 300, "\n"), (20000, 900, "\n")):
        g = r.choice((2, 5, 100))
        add("standings", [f"{r.randint(0, 5)} {r.randint(0, 2)}"] + [f"{r.choice('tT')}{r.randrange(k)} {r.randint(0, g)} {r.choice('tT')}{r.randrange(k)} {r.randint(0, g)}" for _ in range(n)], end)

    add("access", ["deny"])
    add("access", ["deny", "check u /a", "rule * / allow", "check u /", "rule u /a deny", "check u /a/b", "check u /ab", "check v /a/b", "", "rule u /a allow", "check u /a"])
    add("access", ["allow", "rule * /a/b deny", "rule u /a allow", "check u /a/b/c", "check u /a/c", "rule u /a/b allow", "check u /a/b", "check * /a/b", "rule u /a/b/c/d/e/f/g/h deny", "check u /a/b/c/d/e/f/g/h", "check u /a/b/c/d/e/f/g"])
    add("access", ["allow", "rule a / deny", "rule * / allow", "check a /x", "check b /x", "rule * /x deny", "check a /x/y", "check a /y"])
    for n, k, end in ((30, 2, "\n"), (200, 2, "\r\n"), (900, 3, "\n"), (900, 6, "\n"), (4000, 4, "\n"), (10000, 9, "\n")):
        rows = [r.choice(("allow", "deny"))]
        for _ in range(n):
            path = "/" + "/".join(r.choice(("a", "ab", "b", "B1", "c", "d", "e", "f", "g")[:k + 1]) for _ in range(r.choice((0, 1, 1, 2, 2, 3, 4, 8))))
            who = f"u{r.randrange(k)}"
            rows.append(f"rule {r.choice((who, who, '*'))} {path} {r.choice(('allow', 'deny'))}" if r.random() < 0.4 else f"check {who} {path}")
        add("access", rows, end)

    add("limiter", ["1 0"])
    add("limiter", ["10 2", "0 a 4", "1 a 9", "1 a 8", "3 a 5", "3 a 11", "", "100 b 10", "100 b 1"])
    add("limiter", ["5 0", "7 a 5", "9 a 1", "9 a 0", "1000000000 a 6"])
    add("limiter", ["1000000 1000000", "0 a 1000000", "0 a 1", "0 a 1000000", "1000000000 a 1000000", "1000000000 B 2000000"])
    for n, k, end in ((30, 3, "\n"), (200, 5, "\r\n"), (900, 20, "\n"), (900, 2, "\n"), (4000, 300, "\n"), (20000, 900, "\n")):
        cap = r.choice((20, 1000, 1000000))
        t, rows = 0, [f"{cap} {r.choice((1, 3, 7, max(1, cap // 50)))}"]
        for _ in range(n):
            t += r.choice((0, 0, 1, 2, r.randint(0, 9)))
            rows.append(f"{t} {r.choice('cC')}{r.randrange(k)} {r.randint(0, cap + cap // 9)}")
        add("limiter", rows, end)
    return out
