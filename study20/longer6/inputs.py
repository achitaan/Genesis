"""Test inputs for the four tasks: units, claims, rovers, panes."""
import random
from datetime import date, timedelta

HAND = {
"units": ["""# basics
list
base m
base s
unit km = 1000 m
prefix k = 1000
prefix ki = 1024
unit mile = 1609.344 m
unit min_ = 60 s
unit hour = 60 min_
list
show 3 mile / hour
show 3 mile per hour + 1 km/hour
convert 3 mile / hour to m/s
convert 100 km per hour to 2 ( m / s )
split 10000.5 s into hour min_ s
split -10000 s into hour min_ s
split 0 s into hour ks
show 2 kikm
show kim
show 5 kmile
show ks^2 - 3 s^2
tree 1 + 2 * 3 m s^-2 / -4^2 per max(a, b c, 3) - abs(x)
""", """base m
unit m = 3
base m
let x = 2
let x = x + 1
let x = 1 / 3
prefix d = 0.1
prefix da = 10
unit am = 7 m
show dam
show ddam
show d
unit x = 4
base x
let m = 3
prefix q = 3 m
prefix q = 0
unit z = 1 - 1
unit z = -m
unit y = dam
drop d
drop da
drop am
drop m
drop y
drop am
drop da
drop zzz
drop dam
list
drop x
drop d
drop m
list
""", """foo
show
show 3 +
show 3 4
show (3
show 3)
show 3.
show .5
show 1234567890123
show 123456789012
show 12345678.90123
show 0.12345678901
show abcdefghijklm
show abcdefghijkl
show 2^21
show 2^2.0
show 2^-20
show 2^-2^2
show min(3)
show min(3, 2, -4)
show max(3, 2, -4)
show abs(1, 2)
show abs -3
show per
show 3 $ 4
base min
base a b
base
unit u 3
unit u =
drop
drop a b
list all
split 3 into
split 3 into 4
split 3
convert 3
convert 3 to
tree
bogus $
show(3)
show = 3
tree --3^-02
tree 2 (3 a) b(c) (d)^2
""", """base kg
base m
base s
unit N = kg m / s^2
unit J = N m
let g = 9.80665 m s^-2
show 70 kg g
convert 70 kg g to N
show J / kg - (3 m/s)^2
show J + N
show min(J, N)
show nothing + 1/0
show 1/0 + nothing
show 1/0
show 0^-1
show 0^0
show 0^-0
show m^0
show (0 m) + 1
show (0 m) + 1 m
show 999999999999^5
show 999999999999^6
show 1 / 999999999999^6
show (999999999999^4)(999999999999^2)
convert J to N
convert J to 0 J
convert N to J / m
split 3 J into N
split 3 J into nope
split 3 J into g
split 3 J into J N
split 3 J into J J
split 7.25 kg into kg
split 1/3 kg into kg
show -1/3
show 2/3
show 0.0000005
show -0.0000005
show -0.0000004
show 1.10
show -2^2
show (-2)^3 m^-1 kg
show 8 / 2 / 2 m
show 8 - 2 - 2
show 2 m per 4 m s
""", """prefix m = 0.001
base m_
base g
prefix h = 100
unit ha = 3 g
unit a = 5 g
show ha
show hha
drop ha
show ha
let g_ = 5
show hg_
split 5 g into mg
split 5.4321 g into g mg
split 2.0005 a into ha a g mg
split 2 a into m
unit t = 1000000 g
convert 2.5 t to  3   ha+2 mg
split 5 g into g ha
let v = 0 g
let w = -5 g
let v = v + w
let v = v + w
drop w
drop g
list
"""],
"claims": ["""# life of a policy
customer C1 Alma
policy P1 C1 car 2020-01-31 1 10000 250.00
show P1
receive C1 20
show C1
today 2020-02-01
show P1
claim K1 P1 2020-01-31 5000
claim K2 P1 2020-02-01 9000.55
claim K3 P1 2020-02-01 100
claims open
assess K1 5000
assess K2 9000.55
assess K3 100
show K3
pay K1 750
pay K1 4000
pay K1 4000
pay K1 1
pay K2 5250.01
show P1
report
claims settled
claims approved
claims rejected
claims open
today 2020-02-29
show P1
endorse P1 20000
claim K4 P1 2020-02-29 10
claim K4 P1 2020-02-28 10
assess K4 10
statement C1 2020-01-01 2020-01-01
statement C1 2020-01-02 2020-02-29
""", """foo
today
today 2020-1-02
today 2020-02-30
today 1999-12-31
today 2100-01-01
today 2019-12-31
customer c1 Bob
customer C123456789 Bob
customer C1 B0b
customer C1 Abcdefghijklmnopqrstu
customer C1 Bob
customer C1 Eve
policy P1 C9 boat 2020-01-01 12 100 10
policy P1 C9 car 2020-01-01 0 100 10
policy P1 C9 car 2020-01-01 25 100 10
policy P1 C9 car 2020-01-01 012 100 10
policy P1 C9 car 2020-01-01 12 12345678 10
policy P1 C9 car 2020-01-01 12 100.5 10
policy P1 C9 car 2020-01-01 12 100 10
policy C1 C9 car 2020-01-01 12 100 10
policy P1 C1 car 2019-12-31 12 100 100
policy P1 C1 car 2020-01-01 12 100 100
policy P1 C1 car 2020-01-01 12 100 99.99
endorse C1 100
endorse P1 99.99
endorse P1 0
receive P1 5
receive C1 0.00
receive C1 5.00
show X
show P1
claims pending
statement C1 2020-01-02 2020-01-01
statement P1 2020-01-02 2020-01-01
report now
report
""", """report
customer A Ann
customer B Ben
policy H A home 2020-03-31 11 250000 1000
policy T B travel 2020-01-01 2 3333.33 33.33
policy X A car 2099-12-31 2 5000 1
show X
endorse H 300000
endorse H 100000
endorse H 100000
today 2020-01-20
endorse T 5000
endorse T 40
endorse T 4000.01
receive B 1000
show B
show T
today 2020-06-15
endorse H 150000.50
endorse H 1000.01
endorse T 9000
statement A 2020-01-01 2020-06-14
statement A 2020-06-15 2099-12-31
statement B 2020-01-20 2020-01-20
statement B 2020-01-21 2020-01-22
show A
show H
report
""", """customer A Ann
policy P A home 2020-01-10 24 1000 100
claim K P 2020-01-02 5
claim K P 2020-01-01 5
claim K A 2020-01-01 5
claim P P 2020-01-01 5
today 2020-01-10
claim K P 2020-01-09 5
claim K P 2020-01-10 0
claim K P 2020-01-10 950
today 2020-04-09
claim L P 2020-01-10 600
today 2020-04-10
claim M P 2020-01-10 600
claim M P 2020-01-11 600
claim N P 2020-01-11 600
assess K 950.01
assess K 0
assess K 950
pay L 5
assess L 600
assess L 600
assess M 600
assess M 500
endorse P 999.99
endorse P 1000
pay L 500
pay L 500.01
pay L 0
pay L 499.99
show L
pay L 0.01
show L
show M
endorse P 1100
claims open
claims rejected
claims settled
assess N 600
pay N 100
report
show P
""", """customer A Ann
   customer    B   Bea  \x20
  # comment
policy T1 A travel 2020-01-01 1 0.01 0
policy T2 A travel 2020-01-01 1 0 0
policy T3 A travel 2020-01-01 1 1.20 0
policy T4 B home 2020-01-01 24 9999999.99 0
claim Z T1 2020-01-01 0.01
claim Y T1 2020-01-01 0.01
assess Z 0.01
assess Y 0.01
report
receive A 9999999.99
report
show A
endorse T3 0.60
endorse T3 0.50
endorse T3 0.40
endorse T3 0.30
endorse T3 0.01
show T3
statement A 2020-01-01 2020-01-01
"""],
"rovers": ["""status
map 8 5
status
draw
row 1 .####...
row 2 ..:^:...
charger 0 0
sample 7 1 5
sample 7 1 6
rover ana 0 0 30
rover bob 4 2 9
goal ana 7 1
goal ana 0 4
goal ana 3 3
path 0 0 7 4
path 0 0 0 0
path 0 2 5 2
tour ana
goal bob 4 2
goal bob 0 0
draw
run 7
status
run 30
status
draw
""", """foo
map 1 5
map 21 5
map 5 13
map 05 5
map 5
row 0 ...
path 0 0 100 0
charger 1 1
map 5 4
row 0 ..x..
row 9 ...
row 0 ...
row 0 ..#.#
row 1 ...##
charger 2 0
charger 5 0
charger 0 4
charger 0 0
charger 0 0
sample 2 0 5
sample 1 0 0
sample 1 0 100
sample 1 0 99
sample 1 0 99
rover Ann 0 0 5
rover abcdefghi 0 0 5
rover ann 0 0 0
rover ann 0 0 1000
rover ann 9 0 5
rover ann 2 0 5
rover ann 0 0 5
rover ann 9 0 5
rover ann 1 1 5
rover bob 0 0 5
row 0 #....
row 0 .#...
goal cat 9 9
goal ann 9 9
goal ann 2 0
tour cat
tour ann
goal ann 3 0
tour ann
path 0 0 3 0
path 2 0 9 0
path 2 0 3 0
run 0
run 51
run 3
run
rover b 1 0 5
rover c 3 0 5
rover d 0 1 5
rover e 1 1 5
rover f 0 2 5
rover g 0 2 5
rover g 9 2 5
goal b 0 0
goal b 0 0
goal b 0 0
goal b 0 0
goal b 0 0
goal b 0 0
goal b 0 0
goal b 2 0
status
draw
draw it
""", """# corridor and waiting
map 6 3
row 0 ######
row 2 ##:###
rover a 0 1 99
rover b 5 1 99
goal a 5 1
goal b 0 1
run 10
status
draw
map 5 2
rover x 0 0 50
rover y 2 0 50
goal x 4 0
run 3
run 1
run 5
status
draw
""", """# batteries
map 10 2
row 0 .::^^::^^.
row 1 .#########
charger 0 0
charger 3 0
charger 0 1
rover low 0 0 3
rover mid 0 1 12
goal low 9 0
run 20
status
goal mid 9 0
goal mid 0 1
run 50
status
row 0 .........#
run 5
status
row 0 ........#.
run 5
status
draw
""", """map 20 12
row 5 ....####.::::^^^^...
row 6 .^^^^^^#.::::^^^^...
row 7 ...#...#...#...#...#
rover zed 10 6 200
goal zed 0 0
goal zed 19 11
goal zed 5 5
goal zed 3 3
tour zed
run 1
tour zed
rover ziggy 19 0 100
goal ziggy 19 11
goal ziggy 0 0
goal ziggy 10 6
goal ziggy 19 11
goal ziggy 0 11
goal ziggy 0 0
tour ziggy
path 8 11 9 2
path 9 2 8 11
path 4 11 18 5
sample 18 0 7
sample 19 1 8
run 50
run 50
status
draw
"""],
"panes": ["""tree
draw
write main The quick brown fox jumps over the lazy dog and runs away from everything
split main right 40 side
bullet side alpha beta gamma delta epsilon
bullet side abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyz end
split side down 50 low
write low one   two  three
align low right
tree
draw
align main justify
align side center
draw
draw main
title main A very long title for this pane indeed
focus main
draw
scroll side 2
draw side
""", """foo
screen
screen 19 10
screen 101 10
screen 20 5
screen 020 10
split main left 50 a
split main right 9 a
split main right 91 a
split main right 50 A
split main right 50 abcdefghi
split nope right 50 main
split main right 50 main
close main
resize main 50
resize main 5
swap main main
swap main x
swap y x
move sideways
move left
focus z
focus MAIN
align main middle
align main
title main
title Main x
write main
bullet nope hi
scroll main -1
scroll main 1000
scroll main 007
scroll main 999
draw nope
draw main main
tree x
split main right 10 a
split main down 20 a
split main down 25 a
split main down 50 b
draw
screen 20 9
close a
close main
tree
""", """screen 60 20
split main right 50 b
split b down 30 c
split main down 60 d
split c right 50 e
tree
draw
focus main
move right
move left
move down
move right
move right
move right
move up
move down
move left
resize e 80
resize main 20
resize b 80
swap main e
tree
draw
move up
close c
close b
tree
draw
screen 100 40
screen 20 6
tree
""", """screen 20 6
write main a b c d e f g h i j k l m n o p q r s t u v w x y z
write main 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21
align main justify
draw
scroll main 1
draw
scroll main 500
draw
align main center
draw main
align main right
bullet main xx yyyyyyyyyyyyyyy zz wwwwwwwwwwwww
scroll main 0
draw
screen 33 14
draw
""", """split main right 15 b
swap b main
split b down 50 q
write main abcdefghi jk lm
bullet main abc d e
align main justify
draw
close main
draw
focus q
swap q b
close q
tree
split b down 30 x
focus b
close x
tree
"""],
}

