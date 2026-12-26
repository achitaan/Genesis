"""Test inputs for the two series of changes: cases() gives (name, step, kind, text)."""
import random

STEPS = range(1, 9)
EXAMPLE = {}      # (name, step): the example of the request
EDGE = {}         # (name, step): a text written by hand for the errors and the corners


def _join(lines):
    return "\n".join(lines) + "\n"


def _corrupt(line, rng):
    """Damage one word of a line."""
    words = line.split(" ")
    spot = rng.randrange(len(words))
    action = rng.randrange(4)
    if action == 0:
        del words[spot]
    elif action == 1:
        words.insert(spot, rng.choice(["x", "7", "0", ","]))
    elif action == 2:
        words[spot] = rng.choice(["0", "?", "zz", "9999", "-3"])
    else:
        words[spot] = words[spot][:-1] + rng.choice("aZ3(%")
    return " ".join(words) or "x"


def _damage(lines, rng, chance):
    return [_corrupt(line, rng) if rng.random() < chance else line for line in lines]


# --------------------------------------------------------------- library
_PEOPLE = "anna bert carla dora emil finn gina hugo".split()
_NOUNS = "River Garden Winter House Stone Letter Island Forest Mirror Clock".split()
_WRITERS = "mann woolf lem shaw eco".split()
_LIBRARY_KINDS = ("novel", "guide", "film")


def _amount(rng, most):
    return "%d.%02d" % (rng.randint(0, most), rng.randint(1, 99)) if rng.random() < 0.7 else str(rng.randint(1, most + 1))


def _stock(rng, books, people, steps, calm):
    share = ["", "", ""]
    if 5 in steps and calm != 8:
        share = ["/%d" % rng.choice([3, 7, 14]), rng.choice(["", "/2", "/03"]), rng.choice(["", "/7"])]
    lines = ["kind novel %d %d 0.%02d%s" % (rng.randint(5, 20), rng.randint(0, 2), rng.randint(5, 60), share[0]),
             "kind guide 7 1 0.35" + share[1], "kind film 2 1 1" + share[2]]
    percent = 100 if calm in (5, 8) else rng.randint(20, 80)
    lines += ["group adult %d 100 %s" % (rng.randint(2, 6), _amount(rng, 9)), "group pupil %d %d %s" % (rng.randint(1, 4), percent, _amount(rng, 5))]
    for k in range(books):
        title = "%s %s %s" % (rng.choice(["The", "A", "My"]), rng.choice(_NOUNS), rng.choice(["of the ", "and the ", "without "]) + rng.choice(_NOUNS))
        writers = rng.sample(_WRITERS, rng.choice([1, 1, 2, 3]) if 2 in steps else 1)
        lines.append("book b%d %s %s %s %d %s" % (k, rng.choice(["novel", "novel", "guide", "film"]), "+".join(writers), _amount(rng, 30),
                                                  rng.choice([1, 1, 1, 2, 3]), title))
    return lines + ["member %s %s" % (who, rng.choice(["adult", "adult", "pupil"])) for who in people]


def _desk(rng, books, people, open_loans):
    """One command at the desk; open_loans has the loans that may be there."""
    word = rng.choice(["lend"] * 6 + ["return"] * 5 + ["extend"] * 2 + ["reserve"] * 3 + ["cancel", "pay", "pay"] + ["lost"] * (rng.random() < 0.3))
    who, what = rng.choice(people), "b%d" % rng.randrange(books)
    if word in ("return", "extend", "lost") and open_loans and rng.random() < 0.9:
        spot = rng.randrange(len(open_loans))
        who, what = open_loans[spot] if word == "extend" else open_loans.pop(spot)
    if word == "lend":
        open_loans.append((who, what))
    return "pay %s %s" % (who, _amount(rng, 3)) if word == "pay" else "%s %s %s" % (word, who, what)


