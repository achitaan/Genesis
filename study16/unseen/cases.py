"""Deterministic inputs: ten checks for each unseen task."""

import random


def cases():
    r = random.Random(1602)
    out = []

    def add(task, lines, end="\n"):
        out.append((task, end.join(map(str, lines)) + ("" if r.random() < 0.3 else end)))

    def ops(n, ids, top):
        for _ in range(n):
            a, b = r.choice(ids), r.choice(ids)
            x = r.choice((0, 1, 1000000, 1000001, r.randint(1, top), r.randint(1, top), r.randint(1, top)))
            yield r.choice((f"open {a} {x}", f"deposit {a} {x}", f"move {a} {b} {x}", f"move {a} {b} {x}"))

    add("ledger", [5])
    add("ledger", [0, "open a 0", "deposit a 10", "open b 5", "move a b 10", "move b a 15", "move b a 1"])
    add("ledger", [3, "open a 10", "open a 7", "open B 0", "move a B 7", "move a B 1", "move a a 0", "move a zz 0", "move zz zz 1",
                   "deposit q 0", "deposit B 0", "deposit B 1000001", "", "deposit B 1000000", "move B a 1000001"])
    add("ledger", [1000, "open x 9999999", "open y 0"] + ["move x y 1000000"] * 11)
    for n, k, top, end in ((60, 4, 50, "\n"), (300, 8, 5000, "\r\n"), (900, 30, 100000, "\n"), (900, 3, 900000, "\n"), (5000, 200, 2000, "\n"), (20000, 2000, 1000000, "\n")):
        add("ledger", [r.randint(0, 1000)] + list(ops(n, [f"{r.choice('aBz')}{i}" for i in range(k)], top)), end)

    add("rooms", [0])
    add("rooms", [0, "a 5 9", "a 9 12", "a 13 14", "B 0 100000", "", "B 3 4"])
    add("rooms", [1, "a 13 14", "a 9 12", "a 5 9", "a 1 3", "a10 0 1", "a9 0 1", "a9 99999 100000"])
    add("rooms", [600, "x 700 701", "x 0 99", "x 0 100", "x 1302 1303", "x 1 2"])
    for n, k, span, end in ((40, 3, 30, "\n"), (300, 6, 900, "\r\n"), (900, 40, 5000, "\n"), (900, 1, 60, "\n"), (5000, 90, 300, "\n"), (20000, 700, 2000, "\n")):
        rows = []
        for _ in range(n):
            a = r.randint(0, 99999)
            rows.append(f"{r.choice('rR')}{r.randrange(k)} {a} {min(100000, a + r.randint(1, span))}")
        add("rooms", [r.choice((0, 1, 60, 600))] + rows, end)

    add("config", [""])
    add("config", ["a=1", "layer prod", "a = 2", " b =", "c= x  y ", "unset b", "unset b", "b=again"])
    add("config", ["# x=1", "#x=1", "layer", "layer a b", "layer = 4", "unset", "unset k", "unset = 1", "=v", "a b=c", "a==b", "plain", "k=v", "unset k", "k=w", "# "])
    add("config", ["layer x", "Z=1", "a=1", "A=1", "  ", "\ta\t=\t2  3\t", "layer y", "Z=", "a=#", "layer=5", "unset=6"])
    words = ["#", "layer", "unset", "=", "a", "b", "key", "K9", "v1", "=", "x=y", "a=", "=b", "a=1"]
    for n, end in ((30, "\n"), (200, "\r\n"), (800, "\n"), (800, "\n"), (4000, "\n"), (15000, "\n")):
        rows = []
        for _ in range(n):
            k = f"k{r.randrange(max(4, n // 9))}"
            rows.append(r.choice((f"{k}=v{r.randrange(99)}", f"  {k} = {r.choice(('', 'two words', 'z'))} ", f"unset {k}", f"layer L{r.randrange(5)}", "# note", "",
                                  " ".join(r.choice(words) for _ in range(r.randint(1, 4))))))
        add("config", rows, end)

    add("rank", [3])
    add("rank", [2, "a 5 9", "b 5 9", "c 6 1", "d 1 1"])
    add("rank", [4, "a 5 9", "a 5 8", "a 4 0", "b 5 8", "Z 5 8", "", "c 1000000 86400", "d 0 0", "e 0 86400"])
    add("rank", [1, "p 0 0", "q 0 0", "p10 0 0", "p9 0 0"])
    for n, k, score, sec, top, end in ((40, 6, 9, 3, 4, "\n"), (300, 40, 20, 5, 10, "\r\n"), (900, 300, 1000000, 86400, 1000, "\n"), (900, 500, 5, 3, 77, "\n"),
                                       (5000, 900, 99, 99, 500, "\n"), (20000, 4000, 1000000, 86400, 1000, "\n")):
        add("rank", [top] + [f"{r.choice('pP')}{r.randrange(k)} {r.randint(0, score)} {r.randint(0, sec)}" for _ in range(n)], end)
    return out