INT_OPS = [" + ", " - ", "*", " / ", " per ", " "]


def gen_units(r):
    bases, units, prefixes, lets = [], {}, [], []   # units: name -> base
    out, val, defs = [], {}, []    # val: approximate size of each unit; defs: words used in definitions
    pool_b = ["m", "s", "kg", "A", "bit"]
    pool_u = ["ft", "yard", "mile", "hour", "day", "week", "lb", "ton", "byte", "word",
              "inch", "rod", "tick", "oz", "stone", "era", "page", "cable"]
    pool_p = ["k", "d", "da", "c", "M", "h", "u", "Ki"]
    pool_v = ["x", "y", "speed", "w", "size_", "rate"]
    for q in (pool_b, pool_u, pool_p, pool_v):
        r.shuffle(q)

    def n():
        return r.choice([str(r.randint(1, 20)), str(r.randint(1, 5000)),
                         "%d.%d" % (r.randint(0, 99), r.randint(1, 999)), "0.5", "2"])

    def anyunit(b=None):
        c = [u for u in units if b is None or units[u] == b]
        u = r.choice(c)
        if prefixes and r.random() < .3:
            u = r.choice(prefixes) + u
        return u

    def quantity(b, depth=0):
        k = r.random()
        if k < .45 or depth > 2:
            return n() + " " + anyunit(b)
        if k < .6:
            return "%s %s %s" % (quantity(b, depth + 1), r.choice("+-"), quantity(b, depth + 1))
        if k < .7:
            return "%s(%s, %s)" % (r.choice(["min", "max"]), quantity(b, depth + 1), quantity(b, depth + 1))
        if k < .8:
            return "(%s) * %s" % (quantity(b, depth + 1), n())
        if k < .9:
            return "abs(-%s)" % quantity(b, 3)
        return "%s (%s) / %s" % (n(), quantity(b, depth + 1), n())

    def mixed(depth=0):
        k = r.random()
        if k < .35 or depth > 2:
            return n() + " " + anyunit()
        if k < .5:
            return "%s^%s%d" % (anyunit(), r.choice(["", "-"]), r.randint(0, 4))
        if k < .6 and lets:
            return r.choice(lets)
        if k < .7:
            return "-" + mixed(depth + 1)
        if k < .8:
            return "(%s)" % mixed(depth + 1)
        return mixed(depth + 1) + r.choice(["*", " / ", " per ", " * "]) + mixed(depth + 1)

    def bad():
        return r.choice(["show 3 +", "show 1/0", "show (2", "show nosuch + 1", "frob 3",
                         "show %s + 1" % anyunit(), "base %s" % r.choice(bases),
                         "drop %s" % (defs or ["ghost"])[0], "drop ghost", "show 4 @ 4",
                         "convert %s to 0 %s" % (anyunit(), anyunit()),
                         "split %s into nosuch" % mixed(), "unit zero = 0", "unit per = 4",
                         "prefix q = %s" % anyunit(), "show 999999999999^7", "show 2^33",
                         "tree 3 4", "split 5 into", "show 12345678901234"])

    for b in pool_b[:r.randint(2, 4)]:
        out.append("base " + b)
        bases.append(b)
        units[b] = b
        val[b] = 1.0
    size = r.randint(80, 200)
    while len(out) < size:
        b = r.choice(bases)
        k = r.random()
        if k < .1:
            out.append(bad())
        elif k < .22 and pool_u:
            u = pool_u.pop()
            old, num = r.choice([x for x in units if units[x] == b]), n()
            out.append("unit %s = %s %s" % (u, num, old))
            units[u] = b
            val[u] = float(num) * val[old]
            defs.append(old)
        elif k < .27 and pool_p:
            p = pool_p.pop()
            out.append("prefix %s = %s" % (p, r.choice(["10", "100", "1000", "0.1", "0.01", "2^10", "1/1000000"])))
            prefixes.append(p)
        elif k < .35:
            v = r.choice(pool_v)
            e = mixed()
            defs.extend(e.replace("(", " ").replace(")", " ").replace("^", " ").replace("*", " ").replace("-", " ").split())
            out.append("let %s = %s" % (v, e))
            if v not in lets:
                lets.append(v)
        elif k < .5:
            out.append("show " + mixed())
        elif k < .62:
            out.append("show " + quantity(b))
        elif k < .74:
            out.append("convert %s to %s" % (quantity(b), r.choice([anyunit(b), n() + " " + anyunit(b)])))
        elif k < .86:
            c = [u for u in units if units[u] == b]
            r.shuffle(c)
            c = c[:r.randint(1, 3)]
            if r.random() < .9:
                c.sort(key=lambda u: -val[u])
            out.append("split %s into %s" % (quantity(b), " ".join(c)))
        elif k < .94:
            out.append("tree %s%s%s" % (mixed(), r.choice(INT_OPS[:5]), quantity(b)))
        elif k < .97:
            v = r.choice(list(units) + lets)
            if not any(d.endswith(v) for d in defs) and v not in bases:
                out.append("drop " + v)
                units.pop(v, None)
                if v in lets:
                    lets.remove(v)
        else:
            out.append("list")
    out.append("list")
    return [x if len(x) <= 200 else "list" for x in out][:200]


