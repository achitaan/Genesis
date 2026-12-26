"""Test inputs: HAND, make(name, rng) and big(name, rng)."""

import random

HAND = {}

HAND["melody"] = [
    "motif riff = c4:8 [e4 g4]:8 r\nplay lead $riff*2 (d4 e4:2.)~\nplay bass c3:2.-12\nshow lead\nbars lead 3/4\nrange bass\nscore\nplay lead c4 )\n",
    "",
    "% nothing\n\nscore\nshow a\nrange a\nbars a 4/4\nplay a r r:2\nrange a\nshow a\nbars a 1/4\nbars a 004/04\nscore\n",
    "jump\nmotif\nmotif x\nmotif x =\nmotif x= c4\nmotif x =c4\nmotif X = c4\nplay\nplay a\nplay a1 c4\nplay  a   c4\nshow\nshow a b\nshow A\nrange\nbars a\nbars a 3\nbars a 0/4\nbars a 3/5\nbars a 3/64\nbars a 3 /4\nbars z 3/0\nbars z 3/4\nscore x\nscore\nshow a\n",
    "play a c9\nplay a h4\nplay a c\nplay a c4:3\nplay a c4:\nplay a c4:4..\nplay a c4*0\nplay a c4^0 q\nplay a c4/00\nplay a c4+0-0\nplay a c4*\nplay a $\nplay a $Foo\nplay a c4 5\n   play a   c4 # d4\nplay a c4:64.\nplay a c4:016\nshow a\n",
    "play a ()\nplay a (c4\nplay a c4)\nplay a (c4]\nplay a []\nplay a [c4 r]\nplay a [c4:4 e4]\nplay a [c4\nplay a [\nplay a :4\nplay a *2\nplay a c4*2:4\nplay a c4:4:8\nplay a $x:4\nplay a (c4):4\nplay a ~\nplay a (((c4)))~~*2+1\nplay a [c4 (e4)]\nplay a (\nshow a\n",
    "play a $no+200\nplay a (c4+60 c4+68 $no)\nplay a $no c4+68\nplay a c4+68 $no\nplay a c0-12 c0-13\nplay a cb0-11 cb0-12\nplay a g8+7\nshow a\nplay a c4*20001\nplay a c4*20000+68\nplay a c4*200*101\nplay a (c4 d4)*10001\nplay a r+500\nshow a\nmotif m = c4\nmotif m = $m d4\nmotif m = $m c4+100\nplay b $m*2 $mm\nplay b $m*2$m\nshow b\n",
    "play a cb4 b#4 bb4 e#4 fb4 bb3bb4 c4d4e4\nplay a [g5 c4 b#3 e4 fb4 g5]:16.\nshow a\nrange a\nplay b (c4:4 d4:8. r:32)^3/2+1-3~*2\nshow b\nplay b [c4 e4]:1^5\nbars b 7/8\nbars b 1/1\nbars b 3/32\nscore\n",
    "play x c4:1 d4:1\nplay y r:2 e4:4 f4:4 r:1.\nplay z c4:4/3*3 g4\nscore\nplay x a4\nscore\nshow z\nrange y\nbars y 2/4\nbars z 1/4\nbars x 5/4\n",
    "motif a = c4:8 e4:8\nmotif b = $a $a+7 r\nmotif c = ($b $b~ )*3^2\nplay one $c\nplay two $b/3*4\nplay one $c-12~\nrange one\nrange two\nshow two\nbars one 6/8\nscore\nmotif a = g7\nplay one $a $b\nrange one\n",
]