def _library_change(rng, step, books, people, day):
    """One or more lines that use the change of this step."""
    who, book, kind = rng.choice(people), "b%d" % rng.randrange(books), rng.choice(_LIBRARY_KINDS)
    if step == 1:
        return rng.choice([["block %s %d" % (who, rng.randint(1, 9))]] * 3 + [["unblock " + who], ["blocked"], ["account " + who],
                          ["block %s %d" % (who, rng.randint(1, 9)), "reserve %s %s" % (who, book), "extend %s %s" % (who, book)]])
    if step == 2:
        return [rng.choice(["credit %s %s" % (book, rng.choice(_WRITERS + ["kidby"])), "author " + rng.choice(_WRITERS), "authors", "look " + book,
                            "advise " + who, "find " + rng.choice(_WRITERS)])]
    if step == 3:
        return rng.choice([["bill " + who], ["pay %s 0.%02d %s" % (who, rng.randint(1, 60), book)], ["waive %s %s" % (who, book)], ["bill " + who, "money"],
                           ["waive %s b%d" % (who, k) for k in range(books)], ["pay %s 0.10 b%d" % (who, k) for k in range(books)] + ["bill " + who]])
    if step == 4:
        return rng.choice([["undo"], ["undo"] * 3 + ["redo"] * 2, ["undo", "redo"], ["log"], ["redo"], ["undo", "undo", "lend %s %s" % (who, book), "redo"]])
    if step == 5:
        return rng.choice([["rates"], ["kind %s %d 1 0.%02d/%d" % (kind, rng.randint(2, 9), rng.randint(1, 99), rng.randint(1, 30))],
                           ["bill " + who, "money"], ["late"], ["account " + who]])
    if step == 6:
        return rng.choice([["block %s %d %s" % (who, rng.randint(1, 20), kind)]] * 3 + [["unblock %s %s" % (who, kind)], ["unblock " + who], ["blocked"],
                          ["account " + who], ["block %s %d" % (who, rng.randint(1, 6)), "blocked", "lend %s %s" % (who, book)]])
    if step == 7:
        first = rng.randint(1, day)
        return ["report %s %d %d" % (rng.choice(["members", "authors"]), first, first + rng.choice([0, 3, 9, 30, -1]))]
    return rng.choice([["dates weeks"], ["dates weeks"], ["dates numbers"], ["holiday w%d.%d" % (day // 7 + rng.randint(1, 3), rng.randint(1, 8))], ["undo", "log"],
                       ["calendar 9"], ["report members w1.1 w%d.7" % (day // 7 + 1)], ["bill " + who, "history " + who], ["undo"] * 4])


def _library(rng, steps, focus=0, calm=0):
    """steps: the changes that are used; focus: the one used most; calm: avoid what this change makes different."""
    books, people = rng.randint(4, 8), rng.sample(_PEOPLE, rng.randint(3, 6))
    lines, open_loans, day = _stock(rng, books, people, steps, calm), [], 1
    lines += ["weekday %d closed" % n for n in rng.sample(range(1, 8), rng.randint(0, 2))]
    lines += ["holiday %d" % rng.randint(2, 40) for _ in range(rng.randint(0, 3))]
    if focus == 8:
        lines.append("dates weeks")
    others = [step for step in steps if step != focus]
    if calm:
        others = [step for step in others if (calm, step) not in ((6, 1), (8, 4), (8, 5))]
    looks = ["look B", "account M", "history M", "late", "shelf", "popular 3", "find river", "find the g*", "find lem", "trail M M", "money", "authors", "kinds",
             "calendar 8", "copies B 1", "remove B 1"] + ["advise M"] * (calm != 2)
    for _ in range(rng.choice([35, 45, 55])):
        roll = rng.random()
        if focus and roll < 0.22:
            lines += _library_change(rng, focus, books, people, day)
        elif others and roll < (0.36 if focus else 0.28):
            lines += _library_change(rng, rng.choice(others), books, people, day)
        elif roll < 0.74:
            line = _desk(rng, books, people, open_loans)
            lines += [] if calm == 6 and line.startswith("lost") else [line]
        elif roll < 0.86:
            day += rng.choice([1, 1, 2, 3, 6, 6] + [17] * (focus > 2))
            lines.append("day %d" % day if focus != 8 or rng.random() < 0.5 else "day w%d.%d" % ((day - 1) // 7 + 1, (day - 1) % 7 + 1))
        else:
            line = rng.choice(looks)
            while "M" in line.split() or "B" in line.split():
                line = line.replace("M", rng.choice(people), 1).replace(" B", " b%d" % rng.randrange(books), 1)
            lines.append(line)
    day += 9
    lines += ["day %d" % day, "late", "shelf", "authors", "money", "history " + people[0]]
    if 3 in steps:
        lines += ["bill " + who for who in people[:3]]
    if 7 in steps:
        lines += ["report members 1 %d" % day, "report authors 1 %d" % day]
    return _join(_damage(lines, rng, 0.03))


# ---------------------------------------------------------------- rules
_WHO = "ada ben cy dot eli fay gus hal".split()
_SOURCES = "atlas post drivers".split()
_RELATIONS = [("likes", 2), ("knows", 2), ("older", 2), ("shy", 1), ("node", 1), ("star", 1), ("alone", 2), ("gap", 3), ("rank", 2), ("even", 1), ("half", 2)]
_LABELS = "social ages rest".split()


def _from(rng, steps, always=False):
    if 1 not in steps or (not always and rng.random() < 0.3):
        return ""
    return " from " + ", ".join(rng.choice(_SOURCES) for _ in range(rng.choice([1, 2, 2, 3]) if 5 in steps else 1))


def _rules_change(rng, step, steps, who, count, calm):
    """One or more lines that use the change of this step."""
    one, rel, source, n = rng.choice(who), rng.choice(_RELATIONS)[0], rng.choice(_SOURCES), rng.randint(1, count)
    if step == 1:
        lines = [["facts likes"], ["source " + source], ["fact likes(%s, %s)%s" % (one, rng.choice(who), _from(rng, steps, True)), "facts likes"]]
        return rng.choice(lines + ([] if calm == 5 else [["sources"], ["revoke " + source], ["fact likes(%s, _) from %s" % (one, source)]]))
    if step == 2:
        if calm == 7:
            return ["rules " + rel]
        what = rng.choice(["rule %d" % n, "rule %d" % n, "never %d" % rng.randint(1, 3)])
        return rng.choice([["off " + what]] * 3 + [["on " + what], ["off " + what, "relations", "on " + what], ["rules " + rel], ["off " + what, "check", "rules"]])
    if step == 3:
        return rng.choice([["fact age(%s, %d/%d), half(%s, -%d / 2)" % (one, rng.randint(1, 99), rng.randint(1, 6), one, rng.randint(0, 9))],
                           ["ask age(X, A), B is A / %d, C is A div %d, D is A mod 5" % (rng.randint(2, 6), rng.randint(0, 5))],
                           ["ask age(X, A), A > %d/%d" % (rng.randint(1, 90), rng.randint(0, 7))], ["facts half"], ["ask half(X, H), D is (H - 1/2) mod 1"],
                           ["why half(%s, %d/%d)" % (one, rng.randint(1, 60), rng.randint(1, 3))]])
    if step == 4:
        return rng.choice([["bin"], ["empty"], ["restore likes(_, %s), age(X, _)" % one], ["forget likes(%s, X)" % one, "bin"], ["restore node(X), likes(X, X)", "bin"],
                           ["drop rule %d" % n, "undrop rule %d" % n], ["undrop rule %d" % n], ["undrop never %d" % rng.randint(1, 4)]])
    if step == 5:
        return rng.choice([["forget likes(%s, _)%s" % (one, _from(rng, steps, True))], ["fact likes(%s, ben)%s" % (one, _from(rng, steps, True)), "facts likes"],
                           ["revoke " + source, "bin"], ["sources"], ["source " + source], ["forget age(_, _), node(%s) from %s" % (one, source), "restore age(X, A)"]])
    if step == 6:
        return ["audit"]
    if step == 7:
        label = rng.choice(_LABELS)
        what = rng.choice(["rule %d" % n, "rule %d" % n, "never %d" % rng.randint(1, 3)])
        return rng.choice([["label %s %s" % (what, label)]] * 3 + [["labels"], ["off " + label, "check"], ["on " + label], ["rules"], ["drop " + label, "labels"],
                          ["undrop " + what], ["off " + what, "on " + what], ["label %s -" % what], ["audit"]])
    return rng.choice([["guard on"], ["guard on"], ["guard off"], ["fact likes(%s, %s)" % (one, one)], ["never knows(X, X)"], ["fact age(%s, 1), node(%s)" % (one, one)],
                       ["suppose likes(%s, %s), age(%s, 2) then shy(X)" % (one, one, one)], ["forget likes(%s, _)" % one], ["off never 1", "on never 1"]])


def _rules(rng, steps, focus=0, calm=0):
    who = _WHO[:rng.randint(4, 7)]
    lines = []
    for _ in range(rng.randint(3, 6)):
        lines.append("fact " + ", ".join("likes(%s, %s)" % (rng.choice(who), rng.choice(who)) for _ in range(rng.randint(1, 4))) + _from(rng, steps))
    lines += ["fact " + ", ".join("age(%s, %s)" % (w, rng.choice(["%d", "%d/2"] if 3 in steps else ["%d"]) % rng.randint(1, 60)) for w in who) + _from(rng, steps),
              "fact " + ", ".join("node(%s)" % w for w in who)]
    pool = ["rule knows(X, Y) if likes(X, Y)", "rule knows(X, Y) if likes(Y, X), X != Y", "rule knows(X, Z) if knows(X, Y), likes(Y, Z)",
            "rule older(X, Y) if age(X, A), age(Y, B), A > B", "rule gap(X, Y, D) if older(X, Y), age(X, A), age(Y, B), D is A - B",
            "rule shy(X) if node(X), not likes(X, _)", "rule star(X) if node(X), not shy(X), not older(_, X)",
            "rule alone(X, Y) if node(X), node(Y), X < Y, not knows(X, Y), not knows(Y, X)",
            "rule oldest(X) if node(X), not older(_, X)", "rule rank(X, 1) if oldest(X)",
            "rule rank(Y, N) if rank(X, M), older(X, Y), N is M + 1, N <= %d" % rng.randint(2, 5),
            "rule half(X, H) if age(X, A), H is (A + 1) %s 2 * (3 - (A mod 2))" % ("*" if calm == 3 else rng.choice(["/", "/", "div"]) if 3 in steps else "/"),
            "rule even(X) if age(X, A), 0 is A mod 2",
            "rule odd(X) if age(X, _), not even(X)", "rule pair(X, Y) if odd(X), even(Y), knows(X, Y)",
            "rule likes(X, Y) if star(X), node(Y)", "rule shy(X) if alone(X, _), alone(_, X)"]
    chosen = pool[:6] + rng.sample(pool[6:], rng.randint(4, len(pool) - 6))
    if rng.random() < 0.7:
        rng.shuffle(chosen)
    lines += chosen
    lines += rng.sample(["never likes(X, X)", "never shy(X), star(X)", "never age(X, A), A < 5", "never gap(X, Y, D), D > 50", "never not star(ada)"], rng.randint(1, 4))

    def ground():
        rel, size = rng.choice(_RELATIONS)
        args = [rng.choice(who) for _ in range(size)]
        if rel in ("gap", "half") or (rel == "rank" and size == 2):
            args[-1] = str(rng.randint(1, 5))
        return "%s(%s)" % (rel, ", ".join(args))

    def conds():
        first = rng.choice([r for r in _RELATIONS if r[1] == 2])[0]
        text = "%s(%s, Y)" % (first, rng.choice(["X", "X", rng.choice(who)]))
        for _ in range(rng.randint(0, 3)):
            text += ", " + rng.choice(["node(Y)", "not likes(Y, _)", "Y != %s" % rng.choice(who), "age(Y, A)", "age(Y, B), C is B * %d - 7 mod B" % rng.randint(2, 9),
                                       "knows(Y, Z), Z > Y", "not shy(Y)", "Y >= %s" % rng.choice(who), "likes(_, Y)", "older(Z, Y), node(Z)"])
        return text

    lines += rng.choice([["rules"], ["relations"], ["rules", "relations"]])
    if focus == 7:
        lines += ["label rule %d %s" % (n, rng.choice(_LABELS)) for n in rng.sample(range(1, 11), 6)]
    if focus == 8:
        lines.append("guard on")
    others = [step for step in steps if step != focus]
    for _ in range(rng.randint(16, 26)):
        roll = rng.random()
        if focus and roll < 0.38:
            lines += _rules_change(rng, focus, steps, who, len(chosen), calm)
        elif others and roll < (0.55 if focus else 0.35):
            lines += _rules_change(rng, rng.choice(others), steps, who, len(chosen), calm)
        else:
            roll = rng.random()
            if roll < 0.25:
                lines.append("ask " + conds())
            elif roll < 0.33:
                lines.append("count %s by Y" % conds())
            elif roll < 0.55:
                lines.append("why " + ground())
            elif roll < 0.62:
                lines.append("suppose likes(%s, %s), age(zed, %d) then %s" % (rng.choice(who), rng.choice(who), rng.randint(1, 60), conds()))
            elif roll < 0.7:
                lines.append("facts " + rng.choice(_RELATIONS)[0])
            elif roll < 0.76:
                lines.append("check")
            elif roll < 0.82:
                lines.append("drop rule %d" % rng.randint(1, len(chosen)))
            elif roll < 0.9:
                lines.append("forget " + rng.choice(["likes(%s, _)" % rng.choice(who), "age(X, X)", "likes(X, X)", "node(%s)" % rng.choice(who)]))
            else:
                lines.append("fact likes(%s, %s)" % (rng.choice(who), rng.choice(who)) + _from(rng, steps))
    lines += ["why knows(%s, %s)" % (a, b) for a, b in [rng.sample(who, 2) for _ in range(2)]] + ["facts likes", "check", "relations"]
    if focus == 8:
        lines += ["guard off", "bin", "check"]
    return _join(_damage(lines, rng, 0.04))


# ---------------------------------------------------------------- by hand

EXAMPLE["library", 1] = """kind novel 5 1 0.50
group adult 3 100 20
book emma novel austen 9.99 1 Emma
book ulysses novel joyce 15 1 Ulysses
member anna adult
member bert adult
member carl adult
weekday 7 closed
lend carl emma
lend carl ulysses
reserve bert emma
reserve anna emma
reserve bert ulysses
blocked
day 5
return carl emma
block bert 4
block bert 2
blocked
account bert
lend bert emma
reserve bert nothing
reserve bert emma
unblock carl
block dora 5
block carl 366
day 7
block anna 4
day 8
lend anna ulysses
extend anna emma
unblock anna
extend anna emma
day 10
unblock anna
history anna
history bert
blocked
"""

EDGE["library", 1] = """kind novel 5 2 0.50
group adult 2 100 1
book emma novel austen 9.99 1 Emma
book mort novel pratchett 9 2 Mort
member anna adult
member bert adult
member carl adult
blocked x
block
block anna
block anna 0
block anna 366
block anna 5 5
block Anna 5
block dora 5
unblock
unblock dora
unblock anna
weekday 1 closed
block anna 007
blocked
unblock anna
unblock anna
lend bert emma
weekday 1 open
lend bert emma
lend anna mort
lend carl mort
reserve anna emma
reserve carl emma
reserve anna mort
block anna 365
block carl 1
look emma
extend anna mort
extend carl emma
lend anna mort
lend anna nope
reserve carl emma
reserve carl nope
cancel anna emma
day 2
extend carl mort
day 3
extend carl mort
reserve carl emma
return bert emma
block carl 1
history carl
block bert 1
block bert 3
block bert 2
day 4
blocked
day 5
return anna mort
pay anna 0.50
lost carl mort
account anna
account bert
day 8
day 370
blocked
"""

EXAMPLE["library", 2] = """kind novel 14 1 0.20
kind guide 7 0 0.35
group adult 5 100 5
book omens novel pratchett+gaiman 12 2 Good Omens
book mort novel pratchett 9 1 Mort
book stardust novel gaiman 11.50 1 Stardust
book maths guide adams+bryce+carr 20 1 Three Ways to Count
book again novel lem+eco+lem+eco 5 1 Twice
book omens novel eco+eco 5 1 Omens
book again opera lem+eco+eco 5 1 Twice
book again novel lem+Eco 5 1 Twice
book again novel a+b+c+d+e+f 5 1 Twice
book many novel a+b+c+d+e 5 1 Many Hands
member anna adult
member bert adult
advise anna
lend anna omens
lend bert omens
lend bert mort
day 5
return bert omens
advise anna
look maths
find gaiman
find br* count
credit mort simpson
credit mort pratchett
credit many f
credit none lem
author pratchett
author carr
author shaw
block anna 3
lend anna mort
authors
kinds
"""

EDGE["library", 2] = """kind novel 5 2 0.50
group adult 5 100 1
book emma novel austen 9.99 1 Emma
book emma novel austen+austen 9.99 1 Emma
book two opera a+b+b+a 9 1 Two
book two opera a+b 9 1 Two
book two novel +a 9 1 Two
book two novel a+ 9 1 Two
book two novel a++b 9 1 Two
book two novel a + b 9 1 Two
book two novel a+b+c+d+e+a 9 1 Two
book two novel a+b+c+d 9 2 Two of Them
book three novel c+d 7 1 Three *
credit two e
credit two e
credit two f
credit two e+f
credit two
credit nope f
credit three austen
author austen
author a+b
author z
author
author c
look two
find austen
find A b t*
find d three
find e*
member anna adult
member bert adult
advise anna
lend anna emma
advise anna
credit emma c
advise anna
lend bert two
advise anna
advise bert
trail anna bert
day 3
return bert two
lend anna two
lend anna three
advise anna
authors
kinds
popular 3
remove two 2
author c
credit three z
"""

EXAMPLE["library", 3] = """kind novel 5 1 0.50
kind film 2 0 1
group adult 3 100 20
group child 2 50 5
book emma novel austen 9.99 2 Emma
book omens novel pratchett+gaiman 12 1 Good Omens
book north film hitchcock 6 1 North by Northwest
member anna adult
member bert child
weekday 7 closed
lend anna emma
lend anna north
lend bert omens
bill anna
day 6
return anna north
money
day 8
return anna emma
bill anna
pay anna 4 emma
pay anna 1 nothing
pay anna 3.20
bill anna
pay anna 0.60 emma
waive anna north
waive anna emma
history anna
return bert omens
money
day 10
lend anna omens
lend anna north
lost anna north
day 14
waive anna north
day 38
lend anna emma
day 39
lend anna emma
return anna omens
pay anna 1 emma
pay anna 0.40
bill anna
lend bert omens
day 41
lend anna emma
"""

EDGE["library", 3] = """kind novel 2 2 0.50
group adult 5 100 50
group poor 5 0 0
book emma novel austen 9.99 2 Emma
book mort novel pratchett 1.20 1 Mort
book pyr novel pratchett 3 1 Pyramids
member anna adult
member bert adult
member carl poor
bill
bill dora
bill anna
waive anna emma
waive anna
waive dora emma
waive anna nope
pay anna 1 nope
pay anna 1 emma emma
pay anna 1 Emma
pay anna 0.00 emma
pay anna 1 emma
pay dora 1 nope
lend anna emma
lend anna mort
lend carl emma
lend bert pyr
day 7
bill anna
return anna emma
return anna mort
return carl emma
bill carl
lost bert pyr
waive bert pyr
day 8
lend anna emma
day 11
return anna emma
bill anna
pay anna 2.70
bill anna
pay anna 1.21 mort
pay anna 0.30 emma
bill anna
weekday 5 closed
day 12
pay anna 0.10 emma
waive anna emma
day 13
history anna
history bert
money
member bert poor
money
day 41
lend anna emma
return anna emma
day 42
lend anna emma
group adult 5 100 1
lend anna emma
group adult 5 100 0.10
lend anna emma
waive anna mort
lend anna emma
bill anna
waive anna emma
lend anna emma
money
"""

EXAMPLE["library", 4] = """undo
log
kind novel 5 1 0.50
group adult 3 100 20
book emma   novel austen+lem 9.99 1   Emma
member anna adult
member bert adult
lend anna emma
reserve bert emma
day 8
undo
account anna
undo
undo
log
look emma
redo
redo
redo
redo
day 4
return anna emma
block bert 5
undo
look emma
lend anna emma
redo
undo
lend bert emma
redo
history bert
day 20
return bert emma
pay bert 1
waive bert emma
undo
bill bert
undo
bill bert
credit emma eco
undo
look emma
redo
copies emma 1
undo
copies emma 1
remove emma 2
money
holiday 21
holiday 22
holiday 23
holiday 24
holiday 25
holiday 26
log
undo
holiday 27
redo
"""

EDGE["library", 4] = """undo now
redo
redo 1
log 5
log
find x
undo
kind novel 2 2 0.50
kind novel 2 2 0.50
group g 3 100 5
kind bad
book emma novel austen 9 1  Emma   by   Me
member anna g
member bert g
log
undo
undo
redo
nonsense
lend bert emma
block anna 0
look emma
redo
redo
lend anna emma
reserve bert emma
day 4
undo
undo
undo
day 3
redo
lend anna emma
reserve bert emma
day 9
extend anna emma
holiday 9
return anna emma
undo
return anna emma
undo
holiday 10
weekday 1 closed
weekday 1 open
weekday 2 closed
undo
undo
undo
undo
redo
undo
return anna emma
pay anna 0.50
waive anna emma
undo
undo
undo
history anna
money
copies emma 2
remove emma 3
undo
look emma
remove emma 3
copies emma 1
look emma
undo
copies emma 1
look emma
credit emma mann
undo
cancel bert emma
undo
account bert
lost anna emma
undo
account anna
unblock anna
block anna 3
unblock anna
undo
blocked
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
undo
log
redo
log
block bert 2
redo
undo
undo
"""

EXAMPLE["library", 5] = """rates
kind novel 5 1 0.50/3
kind film 2 0 1/0
kind film 2 0 1.5/3
kind film 2 0 1/04
kind map 3 2 0.90/1
rates
group adult 3 100 0.16
group child 2 33 5
rates
book emma novel austen 9.99 1 Emma
book omens novel pratchett+gaiman 0.40 1 Good Omens
book north film hitchcock 6 1 North by Northwest
member anna adult
member bert child
lend anna emma
lend bert north
lend anna omens
day 7
account anna
return anna emma
lend anna emma
late
return bert north
money
day 9
return anna omens
bill anna
pay anna 0.17 emma
pay anna 0.16 emma
bill anna
pay anna 0.41
pay anna 0.40
bill anna
pay bert 0.41
undo
bill bert
waive bert north
history bert
history anna
money
"""

EDGE["library", 5] = """rates 5
rates
kind a 2 1 1/
kind a 2 1 /3
kind a 2 1 1/100
kind a 2 1 1/3/4
kind a 2 1 1.234/3
kind a 2 1 10000/3
kind a 2 1 1/-3
kind a 2 1 0.01/7
kind b 2 1 9999.99/099
kind c 2 0 0/5
kind d 3 0 1.00/003
rates
group g 9 100 1
group h 9 33 0.33
group z 9 0 0
rates
book ab a x 5 2 Ab
book bb b x 50 2 Bb
book cc c x 5 2 Cc
book dd d x 5 3 Dd
member anna g
member bert h
member carl z
lend anna ab
lend bert ab
lend carl dd
lend anna cc
lend anna dd
lend bert dd
lend bert bb
day 5
return bert bb
return anna ab
return anna cc
account bert
late
return anna dd
return carl dd
bill anna
lend anna ab
lend bert cc
pay bert 16.82
pay bert 50
bill bert
pay anna 0.66
bill anna
day 6
return bert dd
bill bert
lend bert dd
pay bert 0.16 dd
pay bert 0.16 dd
pay bert 0.16
bill bert
lend bert dd
pay bert 0.17
bill anna
money
return bert ab
bill bert
history bert
waive bert ab
money
history bert
history anna
kind d 3 0 2/3
rates
"""

EXAMPLE["library", 6] = """kind novel 5 1 0.50/3
kind film 2 0 1
kind map 4 2 0.10
group adult 3 100 20
book emma novel austen 9.99 1 Emma
book mort novel pratchett 9 1 Mort
book north film hitchcock 6 2 North by Northwest
member anna adult
member bert adult
member carl adult
lend anna emma
lend bert north
reserve bert emma
block bert 3
block bert 1 novel
block bert 2
block bert 4 map
block bert 2 opera
blocked
account bert
lend bert mort
day 3
lend bert mort
unblock bert novel
lend anna mort
extend anna emma
day 5
lend bert mort
unblock bert map
unblock bert
day 20
return anna emma
reserve anna emma
lend anna north
lost anna north
undo
lost anna north
blocked
history anna
block anna 1 novel
block anna 3
block anna 5 map
unblock anna film
reserve anna emma
day 24
account anna
unblock anna
blocked
return bert north
history bert
"""

EDGE["library", 6] = """kind a 2 1 1/3
kind b 3 1 0.10
group g 9 50 50
book ab a x 5 1 Ab
book bb b x 50 1 Bb
member anna g
member bert g
block anna 3 c
block dora 3 c
block anna 3 a a
block anna 3 A
block anna 0 a
unblock anna c
unblock dora c
unblock anna a
unblock anna a a
unblock anna
block anna 3 a
unblock anna b
lend anna ab
lend anna bb
block anna 1 a
block anna 2
unblock anna a
lend anna bb
unblock anna a
unblock anna
lend anna bb
lend bert ab
block anna 1
block anna 1 b
block anna 2 a
block bert 1 b
reserve bert bb
reserve anna ab
blocked
extend anna bb
day 2
extend anna bb
reserve anna ab
day 3
reserve anna ab
block anna 5
day 14
return bert ab
account anna
day 15
undo
return anna bb
return bert ab
blocked
day 17
history anna
account bert
lend bert ab
lend bert bb
lost bert bb
unblock anna b
lend anna bb
day 18
lost anna bb
undo
blocked
redo
lost anna bb
blocked
day 60
"""

EXAMPLE["library", 7] = """kind novel 5 1 0.50/3
kind film 2 0 1
group adult 3 100 20
group child 2 50 20
book emma novel austen 9.99 1 Emma
book omens novel pratchett+gaiman 12 2 Good Omens
book north film hitchcock 6 2 North by Northwest
member anna adult
member bert child
member carl adult
report members 1 1
lend anna emma
lend anna omens
lend bert omens
report authors 1 01
report authors 2 9
day 7
return anna emma
return bert omens
pay anna 0.16
block carl 3
block carl 1
undo
lend carl emma
unblock carl
lend carl emma
undo
day 19
return anna omens
waive anna omens
day 20
lend bert north
lost bert north
report members 1 20
report members 7 7
report authors 1 20
credit omens kidby
report authors 7 19
report members 9 5
report kinds 5 9
report authors 21 9999
report members 21 30
"""

EDGE["library", 7] = """report
report members
report members 1
report members 1 0
report members 1 10000
report member 1 2
report members 5 4
report authors 05 004
report members 1 9999
report authors 1 9999
kind a 2 1 1/3
group g 9 100 50
book ab a x+y+z 5 3 Ab
book bb a x 50 1 Bb
member bert g
member anna g
member carl g
block carl 1
report members 1 1
report authors 1 1
unblock carl
report members 1 1
lend anna ab
lend bert ab
lend bert bb
extend anna ab
report members 1 1
undo
undo
report members 1 1
report authors 1 1
redo
day 3
undo
undo
lend bert bb
day 5
return bert ab
return bert bb
pay bert 1 bb
return anna ab
waive anna ab
report members 5 5
report authors 5 5
report authors 2 4
report members 2 4
report members 1 5
credit bb y
report authors 1 5
undo
report authors 1 5
lend carl bb
lost carl bb
report authors 5 6
report members 5 6
pay bert 0.33
report members 5 5
money
"""

EXAMPLE["library", 8] = """kind novel 5 1 0.50/3
group adult 3 100 20
group child 3 50 20
book emma novel austen 9.99 1 Emma
book omens novel pratchett+gaiman 12 2 Good Omens
member anna adult
member bert child
weekday 7 closed
holiday w2.1
holiday w02.03
dates weeks
calendar 6
lend anna emma
lend bert omens
reserve bert emma
undo
redo
day w1.7
lend anna omens
undo
log
day 7
day w2.8
day w0.1
day w1429.4
day w2.2
late
account anna
return anna emma
return bert omens
bill bert
block bert 3 novel
blocked
look emma
history bert
money
rates
report authors w1.1 w2.2
report members w2.2 w2.1
dates numbers
history anna
log
undo
undo
undo
blocked
dates months
"""

EDGE["library", 8] = """dates
dates week
dates weeks now
undo
kind a 2 1 1/3
kind b w1.1 1 1/3
group g 9 50 0.16
book ab a x+y 5 2 Ab
book bb a x 50 1 Bb
member anna g
member bert g
dates weeks
block anna w1.2
calendar 9
weekday w1 closed
holiday w1.0
holiday w1.8
holiday w001.007
holiday w1
holiday w1,3
holiday W1.3
holiday w1429.3
holiday w1429.4
holiday 9999
calendar 9
lend anna ab
lend bert ab
reserve anna bb
block bert 9
block bert 2 a
history bert
account bert
log
undo
undo
undo
undo
day 3
undo
undo x
log
redo
day 3
day w1.2
holiday w1.2
holiday w1.3
return anna ab
lend anna bb
extend anna bb
day w1.4
extend bert ab
undo
redo
extend bert ab
extend anna bb
return anna bb
lend anna bb
reserve bert bb
look bb
look ab
day w2.1
undo
return anna bb
return bert ab
bill anna
account bert
history anna
history bert
money
lend anna bb
pay anna 0.50
pay anna 0.33 bb
rates
late
report members w1.1 w9.1
report authors 1 w09.01
report authors w2.1 w1.7
report authors w2.8 w1.7
dates numbers
account bert
undo
account bert
day w8.1
lend bert bb
return bert bb
lend bert ab
blocked
dates numbers
blocked
lend bert ab
history bert
undo
undo
undo
undo
undo
dates weeks
lend bert ab
day w8.2
extend bert ab
history bert
"""

EXAMPLE["rules", 1] = """sources
fact road(aby, bex), road(bex, cole), toll(bex) from atlas
fact road(cole, dale), road(aby, bex) from drivers
fact from(aby) from from
fact road(dale, ely), road(5, -3)
rule way(X, Y) if road(X, Y)
rule way(X, Z) if way(X, Y), road(Y, Z)
sources
source atlas
facts road
facts way
why way(aby, dale)
fact toll(bex), road(dale, ely)
source atlas
revoke atlas
revoke atlas
source Atlas
facts from
fact road(bex, cole) from
fact road(bex, cole) from atlas drivers
fact road(bex, cole) by atlas
fact road(bex, X) from atlas
forget road(aby, bex) from drivers
suppose road(bex, cole) then way(aby, X)
revoke drivers
sources
ask road(X, Y)
"""

EDGE["rules", 1] = """source
source a b
source 5
source if
source a
sources now
sources
revoke
revoke A
revoke a
fact p(1), p(2), p(x) from a
fact p(1) from b
fact p(2)
fact p(3), q from a
fact p(3), from from b
fact from
fact from from
fact from from from from
fact p(4) from 5
fact p(4) from A
fact p(4) from if
fact p(4) from a, b
fact p(4), from a
fact p(4) from a from b
fact p(4 from a)
fact p(4, 5) from a
fact p(X) from a
fact p(-1), p(-1) from a
facts p
facts from
source a
source from
sources
rule r(X) if p(X), not s(X)
rule s(X) if p(X), X > 2
rule p(5) if q
rule from(X) if from, p(X)
never p(X) from a
why r(1)
why r(2)
why p(5)
why from(5)
fact p(5) from b
why p(5)
facts p
ask from
suppose p(9) from a then r(X)
suppose p(-9), p(1) then r(X)
revoke a
facts p
forget p(_), from
sources
revoke b
source from
relations
"""

EXAMPLE["rules", 2] = """fact road(aby, bex), road(bex, cole) from atlas
fact ferry(cole, dale)
rule way(X, Y) if road(X, Y)
rule way(X, Y) if ferry(X, Y)
rule way(X, Z) if way(X, Y), way(Y, Z)
rule stuck(X) if road(_, X), not way(X, _)
never way(X, X)
never stuck(X)
never ferry(X, dale), way(X, dale)
off rule 2
off never 3
off never 3
rules
check
ask way(aby, X)
why way(aby, dale)
rule ferry(X, Y) if road(X, Y), not stuck(X)
off rule 4
relations
on never 1
on rule 2
on never 3
check
why way(aby, dale)
rules ferry
rules river
rules Ferry
rules way ferry
drop never 2
drop rule 4
off rule 4
fact river(rhine)
rules river
"""

EDGE["rules", 2] = """off
off rule
off rule 0
off rules 1
off rule 1
on never 1
on rule 1
off rule 1 1
rules x
rules 5
rules if
rules
fact p(1), p(2), lone(1)
rule q(X) if p(X)
rule q(X) if p(Y), X is Y + 1
rule r(X) if p(X), not q(X)
rule r(X) if r(Y), X is Y + 1
relations
ask r(X)
off rule 4
ask r(X)
facts r
never r(X), not lone(X)
never not q(X)
never not q(9)
off never 2
check
off never 3
off never 1
on rule 4
check
on never 3
on rule 004
on rule 05
off rule 1
on rule 1
off rule 1
rule p(X) if r(X)
rules
rules p
rules r
rules lone
rules q
off rule 2
relations
why q(1)
why r(2)
count q(X) by X
suppose q(1) then r(X)
off rule 3
drop never 1
drop never 2
drop never 3
check
never not q(7)
off never 3
off never 4
check
rules q
on rule 1
drop rule 1
on rule 1
relations
rules p q
"""

EXAMPLE["rules", 3] = """fact size(box, 3/4), size(bag, -5 / 2), size(jar, 6/3), size(can, 2), size(cup, 10/04) from shop
fact size(lid, small), size(pot, 1/0)
fact size(lid, small), size(pot, 0/5)
facts size
ask size(X, S), S >= 6/8, S != 2
ask size(X, S), 5 > S, H is S / 2, D is S div 2, M is S mod 2, H > -1
ask X is -7 / 2, Y is -7 div 2, Z is -7 mod 2, V is 7 div -2
ask X is 7 / 2 mod 1, Y is 1 / 999999, Z is Y * 3
ask X is 1 / 999999 / 2
ask X is 5 div 0
ask X is 5, X = 5 / 0
ask X = 5 / 0
rule twice(X, T) if size(X, S), T is S * 2 + 1, T < 12/2
rule part(X, T) if size(X, S), S > 4/6, T is (S - 1) / (2 * 3) div 1 - S / 2 / 3
rule same(X, T) if size(X, S), T is S
rules
why twice(cup, 6)
why twice(bag, -4)
why twice(box, 5/2)
why same(box, 6/8)
why part(cup, -5/12)
off rule 2
relations
count size(X, S), H is S * 0 by H
count twice(X, T) by T
fact div(a)
facts div
facts mod
fact size(tub, div)
ask size(X, 1/X)
ask size(X, S), S/2 = 1
suppose size(tub, 1/3) then size(tub, X), Y is X * X
"""

EDGE["rules", 3] = """fact n(1/2), n(-1/2), n(- 3 / 6), n(4/2), n(0/7), n(-0/7), n(a), n(999999/2), n(1/999999)
fact n(1/1000000)
fact n(1/x)
fact n(1/-2)
fact n(1/0), n(
fact n(, 1/0)
fact n(1/00)
fact n(1/2/3)
fact n(1/2
fact n(1/
fact n(2), 1/0
facts n
ask n(X), X < 1/2
ask n(X), 1/2 <= X, X < 5
ask n(X), X = 7/14
ask n(X), X != 1/2, X >= a
ask 1/2 < 2/3, -1/2 > -2/3, 0/3 = 0
ask 1/2 is 1/2
ask n(X), Y is X * X
ask n(X), Y is X + X, Z is X - X, V is X * 2
ask n(X), Y is X / 3
ask n(X), Y is 1 / X
ask n(X), Y is 1 div X
ask n(X), Y is X mod (1 / 3)
ask n(X), Y is 999999 mod X
ask n(X), Y is X mod 0
ask n(X), Y is X div 0
ask n(X), 1 is X * 2
ask X is 1 / 1000, Y is X / 999, Z is X / 1000
ask X is 999999 / 999998, Y is X * X
ask X is 5 divide 2
ask X is 5 div
ask X is div
ask div(X)
fact n(div)
fact n(1) from div
source div
revoke div
why n(1/2)
why n(2/4)
why n(1/3)
rule h(X, Y) if n(X), Y is X / 2, Y > 1/1000
rule h(X, Y) if h(X, Z), Y is Z / 2, Y > 1/100
rule g(X) if n(X), n(Y), Y is X, X < 3/1
rule k(X, Y) if n(X), Y is (X - 1/2) * (X + 1) mod (X + 3) - (X div 2 div (1 + 1))
rule k(X, 6/4) if n(X), X = 10/20, not h(X, 2/4)
never h(X, 2/8)
rules
check
facts h
ask k(X, Y)
why h(1/2, 1/8)
why k(1/2, 3/2)
why k(-1/2, -1/4)
why g(-1/2)
why g(2)
count n(X), Y is X * 0 by Y
rule f(X) if f(Y), X is Y / 2
fact f(1)
count f(X), Y is 1 by Y
relations
"""

EXAMPLE["rules", 4] = """bin
fact road(aby, bex), road(bex, cole), road(cole, 7/2) from atlas
fact toll(bex), toll(cole)
rule way(X, Y) if road(X, Y)
rule free(X) if road(X, _), not toll(X)
rule toll(X) if way(X, 7/2)
never free(X), way(X, bex)
forget road(aby, _), toll(X)
bin
restore toll(cole), toll(7)
revoke atlas
bin
fact road(bex, cole)
bin
restore road(X)
restore road(cole, Y), river(Y)
restore road(X, Y), road(cole, Y)
facts road
off rule 1
drop rule 1
drop rule 2
drop never 1
rules
undrop rule 3
undrop rule 4
undrop rule 1
rules
check
rule road(X, X) if toll(X), not free(X)
undrop rule 2
drop rule 4
undrop rule 2
undrop rule 4
undrop never 1
on rule 1
check
restore road(
empty
empty
restore toll(X)
"""

EDGE["rules", 4] = """bin x
empty x
undrop
undrop rule
undrop rule 0
undrop fact 1
undrop rule 1
undrop never 1
restore
restore p
restore p,
restore p(X) if
bin
fact p(1), p(2), p(3/2), q(a, a), q(a, b) from s
fact p(4), z
restore p(1)
restore q(X)
forget p(X), p(1), z
forget q(X, X)
bin
restore q(X, X), p(2), p(2), p(_)
bin
facts p
facts q
source s
fact z
bin
revoke s
bin
fact p(1)
fact p(2) from t
restore p(_)
facts p
sources
source t
forget p(_)
fact p(1), p(A)
fact p(1), p(1, 1)
bin
empty
restore p(_)
bin
rule a(X) if p(X)
rule b(X) if p(X), not a(X)
rule c(X) if b(X)
drop rule 2
drop rule 3
off rule 1
drop rule 1
undrop rule 1
undrop rule 1
rule a(X) if c(X)
undrop rule 3
undrop rule 2
undrop rule 5
off rule 4
undrop rule 2
drop rule 4
undrop rule 2
undrop rule 4
rules
rule d(X) if c(X)
never a(X)
never b(X)
drop never 1
rules
undrop never 1
undrop never 1
undrop never 3
rules
fact p(7)
check
relations
"""

EXAMPLE["rules", 5] = """fact road(aby, bex), road(bex, cole), toll(bex, 5/2) from atlas, drivers, atlas
fact road(cole, dale), road(aby, bex) from post
fact road(aby, bex), road(ely, aby)
rule way(X, Y) if road(X, Y)
facts road
why way(aby, bex)
sources
source atlas
revoke atlas
facts road
forget road(aby, X), toll(_, _) from drivers, post
bin
forget road(X, Y), toll(X) from nobody
forget road(X, Y) from post, nobody, somebody
forget road(X, Y) from
forget road(X, Y) from post, 5
restore road(X, Y), toll(X, Y) from post
restore road(X, _), toll(bex, X)
facts road
fact road(ely, aby) from post
revoke post
fact road(aby, bex) from atlas
restore road(cole, dale)
bin
sources
forget road(_, _)
bin
"""

EDGE["rules", 5] = """fact p(1), p(2) from a, b
fact p(1) from a, a, c
fact p(3) from b,
fact p(3) from ,b
fact p(3) from b c
fact p(3) from b, C
fact p(3), p(4), p(X) from b
fact p(3), p(4)
facts p
sources
source c
source b
forget p(X) from d
forget p(X) from a, d, e
forget p(X, Y) from d
forget q(X) from d
forget p(X) from a,
forget p(9) from a
forget p(3), p(X), p(1) from a
facts p
fact p(4) from a
forget p(1) from c, a, c
bin
forget p(_), p(1) from a, b, c
bin
restore p(1) from a
restore p(1), p(X)
facts p
revoke a
revoke a
revoke b
bin
fact p(1)
fact p(2) from z
bin
restore p(X)
facts p
sources
fact p(3) from z
revoke z
bin
fact from(1), p(1) from from, a
source from
source a
forget from(1) from from
facts from
rule q(X) if p(X)
why q(1)
why from(1)
forget p(1)
fact p(1) from b
restore p(1)
facts p
"""

EXAMPLE["rules", 6] = """audit
fact road(aby, bex), road(bex, cole) from atlas, post
fact road(cole, dale), toll(cole), way(aby, bex) from atlas
fact road(dale, ely)
rule way(X, Y) if road(X, Y)
rule way(X, Z) if way(X, Y), road(Y, Z)
rule free(X) if road(X, _), not toll(X)
rule cheap(X, C) if free(X), C is 7 / 2
rule way(X, Y) if road(Y, X)
never way(X, X)
never not free(bex)
never toll(X), way(X, _)
audit
off rule 5
off never 2
forget road(_, ely), road(bex, _)
audit
drop never 1
drop rule 4
drop rule 1
revoke atlas
audit
restore road(X, Y)
undrop rule 1
audit
rule n(N) if n(M), N is M + 1
fact n(1) from atlas
audit
"""

EDGE["rules", 6] = """audit
audit now
fact p(1)
audit
forget p(1)
audit
fact p(1) from a
audit
forget p(1)
audit
empty
audit
never p(1)
never not p(1)
never p(X), p(Y)
audit
drop never 1
drop never 2
drop never 3
audit
fact stop from b
fact stop from c
fact n(1) from d
rule n(N) if n(M), not stop, N is M + 1
audit
revoke c
audit
fact stop
fact stop from c
audit
fact stop from c, d
fact other(1), other(3/2)
rule n(5) if n(1)
rule n(5) if n(1), stop
rule n(6) if n(5)
rule n(1) if stop
rule m(X) if n(X), not other(X)
audit
off rule 3
fact n(5) from d, e
audit
drop rule 3
drop rule 1
revoke d
audit
undrop rule 3
on rule 3
audit
forget stop, other(_)
audit
"""

EXAMPLE["rules", 7] = """labels
fact road(aby, bex), road(bex, cole), ferry(cole, dale) from atlas
rule way(X, Y) if road(X, Y)
rule way(X, Y) if ferry(X, Y)
rule way(X, Z) if way(X, Y), way(Y, Z)
rule far(X) if way(X, dale)
never far(aby)
never way(X, X)
label rule 2 sea
label rule 4 sea
label never 1 sea
label never 2 loops
label rule 3 loops
label rule 5 sea
label rule 1 rule
label rule 1 Sea
label sea
labels
why far(bex)
check
off sea
off sea
on rule 4
on rule 4
off river
off Sea
off
off rule 2 sea
rules
check
audit
label rule 3 -
label never 2 land
drop loops
drop sea
drop rule 3
labels
audit
undrop rule 4
undrop rule 2
labels
on sea
rules
label never 1 sea
"""

EDGE["rules", 7] = """label
label rule 1
label rule 1 a b
label rule 1 a
label never 1 -
label rul 1 a
label rule 0 a
label rule 1 --
label rule 1 5
label rule 1 never
label rule 1 div
labels a
labels
off a
on a
drop a
drop
drop rule 1
drop rule 1 1
drop rule x
fact p(1), p(2) from s
rule q(X) if p(X)
rule r(X) if p(X), not q(X)
rule p(X) if t(X)
never q(X)
never r(X), q(X)
label rule 1 a
label rule 3 a
label never 2 a
label never 1 b
label rule 2 -
labels
why q(1)
rules q
off a
off rule 1
off never 1
off a
check
rules
on a
on a
on b
on rule 1
off rule 2
drop a
drop a
labels
label rule 1 c
rule t(X) if r(X)
undrop rule 1
undrop rule 3
drop rule 4
undrop rule 3
undrop never 2
labels
label rule 1 b
label rule 3 -
label rule 3 -
labels
audit
drop b
audit
undrop never 1
on b
drop never 1
off b
off never 1
off rule 9
on rule 9
undrop a
relations
check
"""

EXAMPLE["rules", 8] = """fact boss(ann, bob), boss(bob, cy), pay(ann, 9/2), pay(bob, 3), pay(cy, 1) from office
rule above(X, Y) if boss(X, Y)
rule above(X, Z) if above(X, Y), boss(Y, Z)
rule top(X) if pay(X, _), not above(_, X)
never above(X, X)
never above(X, Y), pay(X, A), pay(Y, B), A <= B
never not top(ann)
label never 2 money
fact pay(cy, 4)
guard maybe
guard on
fact boss(cy, ann)
fact pay(bob, 5) from office
fact pay(bob, 4), club(bob)
relations
forget pay(cy, 4)
fact pay(cy, 4)
forget pay(ann, _), boss(X, Y)
off rule 3
never pay(X, A), A < 5/2
never pay(X, A), A > 5
off money
fact pay(bob, 5)
on never 2
rule n(N) if n(M), N is M + 1
fact n(1)
drop rule 4
suppose boss(cy, ann) then above(cy, X)
suppose boss(bob, dan) then above(ann, X), X > cy
forget pay(bob, 5)
on money
guard on
revoke office
guard off
revoke office
bin
guard on
rules
"""

EDGE["rules", 8] = """guard
guard on off
guard ON
guard off
guard on
guard on
fact n(1)
rule n(N) if n(M), N is M + 1
guard off
rule n(N) if n(M), N is M + 1
guard on
ask n(1)
guard off
drop rule 1
guard on
undrop rule 1
rule n(N) if n(M), N is M / 2
fact p(1), p(3/2) from a
never p(X), X > 2
never not p(1)
never q
label never 2 one
label never 3 b
fact p(5/2), p(3), x(1) from a
fact q from a, z
fact p(2)
fact p(X)
fact p(1, 2)
sources
relations
revoke a
revoke z
forget p(1) from a
forget p(1)
forget p(3/2) from a
rule q if p(X), X > 1
rule q if p(X), X > 5
drop rule 2
drop rule 3
fact p(1) from c
suppose p(7), p(8), q then p(X)
suppose p(1) then p(7)
suppose p(8) then p(X), Y is X * 2, not q
suppose n(1), n(2) then n(3)
guard off
revoke a
forget p(1)
fact p(9) from w
check
guard on
suppose p(9), p(1), p(7) then n(X)
fact p(8)
restore p(3/2)
restore p(1)
forget p(9)
undrop rule 9
empty
off one
forget p(1)
on one
fact p(1)
on one
on one
drop one
forget p(1)
undrop never 2
fact p(1)
undrop never 2
labels
never p(1)
never p(0)
label never 1 big
fact p(9)
drop big
fact p(9)
undrop never 1
never p(9)
never p(10)
rules
bin
relations
guard off
suppose q, p(12) then p(X)
rule n(N) if n(M), N is M + 1
suppose p(1) then p(1)
guard on
off rule 4
guard on
suppose n(2) then n(3)
on rule 4
rules
"""


def cases():
    """16 (name, step, kind, text) for each name and step; the same on every call."""
    result = []
    for name, make in (("library", _library), ("rules", _rules)):
        for step in STEPS:
            texts = [EXAMPLE[name, step], EDGE[name, step]]
            while len(texts) < 10:
                texts.append(make(random.Random("%s-%d-new-%d" % (name, step, len(texts))), list(range(1, step + 1)), step))
            result += [(name, step, "new", text) for text in texts]
            for k in range(6):
                rng = random.Random("%s-%d-old-%d" % (name, step, k))
                result.append((name, step, "old", make(rng, list(range(1, step)), 0, step if k < 4 else 0)))
    return result
