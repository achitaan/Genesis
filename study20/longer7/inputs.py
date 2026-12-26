"""Test inputs for the four tasks: knitting, lighting, sequence, escape."""
import random

HAND = {
"knitting": [r"""define eye yo, k2tog
piece scarf 7
row k, [@eye] to 2, %b, k*2
row sl*2, p*5
row k2tog, k*4
again 2 1
row k2tog, [k] to 2, ssk
chart
yarn
""",
r"""# errors
row k
frob
piece
piece x 0
piece x 101
piece TOO 4
piece abcdefghijklm 3
chart
yarn
again 1 1
define a k
define a
define A k
define a k $ p
define b k, @a*3, [%c, p] to 0
define b @zz
define b %zz
define b %z,
define b (k
define b (k, p
define b k)
define b k*0
define b k*100
define b k*007
define b [k] to
define b [k] 3
define b [k] to 100
define b qq
define b to
define b k p
define b * 3
piece x 3
yarn 1
chart now
chart
yarn
row
row bo*3
row k
again 1 1
again 2 1
again 0 1
again 1 100
chart
yarn
""",
r"""piece hat 10
row [yo] to 3
row [k3tog] to 0
row [k3tog] to 1
row k, k3tog*2
row sl*4
row sl*4
row sl*4
row sl*4
row k, sl*3
row k, sl*3
row sl, k*3
row kfb*4
row kfb*8
row kfb*16
row kfb*32
row kfb*64
row kfb*99
row %z, [c4] to 0
again 3 40
again 1 88
again 1 99
again 1 85
row k
chart
yarn
piece hat 1
yarn
row yo*99, yo*99, yo*2
row yo*99, yo*99, k
row [%b, p, %a, k] to 1, ssk
""",
r""""""],
"lighting": [r"""group wash 1 thru 4 - 3
set 80 wash
set 30 9
record 1 fade 2 follow 1
set -5 1 + 2
set 50 2
record 2.5 fade 4 delay 1
cues
master front 50 1 thru 2
go
wait 1.1
show
wait 4.9
show
go
""",
r"""show
cues
go
back
frob
clear 1
record 1
set 50
set 101 1
set 50 1 thru
set 50 0
set 50 201 thru 0
set 50 5 thru 3
set 50 wash
set 50 1 - 1
set 50 007
set +20 7 + 8
set -90 7
show
master m 50 7 + 8
master m 101 7
level q 5
level m 25
show
level m 100
record 1.0 fade 1 fade 2
record 1.0 fade
record 0 fade 1
record 1.0 fade 0 follow 0
set 10 1 thru 200
record 1.5 fade 0.5 delay 0.3 follow 0
set 99 3
record 0.1
set 0 3 thru 5
record 999.9 fade 999.9 delay 999.9
cues
goto 7
goto 1
show
wait 0.7
show
wait 0.1
show
wait 999.9
show
wait 999.9
show
go
back
wait 1
show
back
back
delete 1
delete 1
go
wait 1000
wait 1.25
show
cues
""",
r""""""],
"sequence": [r"""actor u User
actor s Server
actor d DB
u -> s log in
on s
frame known user
s -> d find
d --> s row
else otherwise
s -> s count
end
note u,s done
off s
s --> u
""",
r"""""",
r"""gap
""",
r"""actor a
actor a
actor longer name here   x
actor b,c
note a
note a,z hi
note z,y hi
note a, b hi
a ->
a -> z
z -> y
a => a
on
on a b
off a
end
end x
frame
frame outer
else
else x
frame inner
gap x
off zz
""",
r"""actor a
""",
r"""actor a A long label for the first one
actor b
actor c Third
a -> a think   hard
b -> b
c --> c done
a --> c
c -> a a rather long message going back to the start
note a,a self
note c,a wide note over all of the columns there are, really wide, yes
note b short
on a
on a
frame one
frame two with a title that is really much longer than everything else in the whole diagram, so it widens
off a
else x
b -> c hey
end
else y
end
off a
""",
r""""""],
"escape": [r"""room hall
room cellar dark
room yard
item torch hall 2
item rod cellar 3
item hook cellar 1
craft pole rod hook 4
lever crank cellar
door hall cellar 2
door hall yard 3 lever crank down
door yard hall 1
start hall
lamp torch
limit 5
goal yard pole
solve
limit 6
solve
describe
""",
r"""describe
solve
start x
room a
solve
goal a
start a
solve
room a
item a a 3
item k a 100
item k a 3
item k b 3
lever k a
lever l q
door a a 3
door a b 3
room b dark
door a b 0
door a b 3 key l
door a b 3 key k
door b a 3
door a b 3 lever k up
room c
door b c 2 lever l sideways
lever l b
door b c 2 lever l down
craft x k k 3
craft x k zz 3
item m b 4
goal c m
solve
lamp m
solve
lamp k
solve
item t a 0
lamp t
solve
limit 6
solve
craft km k m 1
goal c km
solve
limit 7
solve
limit 100
describe
"""],
}