HAND["railway"] = [
    "station York 2\nstation Leeds 1\nstation Hull 1\nline York Leeds 5\nline Leeds Hull 4\ntrain slow 0 2 York Leeds/3 Hull\ntrain fast 1 9 York Leeds Hull/2\ntrain up 6 5 Hull Leeds\ntrain bad 0 1 York Hull\nclose Leeds Hull 9 12\n",
    "",
    "# only network\nstation A 1\nstation B 9\nline A B 99\nclose A B 0 9999\n",
    "tunnel A\nstation A\nstation A 1 2\nstation 1A 1\nstation A 0\nstation A 10\nstation A x\nstation A 1\nstation A 3\nstation B-C 0\nline A B 1\nline B A 1\nstation B 1\nline A A 3\nline A B 0\nline A B 100\nline A B\nline A B 3\nline B A 4\nline A B 5\nstation C 1\nline C C 1\nline Z Y 1\n",
    "station A 1\nstation B 1\nstation C 1\nline A B 3\ntrain t 0 1 A\ntrain t\ntrain t 0 0 A B\ntrain t 0 10 A B\ntrain t 10000 1 A B\ntrain t -1 1 A B\ntrain t 0 1 A/0 B\ntrain t 0 1 A/100 B\ntrain t 0 1 A/ B\ntrain t 0 1 A/2/3 B\ntrain t 0 1 /3 B\ntrain ? 0 1 A/ B\ntrain t 0 1 A Q R\ntrain t 0 1 A C Q\ntrain t 0 1 A C B C\ntrain t 0 1 A A\ntrain t 0 1 A B\ntrain t 0 1 Q B\ntrain t 0 1 A ?\nclose A B 1\nclose A B x 3\nclose A Q 1 2\nclose Q R 1 2\nclose A C 1 2\nclose B A 3 2\nclose A B 5 5\ngap\ngap 0\ngap 100\ngap 1 2\nlimit 0\nlimit 100000\nlimit\n",
    "station A 1\nstation B 1\nline A B 4\ntrain x 0 5 A/2 B A\ntrain y 0 5 B/2 A B\n",
    "station A 1\nstation B 1\nstation C 1\nline A B 2\nline B C 2\nline C A 2\ntrain p 0 1 A B C A\ntrain q 0 2 B C A B\ntrain r 0 3 C A B C\ntrain s 1 9 A B\ntrain late 50 4 B A\n",
    "station A 3\nstation B 1\nline A B 10\ngap 4\nlimit 20\ntrain a 0 1 A B/30\ntrain b 0 9 A B\ntrain c 0 9 A/2 B\ntrain d 0 3 A B\ntrain e 21 1 A B\n",
    "station A 4\nstation B 2\nstation C 1\nline A B 6\nline C B 3\ngap 1\nclose A B 2 4\nclose A B 4 8\nclose B A 12 12\ntrain a 0 1 A B C\ntrain b 0 1 A/3 B/5 A\ntrain c 1 7 C/9 B A/4\ntrain d 2 7 C B/2 C\ntrain B1 0 1 A B\ngap 3\n",
    "station A 2\nstation B 1\nline A B 3\nlimit 40\nlimit 30\ngap 99\ntrain one 0 1 A B/40\ntrain two 0 1 A B\n",
    "station A 2\nstation B 2\nline A B 3\ngap 99\ntrain one 9 1 A B\ntrain two 9 1 A B/2\ntrain three 9 1 A B\ntrain four 9999 1 B A\nlimit 99999\nclose A B 9 40\n",
    "station Hub 1\nstation N 2\nstation S 2\nstation W 1\nline N Hub 2\nline S Hub 3\nline Hub W 1\nlimit 1\nlimit 200\ntrain n1 0 5 N Hub W\ntrain s1 0 5 S Hub W/6\ntrain n2 1 6 N Hub/4 S\ntrain s2 2 4 S Hub N\ntrain w1 0 1 W/4 Hub N\n",
]

