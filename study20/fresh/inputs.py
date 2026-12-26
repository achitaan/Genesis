"""Inputs for the fresh tasks. compare.py runs each program on these and on damaged copies."""
import random


def grid(r, h, w, p):
    g = [["#" if r.random() < p else "." for _ in range(w)] for _ in range(h)]
    a, b = r.sample(range(h * w), 2)
    g[a // w][a % w], g[b // w][b % w] = "S", "E"
    return f"{h} {w}\n" + "\n".join("".join(x) for x in g) + "\n"


def cases():
    r = random.Random(7)
    out = []
    names = ["ann", "bob", "cy", "Dee", "e1"]
    for k in range(6):
        n = [0, 3, 12, 40, 200, 1000][k]
        q = lambda: r.randrange(1, 30)
        op = lambda: r.choice([f"add {r.choice(names)} {q()} {r.randrange(5000) / 100:.2f}", f"remove {r.choice(names)} {q()}", "report"])
        out.append(("inventory", "".join(op() + "\n" for _ in range(n)) + "report\n"))

        def expr(d):
            if d == 0 or r.random() < .2:
                return str(r.randrange(100))
            s = r.choice(["{}+{}", "{} - {}", "{}*{}", "{} / {}", "({})+{}", "({} - {})"])
            return s.format(expr(d - 1), expr(d - 1))
        out.append(("calc", "".join(expr(r.randrange(5)) + r.choice(["", "", "", " +", ")"]) + "\n" for _ in range(n + 1))))
        out.append(("grid", grid(r, k + 2, 3 * k + 2, .25)))
        out.append(("words", " ".join(r.choice(["the", "a", "Cat", "dog's", "re-run", "x1y", "ZEBRA", "\n", "and,", "caf\u00e9"]) for _ in range(n))))
        amount = lambda: r.randrange(1, 100)
        op = lambda: r.choice([f"deposit {r.choice(names)} {amount()}", f"withdraw {r.choice(names)} {amount()}", f"transfer {r.choice(names)} {r.choice(names)} {amount()}", "undo"])
        out.append(("bank", "".join(op() + "\n" for _ in range(n))))
        m = [1, 4, 8, 12, 30, 60][k]
        out.append(("deps", "".join(f"p{i}:" + "".join(f" p{r.randrange(i + 1 if k % 2 else i, m + 3)}" for _ in range(r.randrange(3))) + "\n" for i in range(m))))
        out.append(("stats", " ".join(r.choice([str(r.randrange(-50, 50)), f"{r.uniform(-9, 99):.3f}"]) for _ in range(n + 1)) + "\n"))
        out.append(("life", f"{k * 3}\n" + "\n".join("".join(r.choice("..#") for _ in range(4 + 5 * k)) for _ in range(3 + 3 * k)) + "\n"))
    out.append(("deps", "a: b\nb: c d\nc: a\nd:\n"))
    return out
