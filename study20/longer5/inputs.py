import random
import re
import datetime

HAND = {}

HAND["almanac"] = ["""\
list
day 2024-02-29
next 2024-01-01 00:00 5

add gym 2024-01-31 18:30 060 monthly:1 4
  add   club 2024-01-30 19:00 90   nth:01 3
add nap 2024-02-28 23:30 999 daily:2 5
add trip 2024-02-29 08:00 45 once 9
add team 2024-01-01 09:00 30 weekly:2 10
list
day 2024-02-29
day 2024-03-01
day 2024-01-31
next 2024-01-01 00:00 999
next 2024-01-31 18:30 2
clash gym nap
clash gym club
clash trip nap
gap 2024-02-28 2024-03-08 480
gap 2024-02-29 2024-02-29 900
busy 2024-01-01 2024-12-31
busy 2024-02-29 2024-02-29
skip trip 2024-02-29
list
drop trip
list
""", """\
add a 2024-01-01 10:00 60 daily:1 3
fly a
Add b 2024-01-01 10:00 60 daily:1 3
add
add b 2024-01-01 10:00 60 daily:1
list all
drop
add B 2024-02-30 10:00 60 daily:1 3
add abcdefghi 2024-01-01 10:00 60 once 1
add b 2023-02-29 25:00 0 x 0
add b 2100-01-01 10:00 60 once 1
add b 1999-12-31 10:00 60 once 1
add b 2024-1-01 10:00 60 once 1
add b 2024-01-01 24:00 60 once 1
add b 2024-01-01 9:00 60 once 1
add b 2024-01-01 09:60 60 once 1
add b 2024-01-01 09:00 0 once 1
add b 2024-01-01 09:00 1000 once 1
add b 2024-01-01 09:00 0060 once 1
add b 2024-01-01 09:00 +60 once 1
add b 2024-01-01 09:00 60 once:1 1
add b 2024-01-01 09:00 60 daily 1
add b 2024-01-01 09:00 60 weekly:0 1
add b 2024-01-01 09:00 60 yearly:1 1
add b 2024-01-01 09:00 60 daily:1 000
add a 2024-01-01 10:00 60 daily:1 3
drop b
skip b 2024-01-01
skip a 2024-01-04
skip a 2024-01-02
skip a 2024-01-02
move a 2024-01-02 2024-01-03 11:00
move a 2024-01-01 2024-01-03 11:00
move a 2024-01-01 2024-01-01 11:00
move a 2024-01-01 2024-01-02 23:45
move b 2024-01-01 2024-01-02 23:45
move a 2024-01-01 2024-01-02
day 2024-01-02
day 2024-01-03
gap 2024-01-02 2024-01-01 5
busy 2024-01-02 2024-01-01
gap 2024-01-02 2024-01-01 0
clash a a
clash b b
clash a b
clash b c
next 2024-01-03 10:01 1
next 2024-01-03 10:00 1
list
""", """\
add late 2099-12-30 22:00 300 daily:1 10
add leap 2096-02-29 12:00 10 monthly:12 5
add fifth 2099-01-29 07:05 15 nth:1 20
add far 2090-05-31 00:00 1 weekly:52 999
add long 2000-01-01 00:00 999 daily:1 999
add wall 2000-01-01 16:39 441 daily:1 5
list
day 2099-12-31
gap 2099-12-31 2099-12-31 999
gap 2000-01-01 2000-01-05 1
gap 2000-01-01 2000-01-06 1
gap 2000-01-01 2000-01-06 441
busy 2000-01-01 2000-01-05
busy 2000-01-01 2099-12-31
clash long wall
next 2099-06-01 00:00 30
move late 2099-12-31 2099-12-29 23:59
day 2099-12-30
day 2099-12-29
drop long
drop long
clash late leap
"""]