HAND["mosaic"] = [
    "board\n....\n.#..\n....\nend\npiece L 2 3 flip\n*.\n**\nend\npiece I 4 5 turn\n**\nend\npiece O 1 1 fixed\n*\nend\nshapes L\nfix I 2 1 1\nshow\nsolve\nbest\ncount 100\nfix I 1 3 4\n",
    "",
    "show\nsolve\nbest\ncount 5\ncount 0\nundo\nfix A 1 1 1\nfix A 9 1 1\nshapes A\nshapes a\nshapes\nsolve 1\nrotate\nfix A 1 1\nfix AB 1 1 1\nfix A 1 0 1\nfix A 1 1 13\ncount 100001\ncount x\nend\n",
    "board 3\n...\nend\nboard\nend\nboard\n..\n...\nend\nboard\n.x\nend\nboard\n.............\nend\nboard\n.\n.\n.\n.\n.\n.\n.\n.\n.\n.\n.\n.\n.\nend\nboard\n\n  ..\n\n##  \nend\nshow\nboard\n...\n",
    "piece\nend\npiece A 0 1 flip\n*\nend\npiece A 1 1000 flip\n*\nend\npiece A 1 1 spin\n*\nend\npiece AA 1 1 flip\n*\nend\npiece A 1 1 flip x\n*\nend\npiece A 1 1 flip\nend\npiece A 1 1 flip\n..\nend\npiece A 1 1 flip\n*.\n.*\nend\npiece A 1 1 flip\n*******\nend\npiece A 1 1 flip\n*\n**\nend\npiece A 1 1 flip\n*#\nend\npiece A 1 1 flip\n....\n.**.\n..*.\n....\nend\npiece A 1 1 flip\n*\nend\npiece A 1 1 flip\n*.*\nend\nshapes A\npiece B 1 1 fixed\nshapes A\n",
    "piece F 1 0 flip\n.**\n**.\n.*.\nend\npiece G 1 0 turn\n.**\n**.\n.*.\nend\npiece H 1 0 fixed\n.**\n**.\n.*.\nend\npiece S 1 0 flip\n.**\n**.\nend\npiece X 1 0 flip\n.*.\n***\n.*.\nend\npiece L 1 0 flip\n*..\n***\nend\nshapes F\nshapes G\nshapes H\nshapes S\nshapes X\nshapes L\n",
    "board\n...\n...\nend\npiece D 2 4 turn\n**\nend\npiece M 1 7 fixed\n*\nend\nfix D 1 1 1\nfix D 3 1 1\nfix D 1 1 2\nfix D 1 2 3\nfix D 2 2 1\nfix D 2 1 3\nfix D 1 2 1\nfix M 1 2 1\nshow\nsolve\nundo\nshow\nsolve\ncount 1\ncount 9\nundo\nundo\nsolve\nboard\n##\nend\nundo\nsolve\nbest\ncount 1\nfix M 1 1 1\n",
    "board\n....\n....\n....\n....\nend\npiece D 8 2 turn\n**\nend\npiece S 4 4 fixed\n**\n**\nend\npiece M 3 1 fixed\n*\nend\nsolve\nbest\ncount 35\ncount 100000\nfix S 1 2 2\nsolve\nbest\ncount 1000\nboard\n.#.\n#.#\nend\nsolve\nboard\n.#.\n.#.\n..#\nend\nsolve\nbest\n",
    "board\n.....\n.....\n.....\n.....\nend\npiece P 1 5 flip\n**\n**\n*.\nend\npiece L 1 5 flip\n*...\n****\nend\npiece V 1 5 turn\n*..\n*..\n***\nend\npiece Y 1 5 flip\n.*..\n****\nend\npiece N 1 5 flip\n**..\n.***\nend\npiece I 1 9 turn\n*****\nend\npiece T 1 2 turn\n***\n.*.\n.*.\nend\nsolve\nbest\ncount 1000\ncount 3\nshow\n",
    "board\n.#\n..\nend\npiece Z 9 1 fixed\n*\nend\npiece C 1 3 flip\n.*\n**\nend\nsolve\nbest\nfix C 2 1 1\nfix C 3 1 1\nfix C 4 1 1\nfix C 5 1 1\nshow\nundo\nsolve\nbest\ncount 2\ncount 1\n",
]