def gen_knitting(r):
    out, motifs, width = [], [], r.randint(4, 30)

    def unit(depth):
        k = r.random()
        if k < .7 or depth > 2:
            return r.choice(["k", "p", "k", "p", "sl", "yo", "k2tog", "ssk", "k3tog", "kfb", "c4", "bo"])
        if k < .8:
            return "(" + pattern(depth + 1) + ")"
        if k < .86:
            return "[%s] to %d" % (pattern(depth + 1), r.randint(0, 6))
        if k < .94 and motifs:
            return "@" + r.choice(motifs)
        return "%" + r.choice("abcz")

    def pattern(depth):
        return ", ".join(unit(depth) + ("*%d" % r.randint(1, 5) if r.random() < .3 else "")
                         for _ in range(r.randint(1, 4)))

    def row():
        k = r.random()
        base = r.choice(["k", "p", "k, p", "k*2, p*2", "sl, k", "yo, k2tog", "%b, k, %a, p", "ssk, yo", "kfb, k2tog", "yo, k3tog, yo"])
        if k < .75:
            return "row [%s] to 0" % base
        if k < .9:
            return "row %s, [%s] to %d, %s" % (r.choice(["k", "sl", "k2tog", "%c, yo"]), base, 1, r.choice(["k", "p", "kfb"]))
        return "row " + pattern(0)

    out.append("piece p%s %d" % ("x" * r.randint(0, 5), width))
    for _ in range(r.randint(60, 160)):
        k = r.random()
        if k < .12:
            n = r.choice(["eye", "rib", "moss", "cab", "edge"])
            out.append("define %s %s" % (n, pattern(0)))
            motifs.append(n)
        elif k < .75:
            out.append(row())
        elif k < .85:
            out.append("again %d %d" % (r.randint(1, 4), r.randint(1, 8)))
        elif k < .88:
            out.append("piece q %d" % r.randint(1, 60))
        elif k < .92:
            out.append(r.choice(["chart", "yarn"]))
        elif k < .94:
            out.append(r.choice(["", "# note", "  yarn  ", "knit 3", "row k,,k", "row k!", "row (k", "row [k] to 5 to"]))
        else:
            out.append(row())
    return out + ["chart", "yarn"]


def gen_lighting(r):
    names, masters, cues, out = ["wash"], ["front"], [], ["group wash 1 thru 20", "master front 80 5 thru 60"]

    def time(top):
        return r.choice([str(r.randint(0, top)), "%d.%d" % (r.randint(0, top), r.randint(0, 9))])

    def term():
        k = r.random()
        if k < .4:
            return str(r.randint(1, 200) if r.random() < .97 else r.choice([0, 201, 999]))
        if k < .85:
            a = r.randint(1, 180)
            return "%d thru %d" % (a, a + r.randint(0, 20) if r.random() < .97 else a - 1)
        return r.choice(names) if r.random() < .95 else "nobody"

    def sel():
        s = term()
        for _ in range(r.choice([0, 0, 1, 2, 3])):
            s += r.choice([" + ", " + ", " - "]) + term()
        return s

    def cue():
        if cues and r.random() < .5:
            return r.choice(cues)
        c = r.choice([str(r.randint(1, 30)), "%d.%d" % (r.randint(0, 30), r.randint(0, 9))])
        cues.append(c)
        return c
    for _ in range(r.randint(150, 330)):
        k = r.random()
        if k < .3:
            out.append("set %s%d %s" % (r.choice(["", "", "+", "-"]), r.randint(0, 100), sel()))
        elif k < .42:
            line = "record " + cue()
            opts = [o + " " + time(6) for o in ("fade", "delay", "follow") if r.random() < .5]
            r.shuffle(opts)
            out.append(" ".join([line] + opts))
        elif k < .46:
            n = r.choice(["wash", "cyc", "side", "spot"])
            names.append(n)
            out.append("group %s %s" % (n, sel()))
        elif k < .5:
            n = r.choice(["front", "back", "all"])
            masters.append(n)
            out.append("master %s %d %s" % (n, r.randint(0, 100), sel()))
        elif k < .53:
            out.append("level %s %d" % (r.choice(masters + ["none"]), r.randint(0, 100)))
        elif k < .6:
            out.append("go")
        elif k < .64:
            out.append("back")
        elif k < .68:
            out.append("goto " + cue())
        elif k < .82:
            out.append("wait " + time(8))
        elif k < .94:
            out.append("show")
        elif k < .96:
            out.append("cues")
        elif k < .97:
            out.append("clear")
        elif k < .98:
            out.append("delete " + cue())
        else:
            out.append(r.choice(["", "# x", "wait 1.25", "set 5 thru 6", "go now", "record 5 fade x", "dim 3"]))
    return out + ["cues", "show"]