HAND["poly"] = ["""\
list
show 0

   show 3*z - x^2*y - 1
show -x^2
show 2*-x
show --x - -1
show x*y+x*z+y*z+x+y+z+x^2+y^2+z^2
show (x+1)^3-(x-1)^3
show 5003*x + 5004*y + 10007*z + 10008
show 999999999
show 2^999999999
show 0^0 + (x+y)^0
let A = (x + y)^2
let B=x-y
let A = A - 4*x*y
let Z = 7
list
show A*B
diff x A*B*z
diff y 5
diffx A
diff xy
put x A ; y + 1
put y x*y^2 + y ; 0
div A ; B
div x^2*y + x*y^2 + y^2 ; x*y - 1
div 3 ; 2
div x ; x^2
div 0 ; x
gcd x x^2 - 1 ; 2*x^2 + 4*x + 2
gcd z 0 ; 0
gcd z 0 ; 5
gcd y y^3 ; 0
roots x (x-1)^2*(x+1)*x^3
roots y 0
roots y 5
roots z z^2 + 1
info A
info 0
info z^3*x + 4
info 12
drop B
list
""", """\
poly
show(x)
SHOW x
show
show x +
show +x
show 2x
show x y
show x^y
show x^-2
show x^2^3
show (x
show x)
show ()
show a
show x.y
show 1234567890
show x^1234567890
show x ; y
let a = 3
let x = 3
let AB = 3
let A 3
let A =
let A = 3 = 3
let A = B
let A = x^21 + B + C
list all
diff x^2
diff A x
diff x
put x x
put x x ; y ; z
put 3 x ; y
div x
div x ; 0
div x^21 ; 0
div Q ; 0
gcd x y ; x
gcd x x^30 ; y
gcd x x ; y - y + x
roots x y
roots x x*y - y*x + x
roots x
roots A
drop
drop x
drop A
drop A B
info
info x x
show x^20
show x^21
show x^20*x - x^21
show 0*x*x^20
show x*x^20*0
show (x^4+1)^6 - (x^4+1)^6
let P = x^10*y + x
put x P ; y^2
put x x^10 ; y^2
put x P ; 0
put x x^11 - x^10 ; z^2 + y
put x x^3 ; W
list
"""]

HAND["ballot"] = ["""\
ballots
first
score
knockout
beats
seats 1
stand ana
stand bob
  stand   cyd
stand dee
first
score
beats
knockout
seats 2

vote 42 ana bob cyd dee
vote 26 bob cyd dee ana
vote 0015 cyd dee bob ana
vote 17 dee cyd bob ana
vote 3 ana
ballots
first
score
knockout
beats
compare ana bob
compare dee ana
seats 1
seats 2
seats 3
seats 4
withdraw bob
ballots
compare ana cyd
first
seats 1
stand bob
ballots
score
amend 005 bob dee
spoil 4
ballots
vote 1 dee
ballots
beats
seats 2
""", """\
elect ana
Stand ana
stand
stand ana bob
stand Ana
stand abcdefghijk
stand ana
stand ana
withdraw bob
withdraw
seats 2
seats 0
seats 10000
seats x
seats
compare ana ana
compare bob bob
compare ana bob
compare ana
stand bob
vote 3
vote 0 ana
vote 12345 B
vote -1 ana
vote 3 ana B0b
vote 3 ana zed ana yan
vote 3 ana bob bob ana
vote 3 ana bob
amend 2 zed
amend 1 zed
amend 1 ana ana
amend 0 ana
amend 1
amend 1 bob ana
spoil 2
spoil 1
spoil 1
spoil one
first x
ballots x
score
vote 5 bob
withdraw ana
withdraw bob
ballots
first
beats
amend 2 bob
""", "".join("stand c%s\n" % c for c in "abcdefghijklmnopqrstu") + """\
stand ca
vote 9999 ca cb cc cd ce cf cg ch ci cj ck cl cm cn co cp cq cr cs ct
vote 9999 ct cs cr cq cp co cn cm cl ck cj ci ch cg cf ce cd cc cb ca
vote 7 ck ca
first
score
knockout
beats
seats 5
withdraw ca
stand cu
seats 20
"""]