HAND["museum"] = [
    "room east 1 dry\npartner louvre 900\nobject A1 paper 300 dry Letter to  Anna\nobject B2 painting 700 any Blue Harbour\nhang A1 east\nhang B2 east\nlend B2 louvre 20\nday 22\nlend A1 louvre 30\nreturn B2 2\nday 95\nshow A1\nrooms\npartners\n",
    "",
    "# empty\n\nrooms\npartners\nkinds\noverdue\nfind a\nshow A1\nday 1\nday 0\nday 100000\nday 2\nday 2\nday\nday x\n",
    "sell A1\nroom\nroom east 1\nroom East 1 dry\nroom east 0 dry\nroom east 100 dry\nroom east 1 any\nroom east 1 dry\nroom east 2 humid\nroom east 1 dry x\npartner p\npartner p -1\npartner p 1000000\npartner p 0\npartner p 5\npartner P 5\nobject A1 paper 3 any\nobject a1 paper 3 any T\nobject A12345 paper 3 any T\nobject A stone 0 any T\nobject A1 stone 3 any T\nobject A1 paper 0 any T\nobject A1 paper 3 hot T\nobject A1 paper 3 any T\nobject A1 paper 3 any U\nobject A01 paper 3 any  Two   words here\nfind TWO\nfind o w\nfind\nfind t\nrooms\npartners\nrooms x\nkinds x\n",
    "hang A1 east\nlend A1 p 5\nstore A1\ninspect A1 3\nrepair A1 3\nreturn A1 3\nobject A1 painting 10 dry One\nhang A1 east\nlend A1 p 5\npartner p 9\nroom east 2 dry\nhang A1\nhang A1 1\ninspect A1 6\ninspect A1 0\nrepair A1 0\nrepair A1 1000\nlend A1 p 0\nreturn A1 5\nstore A1\nrepair A1 2\nlend A1 p 1\nlend A1 p 2\nshow A1\n",
    "room dryroom 2 dry\nroom wet 1 humid\nroom mid 3 normal\nobject A1 painting 10 dry First Light\nobject A2 sculpture 20 any Second Stone\nobject A3 painting 30 humid Third\nobject A4 sculpture 40 any Fourth\nhang A1 wet\nhang A1 dryroom\nhang A1 dryroom\nhang A3 wet\nhang A2 wet\nhang A2 dryroom\nhang A4 dryroom\nrooms\nhang A2 mid\nhang A4 dryroom\nhang A2 dryroom\nrooms\ninspect A4 2\nhang A4 mid\ninspect A2 3\ninspect A1 1\nkinds\nstore A3\nstore A3\nrooms\nshow A4\nshow A2\n",
    "partner big 100\nobject A1 painting 60 any One\nobject A2 painting 40 any Two\nobject A3 textile 1 any Three\nobject A4 textile 1 any Four\nlend A1 big 10\nlend A2 big 5\nlend A3 big 12\nlend A1 big 12\nhang A1 big\nstore A1\nroom r 4 dry\nhang A1 r\ninspect A1 2\nrepair A1 2\npartners\nday 5\noverdue\nday 6\noverdue\nlend A3 big 9\nreturn A2 4\nlend A3 big 9\nreturn A2 4\nday 13\noverdue\npartners\nreturn A3 1\nlend A3 big 3\nreturn A1 5\npartners\nlend A3 big 99\nshow A3\nkinds\n",
    "object W1 textile 5 any Carpet\nobject W2 paper 5 any Map of Rome\nobject W3 painting 5 any Portrait\nroom hall 9 normal\nroom den 9 dry\nhang W1 hall\nday 11\nhang W2 hall\nhang W3 hall\nday 50\nhang W1 den\nstore W2\nday 91\nshow W1\nhang W1 hall\nday 229\nshow W2\nday 230\nshow W2\nday 269\nhang W1 hall\nday 270\nhang W1 hall\nday 500\nshow W1\nshow W2\nshow W3\nrooms\n",
    "object A1 paper 5 any One\nobject A2 paper 6 any Two\nobject A3 paper 7 any Three\nroom hall 9 normal\npartner p 50\nhang A1 hall\nhang A2 hall\nhang A3 hall\nday 20\ninspect A1 2\ninspect A2 4\ninspect A3 5\nrepair A1 70\nrepair A2 70\nrepair A3 1\nrepair A1 1\nhang A1 hall\nlend A1 p 99\nstore A1\ninspect A1 3\nshow A1\nday 90\nshow A1\nlend A2 p 95\nday 300\nshow A1\nshow A2\noverdue\nreturn A2 4\nday 500\nshow A2\nshow A3\n",
    "room a 1 dry\nobject B9 textile 100 dry Old Flag\nobject B8 textile 100 dry Flag old\nhang B9 a\nday 90\nshow B9\nhang B8 a\nstore B9\nday 91\nhang B9 a\nday 92\nshow B9\nhang B8 a\nhang B9 a\nfind flag\nfind FLAG\nfind xyz\nday 400\nhang B9 a\nshow B9\nshow B8\nkinds\n",
]


def _join(lines):
    return "\n".join(lines) + "\n"


def _size(rng):
    return rng.choice([2, 6, 15, 30, 60, 120, 250])


def _corrupt(line, rng):
    words = line.split(" ")
    spot = rng.randrange(len(words))
    action = rng.randrange(4)
    if action == 0:
        del words[spot]
    elif action == 1:
        words.insert(spot, rng.choice(["x", "7", "0", "Q"]))
    elif action == 2:
        words[spot] = rng.choice(["0", "?", "zz", "99999999", "A/0", "-3"])
    else:
        words[spot] = words[spot][:-1] + rng.choice("aZ3(%")
    return " ".join(words) or "x"