def gen_claims(r):
    today = date(2020, 1, 1)
    cust, pols, cl, out = [], [], [], []    # pols: (id, start, months, limit, excess)
    opened, due = {}, {}                    # claim: (amount, excess) and claim: amount still to pay, in cents
    count = [0]

    def money(lo, hi):
        v = r.randint(lo, hi)
        return r.choice([str(v), "%d.%02d" % (v, r.randint(0, 99))])

    def cents(t):
        return int(t.replace(".", "")) if "." in t else int(t) * 100

    def new(letter):
        count[0] += 1
        return letter + str(count[0])

    def bad():
        return r.choice(["pay %s 0" % r.choice(cl or ["K9"]), "show NOPE", "today 2020-01-01", "today 2021-02-29",
                         "customer %s Again" % r.choice(cust), "policy Q1 %s boat %s 12 100 1" % (cust[0], today),
                         "policy Q1 %s car %s 12 100 100" % (cust[0], today), "receive %s 1.5" % cust[0],
                         "claims lost", "refund %s" % cust[0], "assess %s" % r.choice(cl or ["K9"]),
                         "policy Q1 %s home 2020-01-01 6 900 100" % cust[0],
                         "claim Q2 %s %s 50" % (r.choice([p[0] for p in pols] or ["P9"]), today + timedelta(3)),
                         "receive %s 0" % cust[-1], "statement %s 2021-01-01 2020-01-01" % cust[0],
                         "endorse %s 100" % cust[0], "endorse %s 1" % r.choice([p[0] for p in pols] or ["P9"])])

    names = ["Alma", "Bruno", "Celia", "Dario", "Edith", "Felix", "Greta", "Hugo"]
    for i in range(r.randint(2, 4)):
        cust.append(new("C"))
        out.append("customer %s %s" % (cust[-1], names[i]))
    size = r.randint(80, 200)
    while len(out) < size - 1:
        k = r.random()
        if k < .1:
            out.append(bad())
        elif k < .12 and len(cust) < 8:
            cust.append(new("C"))
            out.append("customer %s %s" % (cust[-1], names[len(cust) - 1]))
        elif k < .24 or not pols:
            start = today + timedelta(r.choice([0, 0, 1, 10, 40]))
            limit, months = r.choice([1000, 5000, 20000, 250000]), r.randint(1, 24)
            excess = money(0, limit // 10)
            pols.append((new("P"), start, months, limit, cents(excess)))
            out.append("policy %s %s %s %s %d %d %s" % (pols[-1][0], r.choice(cust), r.choice(["car", "home", "travel"]),
                                                       start, months, limit, excess))
        elif k < .36:
            today += timedelta(r.choice([1, 3, 10, 30, 45]))
            out.append("today %s" % today)
        elif k < .52:
            live = [p for p in pols if p[1] <= today < p[1] + timedelta(30 * p[2])]
            if not live:
                continue
            p = r.choice(live)
            loss = max(p[1], today - timedelta(r.choice([0, 2, 20, 80, 95])))
            cl.append(new("K"))
            a = money(p[3] // 20, r.choice([p[3] // 4, p[3] // 2, p[3] + 50]))
            if (today - loss).days <= 90:
                opened[cl[-1]] = (cents(a), p[4])
            out.append("claim %s %s %s %s" % (cl[-1], p[0], loss, a))
        elif k < .63 and opened:
            c = r.choice(list(opened))
            a, x = opened.pop(c)
            a = r.choice([a, a, a * 3 // 4, a // 2, a // 10, a + 1])
            if a > x:
                due[c] = a - x
            out.append("assess %s %d.%02d" % (c, a // 100, a % 100))
        elif k < .74 and due:
            c = r.choice(list(due))
            a = r.choice([due[c], due[c], due[c] // 2, due[c] // 3, due[c] + 1])
            if a == due[c]:
                del due[c]
            elif a < due[c]:
                due[c] -= a
            out.append("pay %s %d.%02d" % (c, a // 100, a % 100))
        elif .74 <= k < .79:
            out.append("receive %s %s" % (r.choice(cust), money(1, 900)))
        elif .79 <= k < .85:
            p = r.choice([p for p in pols if today < p[1] + timedelta(30 * p[2])] or pols)
            out.append("endorse %s %d" % (p[0], p[3] * r.randint(3, 20) // 10))
        elif k < .92:
            out.append("show " + r.choice(cust + [p[0] for p in pols] + cl))
        elif k < .95:
            a = today - timedelta(r.randint(0, 200))
            out.append("statement %s %s %s" % (r.choice(cust), max(a, date(2020, 1, 1)), today - timedelta(r.choice([0, 0, 0, 5]))))
        elif k < .98:
            out.append("claims " + r.choice(["open", "approved", "rejected", "settled"]))
        else:
            out.append("report")
    out.append("report")
    return out


def gen_rovers(r):
    w, h = r.randint(6, 20), r.randint(4, 12)
    out = ["map %d %d" % (w, h)]
    grid = []
    for y in range(h):
        grid.append("".join(r.choice(".......::^#") for _ in range(w)))
        out.append("row %d %s" % (y, grid[-1]))
    names, runs = [], 0

    def cell():
        for _ in range(50):
            x, y = r.randrange(w), r.randrange(h)
            if grid[y][x] != "#":
                break
        return "%d %d" % (x, y)

    def bad():
        return r.choice(["goal nobody 1 1", "goal %s %d 0" % (r.choice(names or ["zz"]), w), "run 0", "run 99",
                         "path 0 0 0", "charger 0 %d" % h, "rover Bad 0 0 5", "row 0 ..", "row 1 abc",
                         "sample 1 1 0", "fly", "tour nobody", "rover %s %s 20" % (r.choice(names or ["zz"]), cell()),
                         "goal %s 01 1" % r.choice(names or ["zz"]), "map 1 1", "status now",
                         "charger %d %d" % (r.randrange(w), r.randrange(h))])

    for _ in range(r.randint(2, 5)):
        out.append("charger " + cell())
    size = r.randint(80, 180)
    while len(out) < size:
        k = r.random()
        if k < .1:
            out.append(bad())
        elif k < .2 or not names:
            if len(names) < 6 or r.random() < .1:
                n = r.choice([x for x in ["ada", "bo", "cy", "dot", "eli", "fay", "gus", "hal"] if x not in names])
                out.append("rover %s %s %d" % (n, cell(), r.choice([10, 25, 60, 100, 300])))
                if n not in names and len(names) < 6:
                    names.append(n)
        elif k < .27:
            out.append("charger " + cell())
        elif k < .37:
            out.append("sample %s %d" % (cell(), r.randint(1, 99)))
        elif k < .55:
            out.append("goal %s %s" % (r.choice(names), cell()))
        elif k < .7:
            out.append("path %s %s" % (cell(), cell()))
        elif k < .76:
            out.append("tour " + r.choice(names))
        elif k < .9:
            if runs < 25:
                runs += 1
                out.append("run %d" % r.choice([1, 2, 5, 10, 20, 40]))
        elif k < .93:
            y = r.randrange(h)
            row = "".join(r.choice("....::^#") if r.random() < .15 else c for c in grid[y])
            out.append("row %d %s" % (y, row))
        elif k < .97:
            out.append("status")
        else:
            out.append("draw")
    return out + ["run 30", "status", "draw"]


def gen_panes(r):
    words = ("the river runs past old mills and under seven bridges before it meets a wide "
             "grey sea where extraordinarily patient fishermen mend nets incomprehensibilities 1984 ok").split()
    names, out = ["main"], []
    pool = ["log", "chat", "top", "edit", "mail", "notes", "help", "stat", "todo", "news", "irc", "x"]
    draws = [0]

    screen = [80, 24]
    tree = ["main"]                  # tree[0] is a name or [direction, share, first, second]

    def areas(t, w, h):
        if isinstance(t, str):
            return [(t, w, h)]
        d, p, a, b = t
        if d == "right":
            return areas(a, w * p // 100, h) + areas(b, w - w * p // 100, h)
        return areas(a, w, h * p // 100) + areas(b, w, h - h * p // 100)

    def fits(t, w, h):
        return all(a[1] >= 6 and a[2] >= 3 for a in areas(t, w, h))

    def put(t, old, new):
        if isinstance(t, str):
            return new if t == old else t
        return [t[0], t[1], put(t[2], old, new), put(t[3], old, new)]

    def cut(t, n):
        if isinstance(t, str):
            return t
        if n in t[2:]:
            return t[3] if t[2] == n else t[2]
        return [t[0], t[1], cut(t[2], n), cut(t[3], n)]

    def share(t, n, p):
        if isinstance(t, str):
            return t
        q = p if t[2] == n else 100 - p if t[3] == n else t[1]
        return [t[0], q, share(t[2], n, p), share(t[3], n, p)]

    def attempt(t, w, h):
        if fits(t, w, h):
            tree[0], screen[:] = t, [w, h]
            return True
        return False

    def text(a, b):
        return " ".join(r.choice(words) for _ in range(r.randint(a, b)))

    def bad():
        return r.choice(["split nowhere right 50 new", "split main right 5 new", "split %s down 50 %s" % (names[0], names[-1]),
                         "focus", "focus ghost", "zoom main", "align %s middle" % names[0], "move over",
                         "scroll %s 1000" % names[0], "screen 10 10", "swap %s %s" % (names[0], names[0]),
                         "resize %s 95" % names[0], "write %s" % names[0], "title Main hello", "close ghost",
                         "draw ghost"])

    screen[:] = [r.randint(50, 100), r.randint(20, 40)]
    out.append("screen %d %d" % tuple(screen))
    size = r.randint(80, 200)
    while len(out) < size:
        n = r.choice(names)
        k = r.random()
        if k < .1:
            out.append(bad())
        elif k < .22 and pool:
            if len(names) < 7:
                m, p = r.choice(pool), r.randint(25, 75)
                n, w, h = max(areas(tree[0], *screen), key=lambda a: a[1] * a[2] * r.random())
                d = "right" if w > 2 * h else "down"
                out.append("split %s %s %d %s" % (n, d, p, m))
                if attempt(put(tree[0], n, [d, p, n, m]), *screen):
                    pool.remove(m)
                    names.append(m)
        elif k < .25 and len(names) > 2:
            names.remove(n)
            pool.append(n)
            out.append("close " + n)
            tree[0] = cut(tree[0], n)
        elif k < .42:
            out.append("write %s %s" % (n, text(3, 22)))
        elif k < .52:
            out.append("bullet %s %s" % (n, text(2, 14)))
        elif k < .58:
            out.append("align %s %s" % (n, r.choice(["left", "right", "center", "justify", "justify"])))
        elif k < .62:
            out.append("title %s %s" % (n, text(1, 4)))
        elif k < .67:
            out.append("scroll %s %d" % (n, r.choice([0, 1, 2, 5, 30])))
        elif k < .73:
            p = r.randint(20, 80)
            out.append("resize %s %d" % (n, p))
            attempt(share(tree[0], n, p), *screen)
        elif k < .77:
            m = r.choice(names)
            out.append("swap %s %s" % (n, m))
            tree[0] = put(put(put(tree[0], n, "?"), m, n), "?", m)
        elif k < .8:
            out.append("focus " + n)
        elif k < .88:
            out.append("move " + r.choice(["left", "right", "up", "down"]))
        elif k < .9:
            w, h = r.randint(40, 100), r.randint(15, 40)
            out.append("screen %d %d" % (w, h))
            attempt(tree[0], w, h)
        elif k < .93:
            out.append("tree")
        elif draws[0] < 12:
            draws[0] += 1
            out.append(r.choice(["draw", "draw", "draw " + n]))
    return out[:198] + ["tree", "draw"]


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name, gen in (("units", gen_units), ("claims", gen_claims),
                      ("rovers", gen_rovers), ("panes", gen_panes)):
        texts = list(HAND[name])
        while len(texts) < 25:
            r = random.Random("%s-%d" % (name, len(texts)))
            texts.append("\n".join(gen(r)) + "\n")
        result += [(name, t) for t in texts]
    return result
