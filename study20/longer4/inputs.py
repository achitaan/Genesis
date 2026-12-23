"""Inputs for the fourth set of longer programs. compare.py runs each program on these and on damaged copies."""
import random


def cases():
    r = random.Random(40)
    out = []
    for make in (heap, kinship, automata, soundlaw):
        for n in (10, 30, 100, 300) * 6 + (1000, 1000):
            out.append((make.__name__, make(r, n)))
    return out


def odd(r, line):
    """Now and then a comment, an empty line or a malformed command."""
    k = r.randrange(60)
    words = line.split()
    if k == 0:
        return r.choice(["", "   ", "# note", " # note", "#", "what now"])
    if k == 1:
        return " ".join(words[:-1]) or "x"
    if k == 2:
        return line + " " + r.choice(["x", "7", "-"])
    if k == 3:
        words[r.randrange(len(words))] = r.choice(["Q", "0", "a1", "-", "toolongname", "99999999", "?", "007"])
        return " ".join(words)
    if k == 4:
        return "  " + "   ".join(words) + " "
    return line


def heap(r, n):
    blocks, pools, out = [f"{a}{b}" for a in "abcdefgh" for b in ("", "a", "xy")], ["main", "aux", "tiny", "z"], []
    for i in range(3):
        out.append(f"pool {pools[i]} {r.choice([40, 99, 400, 1000])} {r.choice(['first', 'best', 'worst', 'next'])}")
    b = lambda: r.choice(blocks)
    for _ in range(n):
        k = r.randrange(40)
        p = r.choice(pools[:3]) if r.randrange(12) else r.choice(pools)
        if k < 13:
            line = f"alloc {b()} {p} {r.randrange(1, r.choice([10, 40, 120]))}"
        elif k < 17:
            line = f"resize {b()} {r.randrange(1, 80)}"
        elif k < 20:
            line = f"free {b()}"
        elif k < 26:
            line = f"{r.choice(['link', 'link', 'link', 'unlink'])} {b()} {b()}"
        elif k < 29:
            line = f"{r.choice(['root', 'root', 'unroot'])} {b()}"
        elif k < 31:
            line = f"collect {p}"
        elif k < 32:
            line = f"compact {p}"
        elif k < 35:
            line = "undo"
        elif k < 37:
            line = f"map {p}"
        elif k < 39:
            line = "stats"
        else:
            line = f"pool {p} {r.randrange(1, 500)} {r.choice(['first', 'best', 'worst', 'next', 'last'])}"
        out.append(odd(r, line))
    return "\n".join(out + ["stats"] + [f"map {p}" for p in pools[:3]]) + "\n"