HAND["tiles"] = ["""\
players
board
undo
player ann
player bob
players
word cat
word at
word cats
word scat
word tea
word ate
give ann tac
give ann s?ea
try ann F6 across cat
best ann
lay ann E6 across cat
board
players
best ann
lay ann H6 down scat
give bob ate?
best bob
lay bob E7 across ate
try bob G5 down ate
take ann s
give ann aeiou
board
undo

undo
undo
board
players
ban cats
best bob
""", """\
play ann
word
word a
word abcdefghijkl
word Cat
word cat
word cat
word tab
word cab
ban dog
ban do9
player Ann
player abcdefghi
player ann
player ann
player ann bob
give ann
give Ann !
give ann abcdefgh
give ann ab!
give bob ab
give ann cattab
give ann xy
give ann x
take ann xy
take ann ?
take ann x
take bob x
best bob
best
board now
lay ann F6 across
lay ANN F6 across cat
lay ann L6 across cat
lay ann F12 across cat
lay ann F06 across cat
lay ann f6 across cat
lay ann F6 left cat
lay ann F6 down c
lay bob F6 down dog
lay ann F6 down dog
lay ann J6 across cat
lay ann F10 down cat
lay ann F7 across cat
try ann F6 across cat
lay ann F6 across cat
lay ann I6 across cat
lay ann F7 down cat
lay ann F6 across cab
lay ann F6 across cat
lay ann A1 across tab
lay ann F7 across tab
try ann F7 across cab
lay ann H6 down tab
players
give ann xyzqxy
undo
take ann xyzqxy
undo
undo
""", """\
player zoe
word quizzes
word banking
word seabanking
word kings
word on
word no
give zoe quizze?
lay zoe C6 across quizzes
board
players
give zoe banking
best zoe
take zoe g
try zoe D7 across banking
give zoe s
word is
word in
best zoe
undo
players
""", "player ann\nplayer bob\n" + "".join(
    "word %s\n" % (a + b) for a in "abcdefgh" for b in "ijklmnop") + """\
ban ai
word zz
word zy
give ann abcdijk
best ann
give bob ??
best bob
lay bob F6 down cj
best ann
players
board
"""]


# ------------------------------------------------------------- generators