def gen_sequence(r):
    words = "login token cache row index retry ack data flush query plan commit".split()

    def text(top=4):
        return " ".join(r.choice(words) for _ in range(r.randint(1, top)))
    names = ["n%d" % i for i in range(r.randint(2, 9))]
    out = ["actor %s %s" % (n, text(2) if r.random() < .6 else "") for n in names]
    active, depth, broken = {n: 0 for n in names}, 0, r.random() < .2
    for _ in range(r.randint(80, 250)):
        k, a, b = r.random(), r.choice(names), r.choice(names)
        if k < .5:
            out.append("%s %s %s %s" % (a, r.choice(["->", "-->"]), b, text() if r.random() < .8 else ""))
        elif k < .6:
            out.append("note %s %s" % (a, text()))
        elif k < .7:
            out.append("note %s,%s %s" % (a, b, text(8)))
        elif k < .78:
            active[a] += 1
            out.append("on " + a)
        elif k < .84:
            if active[a]:
                active[a] -= 1
                out.append("off " + a)
        elif k < .88:
            if depth < 6:
                depth += 1
                out.append("frame " + text(6))
        elif k < .91:
            if depth:
                out.append("else " + text())
        elif k < .95:
            if depth:
                depth -= 1
                out.append("end")
        elif k < .97:
            out.append("gap")
        elif broken:
            out.append(r.choice(["off " + a, "end", "note zz hi", "%s -> qq" % a, "gap 1", "what is this", "actor " + a, "on"]))
    return out + ["end"] * (depth if not broken else 0)


def gen_escape(r):
    rooms = r.sample(["hall", "attic", "cellar", "yard", "study", "vault", "porch", "lab"], r.randint(3, 6))
    items = r.sample(["torch", "coin", "rope", "gem", "book", "wire"], r.randint(1, 4))
    levers = r.sample(["crank", "switch"], r.randint(0, 2))
    out = ["room %s%s" % (n, " dark" if r.random() < .25 else "") for n in rooms]
    out += ["item %s %s %d" % (i, r.choice(rooms), r.randint(0, 5)) for i in items]
    out += ["lever %s %s" % (v, r.choice(rooms)) for v in levers]
    made = []
    if len(items) > 1 and r.random() < .6:
        a, b = r.sample(items, 2)
        made = ["tool"]
        out.append("craft tool %s %s %d" % (a, b, r.randint(0, 6)))
    for i in range(1, len(rooms)):
        out.append(("door %s %s %d" % (rooms[i], r.choice(rooms[:i]), r.randint(1, 9)) + lock(r, items, levers)))
    for _ in range(r.randint(0, 3)):
        out.append("door %s %s %d" % (r.choice(rooms), r.choice(rooms), r.randint(1, 9)) + lock(r, items, levers))
    out.append(r.choice(["item extra nowhere 3", "room hall", "lamp zz", "goal", "craft a b c", "# fine", "start"]))
    out += ["start " + rooms[0], "describe"]
    if r.random() < .8:
        out.append("lamp " + r.choice(items))
    for _ in range(r.randint(2, 4)):
        things = r.sample(items + made, r.randint(0, min(2, len(items + made))))
        out += [" ".join(["goal", r.choice(rooms)] + things), "limit %d" % r.randint(2, 14), "solve"]
    return out


def lock(r, items, levers):
    k = r.random()
    if k < .25:
        return " key " + r.choice(items)
    if k < .5 and levers:
        return " lever %s %s" % (r.choice(levers), r.choice(["up", "down"]))
    return ""


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name, gen in (("knitting", gen_knitting), ("lighting", gen_lighting),
                      ("sequence", gen_sequence), ("escape", gen_escape)):
        texts = list(HAND[name])
        while len(texts) < 25:
            r = random.Random("%s-%d" % (name, len(texts)))
            texts.append("\n".join(gen(r)) + "\n")
        result += [(name, t) for t in texts]
    return result
