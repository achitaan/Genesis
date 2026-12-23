"""Deterministic inputs: ten hidden checks for each task."""

import random

def cases():
    r = random.Random(1805)
    out = []

    def add(task, lines, end="\n"):
        out.append((task, end.join(map(str, lines)) + ("" if r.random() < 0.3 else end)))

    add("book", ["25", "cancel x"])
    add("book", ["0", "", "buy a 5", "buy a 5 0", "buy a 5 10001", "buy a x 1", "sell a 5 1", "", "buy a 5 1", "cancel a", "sell a 9 9", "buy b 1000001 1", "buy b 1000000 10000"])
    add("book", ["1234", "sell s1 10 5", "sell s2 9 5", "sell s3 10 5", "sell s4 9 1", "buy k1 10 17 fok", "buy k1 1 1", "buy k2 9 7 fok", "buy k3 10 0 fok", "buy k4 9 6 fok", "sell s6 9 6 foK", "buy b1 10 12 fok", "cancel s1", "cancel s2", "buy b2 8 1", "buy b3 9 1", "buy b4 9 2", "sell s5 1 100", "cancel s5"])
    for n, spread, end in ((40, 5, "\n"), (200, 8, "\r\n"), (600, 40, "\n"), (600, 3, "\n"), (1000, 100000, "\n"), (1500, 30, "\n"), (2000, 200, "\n")):
        lines = [r.choice((0, 1, 30, 250, 20000))]
        for i in range(n):
            u, who = r.random(), f"o{r.randrange(max(1, i))}" if r.random() < 0.15 else f"o{i}"
            side = r.choice(("buy", "sell"))
            if u < 0.2:
                lines.append(f"cancel o{r.randrange(i + 2)}")
            elif u < 0.23:
                lines.append(r.choice(("", f"{side} {who} 0 5", f"{side} {who} 7 -1", f"{side} {who} 5", f"{side} {who} 1.5 2")))
            else:
                base = 500000 if spread > 1000 else 100
                lines.append(f"{side} {who} {max(1, base + r.randint(-spread, spread))} {r.randint(1, r.choice((5, 50, 10000)))}{r.choice(('', '', '', ' fok', ' x'))}")
        add("book", lines, end)

    add("sheet", ["A = 5", "B = A", "A =", "B ="])
    add("sheet", ["a = b", "b = c + 1", "c = 3", "a = b * 2", "", "c = 4", "d = d", "d = 9 / 2 / 0 * zz", "e = zz / 0", "f = 0 / 5", "g = 0 - 7 % 2", "h = 0 - 2", "i = 7 % h", "j = i % 0", "k = g min h", "l = g max h + k + k", "f =", "n = f + a", "min = 3 min min", "o = a max a"])
    add("sheet", ["m = 1000000 * 1000000", "n = m + 1", "o = 0 - m", "p = o - 1", "q = o / 3", "t = 0 - 1", "u = m / t", "v = q * q", "w = 7 / t / 2", "x = n / 0", "y = 0 - n"])
    add("sheet", ["a = zz + b", "b = c", "c = b", "d = 1 / 0 + a", "e = e / 0", "f = zz", "g = f + d", "h = 5 / 0 + zz"])
    for n, names, end in ((20, 8, "\n"), (60, 30, "\r\n"), (150, 100, "\n"), (300, 250, "\n"), (300, 60, "\n"), (300, 300, "\n")):
        lines = []
        for i in range(n):
            k = i if names == 300 else r.randrange(names)
            pool = lambda: f"c{r.randrange(k) if k and r.random() < 0.97 else r.randrange(names + 2)}" if r.random() < 0.5 else r.choice((0, 1, 2, 3, 7, 10, 999, 1000000))
            expr = str(pool())
            for _ in range(r.choice((0, 1, 1, 2, 3, 6))):
                expr += f" {r.choice(('+', '-', '*', '/', '%', 'min', 'max'))} {pool()}"
            lines.append(f"c{k} = {expr}" if names == 300 or r.random() < 0.93 else f"c{k} =")
        if names == 300:
            r.shuffle(lines)
        add("sheet", lines, end)

    add("seats", ["5 1", "0 hold a 3", "0 extend a", "0 release a 3", "0 release a 1"])
    add("seats", ["4 10", "0 hold a 4", "0 hold b 3", "0 hold c 1", "0 hold d 4", "0 cancel b", "10 hold a 1", "20 pay d", "20 pay a", "31 extend a", "31 cancel a", "31 release d 3", "35 release d 1", "35 hold a 3", "44 extend a", "45 release a 1", "53 pay d", "54 extend a"])
    add("seats", ["2 3", "0 hold a 2", "0 hold b 2", "0 hold c 2", "0 hold d 1", "0 hold e 1", "100 hold f 3", "100 hold a 2", "103 pay a", "1000000000 cancel zz"])
    add("seats", ["10 100", "0 hold a 5", "0 hold b 5", "1 hold c 9", "1 hold d 1", "2 cancel a", "3 cancel c", "4 pay d", "5 cancel d", "6 hold c 4", "7 cancel b", "8 hold b 6", "9 hold b 1", "", "50 extend c", "60 extend b", "60 release c 3", "149 pay x", "151 pay c", "160 hold z 9", "170 extend z"])
    for n, cap, users, gap, hold, end in ((30, 10, 5, 3, 6, "\n"), (150, 20, 12, 2, 9, "\r\n"), (500, 50, 40, 5, 60, "\n"), (1000, 1000, 100, 9, 100, "\n"), (1000, 30, 60, 400, 100, "\n"), (1000, 100, 25, 3, 40, "\n")):
        t, lines = 0, [f"{cap} {hold}"]
        for _ in range(n):
            t += r.choice((0, 0, r.randint(0, gap)))
            op = r.choice(("hold", "hold", "pay", "cancel", "hold", "extend", "release"))
            lines.append(f"{t} {op} u{r.randrange(users)}" + (f" {r.randint(1, max(2, cap // r.choice((1, 2, 8)) + 1))}" if op in ("hold", "release") else ""))
        add("seats", lines, end)

    add("plan", ["3 7"])
    add("plan", ["1 2", "b 1", "a 1", "B 1", "c 5 a+9", "d 5 b", "x 1 y", "y 1 x", "z 1 x", "w 1 nope+3 a"])
    add("plan", ["20 1000", "a 10000", "b 1 a+1000", "", "c 1 a", "d 10000 b c"])
    add("plan", ["2 1", "a 2", "b 2", "c 1", "d 5 c", "e 5 b", "f 1 d+3 e", "g 1 a", "h 1 h a"])
    for n, workers, span, end in ((10, 2, 5, "\n"), (30, 3, 4, "\r\n"), (80, 4, 100, "\n"), (120, 1, 10, "\n"), (200, 7, 1000, "\n"), (200, 20, 6, "\n")):
        lines = []
        for i in range(n):
            deps = {f"j{r.randrange(i)}" for _ in range(r.choice((0, 1, 1, 2, 3)))} if i else set()
            if r.random() < 0.02:
                deps.add(r.choice(("zz", f"j{r.randrange(n)}")))
            deps = {d + (f"+{r.randint(0, span)}" if r.random() < 0.3 and span <= 1000 else "") for d in sorted(deps)}
            lines.append(" ".join([f"j{i}", str(r.randint(1, span)), *sorted(deps)]))
        r.shuffle(lines)
        add("plan", [f"{workers} {r.choice((0, 1, 3, span % 1000))}"] + lines, end)
    return out