# ---------------------------------------------------------------- melody
def _expr(rng, depth=2):
    items = []
    for _ in range(rng.randint(1, 4)):
        roll = rng.random()
        length = rng.choice(["", "", ":8", ":2", ":4.", ":16", ":1"])
        note = lambda: rng.choice("abcdefg") + rng.choice(["", "", "#", "b"]) + rng.choice("3445")
        if roll < 0.55:
            item = note() + length
        elif roll < 0.65:
            item = "r" + length
        elif roll < 0.75:
            item = "[" + " ".join(note() for _ in range(rng.randint(1, 3))) + "]" + length
        elif roll < 0.85 or not depth:
            item = "$" + rng.choice(["riff", "tune", "hook"])
        else:
            item = "(" + _expr(rng, depth - 1) + ")"
        while rng.random() < 0.25:
            item += rng.choice(["*2", "*3", "+7", "-12", "+1", "^2", "/3", "~", "/2", "+40"])
        items.append(item)
    return rng.choice([" ", " ", ""]).join(items)


def _melody(rng):
    lines = []
    plays = 0
    for _ in range(_size(rng)):
        roll = rng.random()
        voice = rng.choice(["lead", "bass", "alto"])
        if roll < 0.25:
            line = f"motif {rng.choice(['riff', 'tune', 'hook'])} = {_expr(rng, 1)}"
        elif roll < 0.72 and plays < 60:
            plays += 1
            line = f"play {voice} {_expr(rng)}"
        elif roll < 0.92:
            line = rng.choice([f"range {voice}", f"range {voice}", f"show {voice}",
                               f"bars {voice} {rng.choice(['3/4', '4/4', '7/8', '1/16'])}"])
        elif roll < 0.96:
            line = "score"
        else:
            line = rng.choice(["", "% note", "sing lead"])
        if line and rng.random() < 0.12:
            spot = rng.randrange(len(line))
            line = line[:spot] + rng.choice([")", "(", "*", ":3", "h", "[", "", "+99", "*0"]) + line[spot + 1:]
        lines.append(line)
    return _join(lines + ["score"])


# --------------------------------------------------------------- railway
def _railway(rng):
    count = rng.randint(2, 9)
    names = rng.sample(["Ash", "Bly", "Cove", "Dell", "Elm", "Fay", "Gill", "Holt", "Ivy"], count)
    lines = [f"station {n} {rng.randint(1, 4)}" for n in names]
    near = {n: [] for n in names}
    pairs = {(names[i], names[rng.randrange(i)]) for i in range(1, count)}
    pairs |= {tuple(rng.sample(names, 2)) for _ in range(rng.randrange(count))}
    for a, b in sorted(pairs):
        lines.append(f"line {a} {b} {rng.randint(1, 12)}")
        near[a].append(b)
        near[b].append(a)
    for option, high in (("gap", 6), ("limit", 400)):
        if rng.random() < 0.4:
            lines.append(f"{option} {rng.randint(1, high)}")
    total = rng.choice([1, 2, 4, 8, 15, 30, 80])
    for number in range(total):
        route = [rng.choice(names)]
        for _ in range(rng.randint(1, 5)):
            route.append(rng.choice(near[route[-1]]))
        stops = [s + (f"/{rng.randint(1, 9)}" if rng.random() < 0.4 else "") for s in route]
        ident = number if rng.random() < 0.95 else rng.randrange(total)
        lines.append(f"train t{ident} {rng.randint(0, total * 5)} {rng.randint(1, 9)} " + " ".join(stops))
        if rng.random() < 0.1:
            a, b = rng.choice(sorted(pairs))
            start = rng.randint(0, total * 5)
            lines.append(f"close {a} {b} {start} {start + rng.randint(-2, 25)}")
        if rng.random() < 0.08:
            lines.append(rng.choice(["", "# spare", "bus 7", "train t 0 1 Ash Ash", "line Ash Ivy 3"]))
    return _join([_corrupt(x, rng) if x and rng.random() < 0.05 else x for x in lines])


# ---------------------------------------------------------------- mosaic
_SHAPES = [["*"], ["**"], ["***"], ["*.", "**"], ["**", "**"], ["*..", "***"], [".**", "**."],
           ["***", ".*."], [".*.", "***", ".*."], ["**.", ".*.", ".**"], ["...", ".**", ".*."]]