def gen_almanac(r):
    n = r.randint(20, 200)
    names = ["gym", "nap", "tea", "club", "band", "choir", "market", "yoga",
             "bath", "walk", "debate", "vet"]
    base = datetime.date(r.choice([2000, 2023, 2024, 2057, 2099]),
                         r.choice([1, 1, 2, 10, 12]), r.randint(1, 28))
    span = r.choice([20, 60, 200])
    known = {}
    out = []

    def d(day):
        if day.year > 2099:
            day = datetime.date(2099, 12, 31)
        return day.isoformat()

    def rnd():
        return base + datetime.timedelta(days=r.randint(0, span))

    def tm():
        return "%02d:%02d" % (r.randint(0, 23), r.choice([0, 0, 15, 30, 45, r.randint(0, 59)]))

    def some():
        if known and r.random() < 0.95:
            return r.choice(sorted(known))
        return r.choice(names)

    def adding():
        free = [x for x in names if x not in known]
        name = r.choice(free) if free and r.random() < 0.95 else r.choice(names)
        kind = r.choice(["once", "daily", "daily", "weekly", "weekly", "monthly", "nth"])
        start = rnd()
        if kind == "monthly" and r.random() < 0.5:
            start = datetime.date(start.year, r.choice([1, 3, 5, 12]), r.choice([29, 30, 31]))
        k = r.choice([1, 1, 2, 3, r.randint(1, 20)])
        count = r.choice([1, 5, 10, 30, r.randint(1, 60)])
        if name not in known:
            known[name] = (start, kind, k, count)
        out.append("add %s %s %s %d %s %d" % (
            name, d(start), tm(), r.choice([15, 30, 45, 60, 90, 120, 480, r.randint(1, 999)]),
            kind if kind == "once" else "%s:%d" % (kind, k), count))

    def date_of(name):
        if name not in known or r.random() < 0.1:
            return rnd()
        start, kind, k, count = known[name]
        i = r.randint(0, min(count, 6) - 1)
        if kind == "daily":
            return start + datetime.timedelta(days=i * k)
        if kind == "weekly":
            return start + datetime.timedelta(days=7 * i * k)
        return start

    for _ in range(r.randint(2, 5)):
        adding()
    while len(out) < n:
        x = r.random()
        if x < 0.14:
            adding()
        elif x < 0.17:
            name = some()
            known.pop(name, None)
            out.append("drop " + name)
        elif x < 0.27:
            name = some()
            out.append("skip %s %s" % (name, d(date_of(name))))
        elif x < 0.40:
            name = some()
            out.append("move %s %s %s %s" % (name, d(date_of(name)), d(rnd()), tm()))
        elif x < 0.55:
            out.append("day " + d(rnd()))
        elif x < 0.65:
            out.append("next %s %s %d" % (d(rnd()), tm(), r.randint(1, 8)))
        elif x < 0.74:
            out.append("clash %s %s" % (some(), some()))
        elif x < 0.82:
            a = rnd()
            out.append("gap %s %s %d" % (d(a), d(a + datetime.timedelta(days=r.randint(0, 6))),
                                         r.choice([30, 120, 600, 900, r.randint(1, 999)])))
        elif x < 0.90:
            a = rnd()
            b = a + datetime.timedelta(days=r.randint(0, 40)) if r.random() < 0.9 else rnd()
            out.append("busy %s %s" % (d(a), d(b)))
        elif x < 0.94:
            out.append("list")
        elif x < 0.95:
            out.append(r.choice(["", "   "]))
        else:
            out.append(r.choice([
                "day 2023-02-29", "day 2024-13-01", "skip Gym 2024-01-01", "remove gym",
                "next 2024-01-01 12:60 3", "next 2024-01-01 12:00 0", "clash gym", "day",
                "add gym 2024-01-01 10:00 30 hourly:2 5", "add gym 2024-01-01 10:00 30 daily: 5",
                "gap 2024-05-02 2024-05-01 30", "  list  ", "day 2024-00-10"]))
    return out


class Degree:
    """Upper bound for the degree of a generated expression."""

    def __init__(self, n):
        self.n = self.top = n

    def _with(self, n, *others):
        d = Degree(n)
        d.top = max([n, self.top] + [o.top for o in others])
        return d

    def __add__(self, o):
        return self._with(max(self.n, o.n), o)

    __sub__ = __add__

    def __mul__(self, o):
        return self._with(self.n + o.n, o)

    def __neg__(self):
        return self

    def __pow__(self, e):
        return self._with(self.n * e)


def degree(text, stored):
    code = re.sub(r"(\^?)\s*(\d+)", lambda m: "**" + m.group(2) if m.group(1) else "Z", text)
    env = {k: Degree(v) for k, v in stored.items()}
    env.update(x=Degree(1), y=Degree(1), z=Degree(1), Z=Degree(0))
    return eval(code, {"__builtins__": {}}, env)