def kinship(r, n):
    out, year, titles = ["year 1000"], 1000, ["york", "kent", "bath", "fife"]
    people, dead, known = {}, set(), set()  # people: sex and birth year of everyone who was entered

    def fresh():
        return "".join(r.choice("abcdeklmnorst") for _ in range(r.randrange(2, 5 if n < 5000 else 8)))

    def some(sex=None):
        """Usually someone alive, old enough and entered lately."""
        good = [p for p, (s, born) in people.items() if p not in dead and year - born >= 16 and sex in (None, s)]
        return r.choice(good[-14:]) if good and r.randrange(12) else r.choice([*people, "nobody"])
    for i in range(min(8, 4 + n // 10)):
        x = fresh()
        people.setdefault(x, ("mf"[i % 2], 970 + i))
        out.append(f"founder {x} {people[x][0]} {people[x][1]}")
    couples = []
    for _ in range(n):
        k = r.randrange(40)
        new, ends = None, None
        if k < 5:
            later = year + r.randrange(0, 12 if n < 5000 else 2)  # years have at most four digits
            line = f"year {later if r.randrange(12) else year - 5}"
        elif k < 6 or n >= 5000 and len(people) - len(dead) < 40:
            new = fresh() if r.randrange(6) else some(), r.choice("mf"), year - r.randrange(-1, 30)
            line = "founder {} {} {}".format(*new)
            if new[2] > year:
                new = None
        elif k < 18:
            m, f = r.choice(couples[-6:]) if couples and r.randrange(5) else (some("f"), some("m"))
            new = fresh() if r.randrange(15) else some(), r.choice("mf"), year
            line = f"birth {new[0]} {new[1]} {m} {f}"
            if any(p in dead or p not in people or people[p][0] != sex or year - people[p][1] < 16 for p, sex in ((m, "f"), (f, "m"))):
                new = None
        elif k < 22:
            w, h = some("f"), some("m")
            couples.append((w, h))
            line = f"marry {w} {h}" if r.randrange(5) else f"marry {h} {some()}"
        elif k < 24:
            t = r.choice(titles)
            known.add(t)
            line = f"title {t} {some()} {r.choice(['elder', 'male', 'salic'])}"
        elif k < 26:
            ends = some()
            line = f"death {ends}"
        elif k < 28:
            line = f"abdicate {r.choice([*sorted(known), 'york'])}"
        elif k < 32:
            line = f"line {r.choice([*sorted(known), 'york'])} {r.choice([0, 1, 3, 10, 50])}"
        else:
            line = f"relation {some()} {some()}"
        final = odd(r, line)
        out.append(final)
        if final == line:
            if k < 5:
                year = max(year, int(line.split()[1]))
            if new and new[0] not in people:
                people[new[0]] = new[1:]
            if ends:
                dead.add(ends)
    return "\n".join(out) + "\n"


def automata(r, n):
    letters = r.choice(["ab", "ab", "abc", "ba", "x", "cab"])
    names, out = ["a", "b", "even", "p", "q", "lang"], []
    if r.randrange(5):
        out.append(f"alphabet {letters}")

    def regex(d=0):
        k = r.randrange(12) if d < 3 else r.randrange(5)
        if k < 4:
            return r.choice(letters)
        if k == 4:
            return r.choice([".", "_", f"[{r.choice(letters)}]", f"[^{r.choice(letters)}]"])
        if k < 8:
            return regex(d + 1) + regex(d + 1)
        if k == 8:
            return f"({regex(d + 1)}|{regex(d + 1)})"
        if k == 9:
            return regex(d + 1) + "|" + regex(d + 1)
        return f"({regex(d + 1)})" + r.choice(["*", "+", "?", "*", "{2}", "{0}", "{3}"])
    word = lambda: "".join(r.choice(letters if r.randrange(30) else "abz") for _ in range(r.randrange(6))) or "-"
    a = lambda: r.choice(names)
    for x in names[:4]:
        out.append(f"def {x} {regex(1)}")
    for _ in range(n // 2):
        k = r.randrange(40)
        if k < 9:
            x = regex(1)
            if r.randrange(6) == 0:
                i = r.randrange(len(x) + 1)
                x = x[:i] + r.choice(["(", ")", "*", "[", "]", "{", "|", "}", "{12}", "^", "z", "[^", "[]"]) + x[i:]
            line = f"def {a()} {x}"
        elif k < 13:
            line = f"let {a()} {r.choice(['not', 'reverse', 'star'])} {a()}" if r.randrange(2) else f"let {a()} {r.choice(['and', 'or', 'minus', 'then'])} {a()} {a()}"
        elif k < 18:
            line = f"show {a()}"
        elif k < 22:
            line = f"info {a()}"
        elif k < 27:
            line = f"test {a()} {word()}"
        elif k < 31:
            line = f"list {a()} {r.choice([0, 1, 5, 12])}"
        elif k < 35:
            line = f"compare {a()} {a()}"
        elif k < 39:
            line = f"nearest {a()} {word()}"
        else:
            line = f"alphabet {letters if r.randrange(3) else 'aa'}"
        out.append(odd(r, line))
    return "\n".join(out) + "\n"


def soundlaw(r, n):
    out = ["class V aeiou", "class S ptk", "class Z bdg", "language old", "language west old", "language east old", "language far west"]
    langs = ["old", "west", "east", "far", "new"]
    word = lambda: "".join(r.choice("ptkbdgsnlr") + r.choice("aeiou") + r.choice(["", "", "n", "s", "t"]) for _ in range(r.randrange(1, 4)))
    rules = [f"r{x}" for x in "abcdefghijkl"]
    side = lambda: "".join(r.choice(["V", "S", "Z", "a", "t", "n", "s"]) + r.choice(["", "", "", "?", "*"]) for _ in range(r.randrange(1, 3)))
    for _ in range(4 + n // 20):
        out.append(f"word {word()}")
    for _ in range(n):
        k = r.randrange(40)
        lang = r.choice(langs[:4]) if r.randrange(15) else "new"
        if k < 16:
            a, b = r.choice([("S", "Z"), ("Z", "S"), ("a", "e"), ("t", "s"), ("n", "0"), ("0", "e"), ("VS", "VZ"), ("s", "0"), ("V", "0"), ("sV", "VS"), ("tt", "t"), ("V", "S"), ("k", "Q"), ("0", "0"), ("aS", "Zu"), ("i", "ja")])
            left, right = (r.choice(["0", "0", side(), side()]) for _ in range(2))
            left = "#" + left.strip("0") if r.randrange(6) == 0 else left
            right = right.strip("0") + "#" if r.randrange(6) == 0 else right
            line = f"rule {lang} {r.choice(rules)} {a} {b} {left} {right}"
        elif k < 20:
            line = f"drop {lang} {r.choice(rules)}"
        elif k < 25:
            line = f"word {word()}"
        elif k < 32:
            line = f"derive {lang} {word()}"
        elif k < 35:
            line = f"table {lang}"
        elif k < 38:
            line = f"compare {lang} {r.choice(langs[:4])}"
        elif k < 39:
            line = f"class {r.choice('VSZQ')} {r.choice(['ptk', 'xyz', 'aa', 'mn'])}"
        else:
            line = f"language {r.choice(langs)} {r.choice(langs[:4])}"
        out.append(odd(r, line))
    return "\n".join(out) + "\n"