def _board(rng):
    rows, cols = rng.randint(1, 5), rng.randint(1, 5)
    wall = rng.choice([0, 0.1, 0.25])
    lines = ["".join("#" if rng.random() < wall else "." for _ in range(cols)) for _ in range(rows)]
    if rng.random() < 0.08:
        lines[-1] += rng.choice(".x")
    return ["board"] + lines + ["end"]


def _piece(letter, rng):
    shape = rng.choice(_SHAPES[1:] if rng.random() < 0.8 else _SHAPES)
    if rng.random() < 0.05:
        shape = rng.choice([["*.", ".*"], ["*.*"], ["."], ["*", "**"], ["*x"]])
    most = 2 if len("".join(shape)) == 1 else 6
    head = f"piece {letter} {rng.randint(1, most)} {rng.randint(0, 12)} {rng.choice(['fixed', 'turn', 'flip', 'flip'])}"
    if rng.random() < 0.05:
        head = _corrupt(head, rng)
        if not head.startswith("piece "):
            head = "piece " + letter
    return [head] + shape + ["end"]


def _mosaic(rng):
    lines = _board(rng) if rng.random() < 0.95 else []
    letters = rng.sample("ABCDEF", rng.randint(1, 5))
    for letter in letters:
        lines += _piece(letter, rng)
    if rng.random() < 0.6:
        lines += [f"piece M {rng.randint(1, 3)} {rng.randint(0, 9)} fixed", "*", "end"]
    for _ in range(rng.choice([2, 5, 10, 25, 50])):
        roll = rng.random()
        if roll < 0.1:
            lines += _board(rng)
        elif roll < 0.13:
            lines += _piece(rng.choice(letters), rng)
        else:
            line = rng.choices(
                [f"fix {rng.choice(letters)} {rng.randint(1, 3)} {rng.randint(1, 5)} {rng.randint(1, 5)}",
                 "undo", "show", "solve", "best", f"count {rng.choice([1, 5, 50, 1000])}",
                 f"shapes {rng.choice('ABCDEF')}", ""], [8, 2, 2, 3, 2, 2, 1, 1])[0]
            if line and rng.random() < 0.05:
                line = _corrupt(line, rng)
                if line.split()[:1] in (["board"], ["piece"]):
                    line = "x"
            lines.append(line)
    if rng.random() < 0.05:
        lines += ["board", "..."]
    return _join(lines)


# ---------------------------------------------------------------- museum
_WORDS = "Blue Old Harbour Letter Queen of the Storm Mask Green Rider Sleeping Garden Lost Map".split()


def _object(ident, rng):
    kind = rng.choice(["painting", "sculpture", "paper", "textile", "paper"])
    climate = rng.choice(["any", "any", "dry", "normal", "humid"])
    title = " ".join(rng.choices(_WORDS, k=rng.randint(1, 4)))
    return f"object {ident} {kind} {rng.randint(1, 900)} {climate} {title}"


