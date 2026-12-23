"""Deterministic inputs: ten checks for each task."""

import random


def cases():
    r = random.Random(1702)
    out = []

    def add(task, lines, end="\n"):
        out.append((task, end.join(map(str, lines)) + ("" if r.random() < 0.3 else end)))

    sizes = ((30, 3, "\n"), (200, 5, "\r\n"), (900, 20, "\n"), (900, 2, "\n"), (4000, 300, "\n"), (20000, 1500, "\n"))
    add("sessions", [5])
    add("sessions", [10, "u 30 c", "u 20 b", "u 10 a", "u 41 d", "", "u 51 e", "V 0 home", "V 10000000 end"])
    add("sessions", [1, "a 5 x", "a 5 y", "a 3 z", "a 9 q", "a 10 r", "a 4 w"])
    add("sessions", [86400, "a 10000000 x", "a 9913600 y", "b 9913599 y", "b 10000000 x", "a10 1 p", "a9 1 p"])
    for n, k, end in sizes:
        span = r.choice((50, 5000, 10000000))
        add("sessions", [r.choice((1, 7, 300, 86400))] + [f"{r.choice('uU')}{r.randrange(k)} {r.randint(0, span)} p{r.randrange(50)}" for _ in range(n)], end)

    add("latency", [5])
    add("latency", [0, "a 99 5", "a 600 5", "a 200 600001"])
    add("latency", [100, "a 200 100", "a 500 99", "b 599 100", "", "b 100 100", "c 404 600000", "d 200 0"])
    add("latency", [10] + [f"x 200 {v}" for v in range(21, 0, -1)] + [f"y 503 {v}" for v in range(1, 21)])
    for n, k, end in sizes:
        top = r.choice((20, 900, 660000))
        add("latency", [r.randint(0, top)] + [f"{r.choice('rR')}{r.randrange(k)} {r.choice((200, 200, 301, 404, 500, 503, 99, 600))} {r.randint(0, top)}" for _ in range(n)], end)

    add("dispatch", ["w1 w2"])
    add("dispatch", ["b a", "j1 5 x", "j2 5 x", "j3 1 y", "j4 1 x", "j5 60 x", "j6 1 x"])
    add("dispatch", ["solo", "j1 1000000 x", "j2 1 x", "", "j3 1 y", "j4 1 x"])
    add("dispatch", ["c b a", "x 50 k", "y 100 k", "z 1 q", "v 1 k", "w 1 k"])
    for n, k, top, end in ((20, 3, 9, "\n"), (200, 5, 90, "\r\n"), (900, 20, 300, "\n"), (900, 7, 1000000, "\n"), (2500, 20, 60, "\n"), (5000, 20, 1000000, "\n")):
        add("dispatch", [" ".join(r.sample([f"w{i}" for i in range(40)], k))] + [f"j{i} {r.randint(1, top)} {r.choice('xyz')}" for i in range(n)], end)

    add("invoice", ["100 5"])
    add("invoice", ["100 5", "item a 1 100 0", "item b 1 99 5000", "coupon z 50", "", "coupon a 1", "coupon a 0"])
    add("invoice", ["0 9", "item a 0 100 5", "item b 3 5 1000", "item b 1 5 1000", "item c 1 4 1249", "item c 1 4 1250"])
    add("invoice", ["10000000 10000000"] + ["item big 1000 1000000 10000"] * 9 + ["coupon big 100", "item Big 1 1 1"])
    for n, k, end in sizes:
        money = r.choice((300, 5000, 1000000))
        add("invoice", [f"{r.randint(0, money * 40)} {r.randint(0, 2000)}"] +
            [f"coupon c{r.randrange(k + 2)} {r.randint(0, 100)}" if r.random() < 0.1 else
             f"item {r.choice('cC')}{r.randrange(k)} {r.randint(0, 1000 if money > 300 else 5)} {r.randint(0, money)} {r.choice((0, 500, 1300, 825, r.randint(0, 10000)))}" for _ in range(n)], end)
    return out
