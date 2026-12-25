"""Large inputs for the four programs of several files: gen.py FOLDER."""
import random
import sys
from pathlib import Path

HOME = Path(sys.argv[1])
R = random.Random(5)
WORDS = "crash save menu login page export report slow wrong date list empty print search title image colour table form error".split()
PEOPLE = [f"p{i}" for i in range(12)]
LABELS = [f"l{i}" for i in range(10)]


def put(name, text):
    path = HOME / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def day(n):
    return f"2025-{n // 28 + 1:02}-{n % 28 + 1:02}"


def tracker():
    put("tracker/files/issues/project.txt", f"name: Big\npeople: {', '.join(PEOPLE)}\nlabels: {', '.join(LABELS)}\n")
    for i in range(1, 10000):
        needs = sorted(R.sample(range(1, i), min(i - 1, R.randrange(4))))
        labels = sorted(R.sample(LABELS, R.randrange(4)))
        first, text = R.randrange(100), " ".join(R.choices(WORDS, k=5))
        events = [f"{day(first)} {R.choice(PEOPLE)}: opened"]
        for _ in range(R.randrange(10, 30)):
            first += R.randrange(8)
            events.append(f"{day(first)} {R.choice(PEOPLE)}: says {' '.join(R.choices(WORDS, k=8))}")
        head = [f"title: {text}", f"status: {R.choice(['open', 'active', 'done', 'dropped'])}", f"priority: {R.randint(1, 5)}",
                f"owner: {R.choice(PEOPLE)}", "labels: " + ", ".join(labels), "needs: " + ", ".join(map(str, needs))]
        put(f"tracker/files/issues/{i:04}.txt", "\n".join([h.rstrip() for h in head] + [""] + events) + "\n")
    put("tracker/args", "list 'not (label=l1 or owner=p3) and (blocked=yes or title~save) and priority<=4' --sort title,priority:desc --format json\n")


def sheet():
    lines = []
    for r in range(1, 1000):
        lines += [f"A{r}: {R.randint(1, 900)}", f"B{r}: {R.randint(1, 900)}.{R.randint(1, 99):02}"]
        above = f"SUM(D{max(1, r - 40)}:D{r - 1})" if r > 1 else "0"
        lines += [f"C{r}: =ROUND(A{r}*B{r}/7+{above}/50, 2)", f"D{r}: =IF(A{r}>B{r}, A{r}-B{r}, (B{r}-A{r})*2)",
                  f"E{r}: =AVG(A{max(1, r - 60)}:B{r})", f'F{r}: ="row "&A{r}&"/"&MAX(A{max(1, r - 30)}:A{r})',
                  f"G{r}: =LOOKUP(A{r}, A1:A{r}, B1:B{r})", f"H{r}: =AND(A{r}>10, OR(B{r}<500, D{r}=0))"]
    put("sheet/files/big.txt", "\n".join(lines) + "\n")
    put("sheet/args", "calc big.txt --format csv\n")


def migrate():
    kinds = ["int", "bigint", "bool", "text", "date", "timestamp", "varchar(40)", "varchar(200)", "decimal(10,2)"]
    old, new = [], []
    for t in range(4000):
        a, b = [f"table t{t}", "  id int key"], [f"table t{t}" if t % 9 else f"table n{t} was t{t}", "  id int key"]
        for c in range(14):
            kind = R.choice(kinds)
            a.append(f"  c{c} {kind}" + R.choice(["", " null"]))
            if R.random() < .9:
                b.append(f"  c{c} {R.choice([kind, kind, kind, 'text'])}" + R.choice(["", " null"]))
        b.append(f"  extra int default {t}")
        if t:
            u = R.randrange(t)
            a.append(f"  up int -> t{u}.id")
            b.append(f"  up int -> {'t' if u % 9 else 'n'}{u}.id")
        a.append("  index c1, c2")
        old += a + [""]
        new += b + [""]
    put("migrate/files/old.txt", "\n".join(old) + "\n")
    put("migrate/files/new.txt", "\n".join(new) + "\n")
    put("migrate/args", "diff old.txt new.txt --format sql\n")


def kitchen():
    items = [f"item {a}{b}" for a in "abcdefghij" for b in "klmnopqrstuvwxyz"]
    book = []
    for i in range(10000):
        book += [f"recipe Dish {i}", f"  serves {R.randint(1, 8)}", f"  tags {R.choice(WORDS)}"]
        book += [f"  use {R.randint(1, 900)}{R.choice(['', ' g', ' ml', ' cup', '/7 kg'])} {R.choice(items)}" for _ in range(R.randrange(4, 12))]
        if i > 10:
            book += [f"  with {R.randint(1, 4)} Dish {R.randrange(i // 2, i)}" for _ in range(R.choice([0, 1, 1]))]
        book += ["  step Mix it all.", "end"]
    put("kitchen/files/recipes.txt", "\n".join(book) + "\n")
    put("kitchen/files/pantry.txt", "".join(f"{R.randint(100, 90000)}{k} {i}\n" for i in items for k in ("", " g", " ml")))
    put("kitchen/args", "ready\n")


tracker(), sheet(), migrate(), kitchen()
