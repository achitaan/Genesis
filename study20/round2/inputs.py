"""Inputs for the second round of fresh tasks. compare.py runs each program on these and on damaged copies."""
import random


def cases():
    r = random.Random(11)
    out = []
    names = ["ann", "bob", "cy", "dee", "eve"]
    time = lambda: f"{r.randrange(24):02}:{r.choice([0, 5, 15, 30, 59]):02}"
    date = lambda: f"{r.choice([1900, 1999, 2000, 2023, 2024, 2100])}-{r.randrange(1, 13):02}-{r.choice([1, 9, 28, 28, 29, 30, 31]):02}"
    for k in range(6):
        n = [0, 3, 12, 40, 200, 1000][k]
        out.append(("shifts", "".join(f"{r.choice(names)} {time()}-{time()}\n" for _ in range(n // 4 + 1))))
        key = lambda: r.choice("abcdefghij")
        out.append(("cache", f"{k * 2 + 1}\n" + "".join(r.choice([f"put {key()} {r.randrange(99)}", f"get {key()}", f"get {key()}", f"del {key()}"]) + "\n" for _ in range(n))))
        for mode in ("left", "right", "center", "full"):
            out.append(("wrap", f"{r.randrange(5, 30)} {mode}\n" + " ".join(r.choice(["a", "to", "the", "lorem", "consectetur", "\n", "\n\n", "caf\u00e9", "x" * 33]) for _ in range(n // 4 + 1)) + "\n"))
        cards = [a + b for a in "23456789TJQKA" for b in "CDHS"]
        few = [a + b for a in "TJQKA" for b in "CDHS"][:12] + ["2C", "3C", "4C", "5C", "AC"]
        out.append(("poker", "".join(" ".join(r.sample(r.choice([cards, few]), 10)) + "\n" for _ in range(n))))
        town = lambda: f"t{r.randrange(n // 5 + 2)}"
        out.append(("route", "".join(f"{town()} {town()} {r.randrange(1, 9)}\n" for _ in range(n // 2)) + "".join(f"? {town()} {town()}\n" for _ in range(min(n, 30)))))
        cols = ["region", "product", "units", "price", "note"]
        r.shuffle(cols)
        value = {"region": lambda: r.choice(["North", "South", '"East, Far"', "West"]), "product": lambda: r.choice(["nut", '"6"" bolt"', "screw", "washer"]), "units": lambda: r.randrange(500),
                 "price": lambda: f"{r.randrange(99999) / 100:.2f}", "note": lambda: r.choice(["", "ok", '"a ""b"", c"'])}
        out.append(("sales", ",".join(cols) + "\n" + "".join(",".join(str(value[c]()) for c in cols) + "\n" for _ in range(n))))
        out.append(("dates", "".join(r.choice([f"diff {date()} {date()}", f"add {date()} {r.randrange(-4000, 4000)}", f"day {date()}", f"workdays {date()} {date()}"]) + "\n" for _ in range(n))))
        word = lambda: "".join(r.choice("abc") for _ in range(r.randrange(1, 7)))
        out.append(("complete", "".join(r.choice([f"add {word()} {r.randrange(9)}", f"add {word()} {r.randrange(9)}", f"find {word()[:2]} {r.randrange(1, 5)}", "common"]) + "\n" for _ in range(n))))
    return out