def gen_poly(r):
    n = r.randint(20, 160)
    stored = {}
    out = []

    def atom(vs, depth):
        x = r.random()
        if depth > 0 and x < 0.25:
            return "(" + expr(vs, depth - 1) + ")"
        if x < 0.40 and stored and vs == "xyz":
            return r.choice(sorted(stored))
        if x < 0.62:
            return str(r.choice([0, 1, 2, 3, 5, 7, 12, 5003, 5004, 10006, 10007, r.randint(1, 99999)]))
        return r.choice(vs)

    def factor(vs, depth):
        s = atom(vs, depth)
        if r.random() < 0.35:
            s += "^" + str(r.choice([0, 1, 2, 2, 2, 3, 3]))
        if r.random() < 0.1:
            s = "-" + s
        return s

    def expr(vs, depth=2, most=20):
        while True:
            s = build(vs, depth)
            if len(s) < 90 and (degree(s, stored).top <= most or r.random() < 0.02):
                return s

    def build(vs, depth):
        s = ""
        gap = r.choice(["", " "])
        for i in range(r.randint(1, 4)):
            if i:
                s += gap + r.choice("+-") + gap
            s += "*".join(factor(vs, depth) for _ in range(r.randint(1, 3)))
        return s

    def product(v, r2):
        parts = []
        for _ in range(r2.randint(1, 4)):
            p = "(%s%s%d)" % (v, r2.choice("+-"), r2.randint(0, 12))
            if r2.random() < 0.3:
                p += "^%d" % r2.randint(2, 3)
            parts.append(p)
        if r2.random() < 0.3:
            parts.append("(%s^2+%d)" % (v, r2.randint(1, 9)))
        return "*".join(parts)

    while len(out) < n:
        x = r.random()
        v = r.choice("xyz")
        if x < 0.22 or len(out) < 3:
            name = r.choice("ABCDEFGH")
            line = "let %s = %s" % (name, expr("xyz", 1, 5) if r.random() < 0.6 else
                                    "%d*%s - %s^2 + %d" % (r.randint(1, 50), r.choice("xyz"),
                                                          r.choice("xyz"), r.randint(0, 50)))
            stored[name] = min(20, degree(line.split("=")[1], stored).top)
        elif x < 0.36:
            line = "show " + expr("xyz", 3)
        elif x < 0.45:
            line = "diff %s %s" % (v, expr("xyz"))
        elif x < 0.55:
            line = "put %s %s ; %s" % (v, expr("xyz", 1, 6), expr("xyz", 0, 3))
        elif x < 0.66:
            b = "%s + %d" % (r.choice(["x", "y^2", "x*y", "3*x*z", "2*x - z"]), r.randint(0, 9))
            if r.random() < 0.3:
                b = expr("xyz", 0)
            line = "div %s ; %s" % (expr("xyz"), b)
        elif x < 0.74:
            common = product(v, r)
            line = "gcd %s %s*%s ; %s*%s" % (v, common, product(v, r), common, product(v, r))
            if r.random() < 0.15:
                line = "gcd %s %s ; %s" % (v, expr(v), expr("xyz", 0))
        elif x < 0.83:
            line = "roots %s %s" % (v, r.choice([product(v, r), expr(v, 1), "%s^2 - %d" % (v, r.randint(1, 10006)),
                                                 "%s^%d - 1" % (v, r.randint(1, 20))]))
        elif x < 0.88:
            line = "info " + expr("xyz")
        elif x < 0.90:
            name = r.choice("ABCDEFGH")
            stored.pop(name, None)
            line = "drop " + name
        elif x < 0.93:
            line = "list"
        elif x < 0.94:
            line = r.choice(["", "  "])
        else:
            line = r.choice(["show x^21", "show (x+y)^11*(x-y)^11", "show 3x", "show (x+1", "let K = K",
                             "div x ; x - x", "gcd x x*y ; x", "roots x x + z", "eval x", "put x x^9 ; y^3",
                             "list A", "diff A x", "show x**2", "drop K", "info", "show W + x^30",
                             "show (x+y+z+1)^12"])
        if len(line) <= 200:
            out.append(line)
    return out