def _museum(rng):
    size = _size(rng)
    rooms, partners = ["east", "west", "tower", "crypt"], ["prado", "uffizi", "tate"]
    idents = [f"{rng.choice('ABC')}{n}" for n in range(1, 3 + size // 8)]
    lines, day = [], 1
    for name in rooms[:rng.randint(1, 4)]:
        lines.append(f"room {name} {rng.randint(1, 5)} {rng.choice(['dry', 'normal', 'normal', 'humid'])}")
    for name in partners[:rng.randint(1, 3)]:
        lines.append(f"partner {name} {rng.randint(200, 4000)}")
    lines += [_object(i, rng) for i in idents]
    for _ in range(size):
        ident, roll = rng.choice(idents), rng.random()
        if roll < 0.18:
            day += rng.choice([1, 2, 5, 10, 30, 60, 100, 0])
            line = f"day {day}"
        elif roll < 0.42:
            line = f"hang {ident} {rng.choice(rooms)}"
        elif roll < 0.55:
            line = f"lend {ident} {rng.choice(partners)} {day + rng.randint(-1, 40)}"
        elif roll < 0.67:
            line = f"return {ident} {rng.randint(1, 5)}"
        elif roll < 0.8:
            line = rng.choice([f"inspect {ident} {rng.randint(1, 5)}", f"repair {ident} {rng.randint(1, 30)}",
                               f"store {ident}"])
        elif roll < 0.97:
            line = rng.choice([f"show {ident}", f"show {ident}", "rooms", "partners", "kinds", "overdue",
                               f"find {rng.choice(_WORDS)[:3]}"])
        else:
            line = rng.choice(["", "# note", "burn A1", _object(ident, rng), "room east 3 dry", "partner tate 9"])
        if line and rng.random() < 0.04:
            words = line.split()
            line = _corrupt(line, rng) if words[0] != "day" else "day -1"
        lines.append(line)
    return _join(lines)


def make(name, rng):
    return {"melody": _melody, "railway": _railway, "mosaic": _mosaic, "museum": _museum}[name](rng)


# ------------------------------------------------------------------- big
def _big_melody(rng):
    lines = ["motif riff = c4:8 [e4 g4 b4]:16. r:16 d5:8/3"]
    for step in range(12):
        lines.append(f"motif long = ($riff*{rng.randint(4000, 5000)}+{rng.randint(1, 9)}^5/7)~-5/3")
        lines.append(f"motif wide = ($long+1 $riff*{rng.randint(1000, 2000)})~-1")
    for voice, shift in (("lead", 0), ("alto", 5), ("bass", 12)):
        for _ in range(4):
            lines.append(f"play {voice} ($riff*{rng.randint(150, 200)}-{shift} f4:{rng.choice([2, 4, 8])})*2~")
    lines += ["play huge $long", "range huge", "range lead", "bars lead 3/4", "bars bass 7/8", "score"]
    return _join(lines)


def _big_railway(rng):
    size, total = 40, 1500
    names = [f"S{i}" for i in range(size)]
    lines = [f"station {n} 9" for n in names]
    lines += [f"line {a} {b} {rng.randint(3, 9)}" for a, b in zip(names, names[1:] + names[:1])]
    lines += ["gap 2", "limit 9000"]
    for number in range(total):
        spot = rng.randrange(size)
        turn = 1 if rng.random() < 0.9 else -1
        route = [names[(spot + turn * k) % size] for k in range(rng.randint(3, 10))]
        lines.append(f"train t{number} {rng.randint(0, 7000)} {rng.randint(1, 9)} "
                     + " ".join(f"{s}/{rng.randint(1, 5)}" for s in route))
    return _join(lines)


def _big_mosaic(rng):
    lines = ["board"] + ["......"] * 5 + ["end"]
    shapes = {"P": "**/**/*.", "L": "*.../****", "V": "*../*../***", "Y": ".*../****", "N": "**../.***",
              "T": "***/.*./.*.", "U": "*.*/***", "W": "*../**./.**"}
    for letter in rng.sample(sorted(shapes), 8):
        lines += [f"piece {letter} 1 {rng.randint(3, 9)} flip"] + shapes[letter].split("/") + ["end"]
    return _join(lines + ["solve", "count 100000"])


def _big_museum(rng):
    lines = [f"room r{chr(97 + i)} 99 normal" for i in range(8)]
    lines += [f"partner p{chr(97 + i)} 999999" for i in range(5)]
    idents = [f"{rng.choice('ABCDEFG')}{n}" for n in range(1, 1501)]
    lines += [_object(i, rng) for i in idents]
    day = 1
    for step in range(13000):
        ident = rng.choice(idents)
        if step % 6 == 0:
            day += 2
            lines.append(f"day {day}")
        else:
            lines.append(rng.choice([
                f"hang {ident} r{rng.choice('abcdefgh')}", f"hang {ident} r{rng.choice('abcdefgh')}",
                f"lend {ident} p{rng.choice('abcde')} {day + 60}", f"return {ident} {rng.randint(2, 5)}",
                f"inspect {ident} {rng.randint(2, 5)}", f"repair {ident} 9", f"store {ident}"]))
        if step % 300 == 0:
            lines += ["kinds", "rooms", "partners", "overdue", "find old"]
    return _join(lines)


def big(name, rng):
    return {"melody": _big_melody, "railway": _big_railway, "mosaic": _big_mosaic,
            "museum": _big_museum}[name](rng)


def cases():
    """25 (task name, input text) pairs per task; the same on every call."""
    result = []
    for name in ("melody", "railway", "mosaic", "museum"):
        texts = list(HAND[name])
        while len(texts) < 25:
            texts.append(make(name, random.Random("%s-%d" % (name, len(texts)))))
        result += [(name, t) for t in texts]
    return result