def gen_ballot(r):
    n = r.randint(20, 180)
    names = ["ana", "bob", "cyd", "dee", "eve", "fay", "gus", "hal", "ivy", "jon"]
    up = []
    count = 0
    out = []
    limit = r.randint(3, 10)

    def ranking():
        k = r.randint(1, len(up))
        pool = list(up)
        if r.random() < 0.5:
            pool.sort()
            i = r.randrange(len(pool))
            pool = pool[i:] + pool[:i]
        else:
            r.shuffle(pool)
        return pool[:k]

    def ballot():
        return r.randint(1, count) if count and r.random() < 0.95 else count + 1

    for name in r.sample(names[:limit], min(limit, r.randint(3, 6))):
        up.append(name)
        out.append("stand " + name)
    while len(out) < n:
        x = r.random()
        if (x < 0.40 or len(out) < 12) and up:
            count += 1
            out.append("vote %d %s" % (r.choice([1, 2, 3, 5, 10, r.randint(1, 60), r.randint(1, 9999) if r.random() < 0.1 else 4]),
                                       " ".join(ranking())))
        elif x < 0.45:
            free = [c for c in names[:limit] if c not in up]
            if free:
                name = r.choice(free)
                up.append(name)
                out.append("stand " + name)
        elif x < 0.48:
            if len(up) > 1:
                name = r.choice(up)
                up.remove(name)
                out.append("withdraw " + name)
        elif x < 0.52 and up:
            out.append("amend %d %s" % (ballot(), " ".join(ranking())))
        elif x < 0.55:
            out.append("spoil %d" % ballot())
        elif x < 0.58:
            out.append("ballots")
        elif x < 0.64 and len(up) > 1:
            out.append("compare %s %s" % tuple(r.sample(up, 2)))
        elif x < 0.69:
            out.append("first")
        elif x < 0.74:
            out.append("score")
        elif x < 0.79:
            out.append("knockout")
        elif x < 0.84:
            out.append("beats")
        elif x < 0.94:
            out.append("seats %d" % r.randint(1, max(1, len(up) - 1)))
        elif x < 0.95:
            out.append(r.choice(["", "  "]))
        else:
            some = r.choice(up)
            out.append(r.choice([
                "stand " + some, "vote 3 %s zed" % some, "vote 2 %s %s" % (some, some), "vote 0 " + some,
                "seats 15", "withdraw zed", "compare %s %s" % (some, some), "vote 5", "tally",
                "amend 999 " + some, "spoil 0", "stand X", "compare %s zed" % some, "spoil 9999",
                "seats", "  beats  "]))
    return out


GAME_WORDS = ["at", "ta", "an", "in", "on", "no", "to", "it", "is", "as", "so", "ten", "net", "tone",
              "note", "stone", "rain", "train", "strain", "tea", "seat", "east", "nest", "sent", "quiz",
              "jazz", "box", "fox", "kite", "like", "bike", "dog", "god", "good", "wind", "window", "code",
              "deco", "moon", "melon", "lemon", "grape", "page", "yarn", "vine", "hive", "ozone", "tax",
              "exit", "notations", "resident"]


def gen_tiles(r):
    n = r.randint(25, 200)
    vocab = r.sample(GAME_WORDS, r.randint(18, 40))
    for w in ("stone", "tea", "at"):
        if w not in vocab:
            vocab.append(w)
    players = r.sample(["ann", "bob", "cat", "dan"], r.randint(1, 3))
    racks = {p: "" for p in players}
    grid = {}
    history = []
    out = ["player " + p for p in players] + ["word " + w for w in vocab]
    n = min(200, max(n, len(out) + 15))

    def cells(c, row, down, w):
        return [(c, row + i) if down else (c + i, row) for i in range(len(w))]

    def plan():
        # A quiet placement: it never touches other words side by side.
        for _ in range(60):
            w = r.choice(vocab)
            down = r.random() < 0.5
            i = r.randrange(len(w))
            if grid:
                c, row = r.choice(sorted(grid))
                if grid[(c, row)] != w[i]:
                    continue
            else:
                c, row = 6, 6
            c, row = (c, row - i) if down else (c - i, row)
            put = cells(c, row, down, w)
            dc, dr = (0, 1) if down else (1, 0)
            if c < 1 or row < 1 or put[-1][0] > 11 or put[-1][1] > 11:
                continue
            if (c - dc, row - dr) in grid or (put[-1][0] + dc, put[-1][1] + dr) in grid:
                continue
            fresh = [(q, ch) for q, ch in zip(put, w) if q not in grid]
            if not fresh or len(fresh) > 7:
                continue
            if any(grid.get(q, ch) != ch for q, ch in zip(put, w)):
                continue
            if any((q[0] + dr, q[1] + dc) in grid or (q[0] - dr, q[1] - dc) in grid for q, _ in fresh):
                continue
            return w, "%s%d" % (chr(64 + c), row), "down" if down else "across", fresh
        return None

    while len(out) < n:
        x = r.random()
        p = r.choice(players)
        if x < 0.34:
            move = plan()
            if move is None:
                out.append("best " + p)
                continue
            w, square, way, fresh = move
            left = racks[p]
            need = ""
            for _, ch in fresh:
                if ch in left:
                    left = left.replace(ch, "", 1)
                else:
                    need += "?" if r.random() < 0.15 else ch
            if len(racks[p]) + len(need) > 7:
                out.append("take %s %s" % (p, racks[p]))
                need = "".join(ch for _, ch in fresh)
                racks[p] = left = ""
            if need:
                out.append("give %s %s" % (p, need))
            if r.random() < 0.3:
                out.append("try %s %s %s %s" % (p, square, way, w))
            out.append("lay %s %s %s %s" % (p, square, way, w))
            history.append((p, fresh, racks[p] + need))
            racks[p] = left
            grid.update(fresh)
        elif x < 0.46:
            room = 7 - len(racks[p])
            if room:
                t = "".join(r.choice("aeiounrstlaeionrstdgmkbpwxz?") for _ in range(r.randint(1, room)))
                racks[p] += t
                out.append("give %s %s" % (p, t))
        elif x < 0.62:
            out.append("best " + p)
        elif x < 0.67:
            if history:
                q, fresh, before = history[-1]
                if len(racks[q]) + len(fresh) <= 7:
                    history.pop()
                    for cell, _ in fresh:
                        del grid[cell]
                    racks[q] += "".join(ch for _, ch in fresh)
                out.append("undo")
        elif x < 0.72:
            out.append("board")
        elif x < 0.76:
            out.append("players")
        elif x < 0.86:
            if grid:
                c, row = r.choice(sorted(grid))
            else:
                c, row = 6, 6
            c = min(11, max(1, c + r.randint(-3, 1)))
            row = min(11, max(1, row + r.randint(-1, 1)))
            out.append("try %s %s%d %s %s" % (p, chr(64 + c), row, r.choice(["across", "down"]),
                                              r.choice([w for w in vocab if len(w) < 5])))
        elif x < 0.89 and racks[p]:
            t = r.choice(racks[p])
            racks[p] = racks[p].replace(t, "", 1)
            out.append("take %s %s" % (p, t))
        elif x < 0.92:
            w = r.choice(GAME_WORDS)
            if w in vocab and len(vocab) > 10:
                vocab.remove(w)
                out.append("ban " + w)
            elif w not in vocab:
                vocab.append(w)
                out.append("word " + w)
        elif x < 0.93:
            out.append(r.choice(["", "   "]))
        else:
            out.append(r.choice([
                "word " + vocab[0], "ban zebra", "player " + p, "give %s abcdefg" % p, "give zed abc",
                "try %s A1 across %s" % (p, vocab[0]), "try %s K11 down %s" % (p, vocab[1]),
                "lay %s F6 across zebra" % p, "lay %s F6 sideways at" % p, "try %s M3 down at" % p,
                "best zed", "score", "take %s qqqqqqq" % p, "give %s A" % p, "undo now", "word x"]))
    return out[:200]


def cases():
    result = []
    for number, (task, make) in enumerate([("almanac", gen_almanac), ("poly", gen_poly),
                                           ("ballot", gen_ballot), ("tiles", gen_tiles)]):
        for text in HAND[task]:
            result.append((task, text))
        for i in range(25 - len(HAND[task])):
            r = random.Random(1000 * (number + 1) + i)
            result.append((task, "\n".join(make(r)) + "\n"))
    return result
