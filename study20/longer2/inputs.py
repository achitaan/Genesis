"""Inputs for the second set of longer programs. compare.py runs each program on these and on damaged copies."""
import random
import re
from pathlib import Path

TASKS = ("sheet", "exchange", "chess", "firewall")
EXAMPLES = re.findall(r"\nExample:\n(.*?)\nOutput:\n", (Path(__file__).parent / "tasks.txt").read_text(), re.S)


def cases():
    r = random.Random(20)
    out = [(t, e + "\n") for t, e in zip(TASKS, EXAMPLES)]
    for make in (sheet, exchange, firewall):
        for n in (10, 30, 100, 300) * 6 + (1500, 1500):
            out.append((make.__name__, make(r, n)))
    for n in (10, 30, 60, 120, 200) * 5:
        out.append(("chess", chess(r, n)))
    return out + [("chess", fens(r)) for _ in range(6)]


def sheet(r, n):
    """Commands on a small corner of the grid, so that formulas meet each other."""
    size = r.choice([4, 6, 12])

    def ref(fixed=True):
        d = lambda: "$" if fixed and r.randrange(4) == 0 else ""
        return f"{d()}{r.choice('ABCDEF'[:size])}{d()}{r.randrange(1, size + 1) if r.randrange(30) else r.choice([98, 99, 100, 0])}"

    def area(fixed=False):
        a, b = sorted(r.sample(range(size), 2)) if r.randrange(8) else (2, 1)
        c, d = sorted((r.randrange(1, size + 1), r.randrange(1, size + 1)))
        m = lambda: "$" if fixed and r.randrange(4) == 0 else ""
        return f"{m()}{'ABCDEFGHIJKL'[a]}{m()}{c}:{m()}{'ABCDEFGHIJKL'[b]}{m()}{d}"

    def expr(d=0):
        k = r.randrange(12) if d < 4 else r.randrange(4)
        sp = r.choice(["", "", " "])
        if k < 2:
            return ref()
        if k == 2:
            return str(r.choice([0, 1, 2, 7, 25, "007", 10**12]))
        if k == 3:
            return r.choice(['"x"', '""', '"big one"', "#REF!", ref(), ref(), "3", "12"])
        if k < 7:
            return f"{expr(d + 1)}{sp}{r.choice('+-*/')}{sp}{expr(d + 1)}"
        if k == 7:
            return f"-{expr(d + 1)}"
        if k == 8:
            return f"({expr(d + 1)}{sp}{r.choice(['=', '<>', '<', '<=', '>', '>='])}{sp}{expr(d + 1)})"
        if k == 9:
            return f"IF({expr(d + 1)},{sp}{expr(d + 1)},{expr(d + 1)})"
        return f"{r.choice(['SUM', 'MIN', 'MAX', 'COUNT'])}({','.join(r.choice([lambda: area(True), lambda: expr(d + 1), ref])() for _ in range(r.randrange(1, 4)))})"

    out = []
    for _ in range(n):
        k = r.randrange(20)
        if k < 5:
            out.append(f"set {ref(False)} {r.choice([r.randrange(-50, 100), r.randrange(100), 'apple', 'two  words', '-0', '12x', '007'])}")
        elif k < 11:
            out.append(f"set {ref(False)} ={expr()}")
        elif k == 11:
            out.append(f"clear {r.choice([area(), ref(False)])}")
        elif k < 14:
            out.append(f"copy {r.choice([area(), ref(False)])} {ref(False)}")
        elif k == 14:
            out.append(f"{r.choice(['insert', 'delete'])} {r.randrange(1, size + 2)}")
        elif k == 15:
            out.append(r.choice(["undo", "undo", "undo", "insert 0", "insert 100", "# note", "", "nope", "set A1", "set A1 =1+", "undo now", "delete 1 2", "show", "set a1 3", "set A1 =sum(1)", "set A1 =1=2=3"]))
        elif k == 16:
            out.append(f"formula {ref(False)}")
        else:
            out.append(f"show {r.choice([f'A1:{chr(64 + size)}{size}', area()])}")
    return "\n".join(out + [f"show A1:L{size}"]) + "\n"


def exchange(r, n):
    out = ["symbol ACME 0.05 10", "symbol ZED 1.00 1"][:r.randrange(1, 3)]
    people = ["ann", "bob", "cy", "dee"]
    price = lambda: f"{(200 + r.randrange(-12, 13)) * 5 / 100:.2f}" if r.randrange(25) else r.choice(["9.99", "0.00", "9.9", "0010.00", "x"])
    for i in range(n):
        k = r.randrange(20)
        if k < 15:
            sym = "ACME" if r.randrange(6) else r.choice(["ZED", "NONE"])
            kind = r.choice(["limit"] * 7 + ["market", "stop", "stoplimit"])
            opts = r.choice([[]] * 5 + [["tif=ioc"], ["tif=fok"], ["tif=day"], ["show=20"], ["show=20", "tif=day"], ["show=10"], ["show=15"], ["tif=ioc", "show=10"], ["tif=day", "tif=day"], ["tif=gtc"]])
            size = r.choice([10, 20, 30, 50, 100, 200, 300]) if r.randrange(25) else r.choice([0, 15, 7, 1234567890])
            ident = f"o{i}" if r.randrange(25) else f"o{r.randrange(i + 1)}"
            out.append(" ".join(["order", ident, r.choice(people), sym, r.choice(["buy", "sell"]), str(size), kind] + [price() for _ in range({"limit": 1, "market": 0, "stop": 1, "stoplimit": 2}[kind])] + opts))
        elif k < 17:
            out.append(f"cancel o{r.randrange(i + 1)}")
        elif k == 17:
            out.append(f"trader {r.choice(people + ['zoe'])}")
        elif k == 18:
            out.append("book ACME")
        else:
            out.append(r.choice(["book ZED", "book NONE", "", "# x", "symbol ACME 0.05 10", "symbol NEW 0.00 1", "order a", "cancel", "trade", "order a!b ann ACME buy 10 market", "symbol Q-1_x 0.01 5"]))
    return "\n".join(out + ["book ACME"] + [f"trader {p}" for p in people]) + "\n"


def firewall(r, n):
    out = ["iface lan 10.0.0.1/24", "iface dmz 10.0.1.1/24", "iface wan 203.0.113.5/24 default", "group web 10.0.1.10,10.0.1.11", "group all web,10.0.0.0/8"]
    if r.randrange(3):
        out.append("masquerade wan")
    if r.randrange(2):
        out.append(f"policy {r.choice(['accept', 'reject'])}")
    out += ["forward wan tcp 80 10.0.1.10:8080", "rule accept in=lan out=wan", "rule accept in=wan proto=tcp dport=8080-8081 dst=web"]
    hosts = {"lan": ["10.0.0.5", "10.0.0.6", "10.0.0.66"], "dmz": ["10.0.1.10", "10.0.1.11", "10.0.1.12"], "wan": ["198.51.100.7", "198.51.100.9", "203.0.113.9"]}
    names = ["lan", "dmz", "wan"]
    lists = ["web", "all", "!web", "10.0.0.66", "10.0.0.0/24,web", "!10.0.1.0/24", "0.0.0.0/0", "nosuch", "10.0.0.1/24", "web,", "!"]
    t, seen = 0, []

    def keys():
        some = {"in": r.choice(names), "out": r.choice(names + ["local", "ghost"]), "src": r.choice(lists), "dst": r.choice(lists), "proto": r.choice(["tcp", "udp", "icmp"]), "dport": r.choice(["80", "53", "8080-8081", "1-65535", "9-2", "0"])}
        ks = r.sample(sorted(some), r.randrange(4))
        return "".join(f" {k}={some[k]}" for k in ks)

    for _ in range(n):
        k = r.randrange(30)
        if k < 22:
            t += r.choice([0, 0, 1, 1, 2, 5, 12, 40]) if r.randrange(40) else r.choice([-3, 301])
            t = max(t, 0)
            proto = r.choice(["tcp", "tcp", "tcp", "udp", "icmp"])
            a = r.choice(names)
            b = r.choice([x for x in names if x != a] if r.randrange(8) else names)
            src, dst = r.choice(hosts[a]), r.choice(hosts[b] + (["203.0.113.5"] if a == "wan" else []) + ["10.0.0.1"])
            if seen and r.randrange(3) == 0:
                a, proto, src, dst = r.choice(seen)
            elif proto != "icmp":
                src, dst = f"{src}:{r.choice([5000, 5000, 5001, 443])}", f"{dst}:{r.choice([80, 443, 53, 8080, 40000, 40001])}"
            seen.append((b, proto, dst, src))
            seen.append((a, proto, src, dst))
            flag = r.choice([" syn", " syn", " syn", "", " fin", " rst"]) if proto == "tcp" else r.choice([""] * 9 + [" syn"])
            out.append(f"packet {t} {a} {proto} {src} {dst}{flag}")
        elif k < 24:
            out.append(f"rule {r.choice(['accept', 'accept', 'drop', 'reject'])}{keys()}")
        elif k == 24:
            out.append(f"insert {r.randrange(6)} {r.choice(['accept', 'drop'])}{keys()}")
        elif k == 25:
            out.append(f"delete {r.randrange(6)}")
        elif k == 26:
            out.append("show conns")
        elif k == 27:
            out.append("show rules")
        else:
            out.append(r.choice(["policy accept", "policy drop", "masquerade dmz", "masquerade nope", "forward wan tcp 80 1.2.3.4:5", "forward wan udp 53 10.0.1.12:5353", "forward lan icmp 1 1.1.1.1:1", "iface lan 1.1.1.1/8", "iface x 10.0.0.9/24",
                                 "iface tun 172.16.0.1/12", "iface y 9.9.9.9/33", "iface z 9.9.9.9/8 default", "group web 1.1.1.1", "group local 1.1.1.1", f"group g{r.randrange(9)} web,lan", f"group h{r.randrange(99)} all,10.0.1.12", "show", "", "# x", "nope", "policy maybe",
                                 "packet 1 lan tcp 10.0.0.5 10.0.0.6", "packet 5 lan icmp 1.2.3 1.2.3.4", "packet x lan udp 1.1.1.1:1 1.1.1.1:2"]))
    return "\n".join(out + ["show conns", "show rules"]) + "\n"


# ----- chess: a small move generator, so that the random games are mostly legal -----
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
LINES = {"r": [(0, 1), (1, 0), (0, -1), (-1, 0)], "b": [(1, 1), (1, -1), (-1, 1), (-1, -1)]}
LINES["q"] = LINES["k"] = LINES["r"] + LINES["b"]
LINES["n"] = [(a, b) for a in (-2, -1, 1, 2) for b in (-2, -1, 1, 2) if abs(a) != abs(b)]


def board(fen):
    b = {}
    for y, row in enumerate(fen.split()[0].split("/")):
        x = 0
        for c in row:
            if c.isdigit():
                x += int(c)
            else:
                b[x, 7 - y] = c
                x += 1
    return b


def pseudo(b, white):
    """Moves that ignore castling, en passant and check, as (from, to)."""
    for (x, y), c in list(b.items()):
        if c.isupper() != white:
            continue
        if c in "Pp":
            d = 1 if white else -1
            if (x, y + d) not in b:
                yield (x, y), (x, y + d)
                if y == (1 if white else 6) and (x, y + 2 * d) not in b:
                    yield (x, y), (x, y + 2 * d)
            for t in ((x - 1, y + d), (x + 1, y + d)):
                if t in b and b[t].isupper() != white:
                    yield (x, y), t
            continue
        for dx, dy in LINES[c.lower()]:
            i, j = x + dx, y + dy
            while 0 <= i < 8 and 0 <= j < 8:
                if (i, j) not in b or b[i, j].isupper() != white:
                    yield (x, y), (i, j)
                if (i, j) in b or c in "KkNn":
                    break
                i, j = i + dx, j + dy


def play(b, m, promo="q"):
    b = dict(b)
    c = b.pop(m[0])
    b[m[1]] = (promo.upper() if c == "P" else promo) if c in "Pp" and m[1][1] in (0, 7) else c
    return b


def legal(b, white):
    for m in pseudo(b, white):
        after = play(b, m)
        king = next(p for p, c in after.items() if c == ("K" if white else "k"))
        if not any(t == king for _, t in pseudo(after, not white)):
            yield m


def chess(r, n):
    fen = r.choice([START, START, START, "r3k2r/pppq1ppp/2npbn2/2b1p3/2B1P3/2NPBN2/PPPQ1PPP/R3K2R w KQkq - 4 8", "4k3/P6P/8/8/3p4/8/1pP2P2/R3K2R w KQ - 0 40", "8/8/4k3/8/8/3QK3/8/8 w - - 90 70", "k7/8/8/8/8/8/8/1N2KN1N w - - 0 1"])
    out = [] if fen == START and r.randrange(2) else ["fen " + fen]
    b, white, past = board(fen), fen.split()[1] == "w", []
    text = lambda p: "abcdefgh"[p[0]] + str(p[1] + 1)
    for _ in range(n):
        k = r.randrange(24)
        if k < 17:
            ms = sorted(legal(b, white))
            if not ms:
                break
            takes = [m for m in ms if m[1] in b]
            m = r.choice(takes if takes and r.randrange(3) == 0 else ms)
            c, promo = b[m[0]], r.choice("qrbn")
            last = c in "Pp" and m[1][1] in (0, 7)
            word = text(m[0]) + text(m[1]) + (promo if last else "")
            if r.randrange(3) == 0 and not last:
                word = text(m[1]) if c in "Pp" and m[1] not in b else (c.upper() if c not in "Pp" else text(m[0])[0]) + ("x" if m[1] in b else "") + text(m[1])
                out += [f"moves {text(m[0])}", f"go {word}{r.choice(['', '', '+', '#', '?'])}"]
                word = text(m[0]) + text(m[1])  # played now if the short form was ambiguous
                out.append("undo 1")
            out.append("go " + word)
            past.append((b, white))
            b, white = play(b, m, promo), not white
        elif k == 17:
            out.append("moves")
        elif k == 18:
            out.append(r.choice(["status", "status", "pgn"]))
        elif k == 19:
            out.append("export")
        elif k == 20 and past:
            j = r.randrange(1, min(len(past), 5) + 1)
            out.append(f"undo {j}")
            b, white = past[-j]
            del past[-j:]
        else:
            out.append(r.choice(["go", "go O-O", "go e9", "go e4 e5", "go exd6", "go Nf3", "undo 0", "undo x", "undo 9999", "moves e2", "moves z9", "nope", "", "# x", "status now", "go O-O-O", "go e1g1 e8g8"]))
    return "\n".join(out + ["moves", "status", "export", "pgn"]) + "\n"


def fens(r):
    good = [START, "8/8/8/3pP3/8/8/8/K6k w - d6 0 9", "8/8/8/8/3Pp3/8/8/K6k b - d3 0 9", "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", "7k/5K2/6Q1/8/8/8/8/8 b - - 0 1", "8/8/8/8/8/8/8/K1kB4 w - - 0 1", "4k3/8/8/8/8/8/8/R3K2R w KQ - 100 90", "r3k2r/8/8/8/8/8/8/4K3 b kq - 3 4",
            "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", "k7/8/K7/8/8/8/8/7R w - - 9999 9999"]
    out = []
    for _ in range(40):
        f = r.choice(good)
        if r.randrange(2):
            i = r.randrange(len(f))
            f = f[:i] + r.choice("pPkKrRnN12345678/ -wbqd6") + f[i + r.randrange(2):]
        out += ["fen " + f, r.choice(["moves", "status"]), r.choice(["export", "pgn", "go Kb1", "go exd6", "go e5d6", "go O-O", "go O-O-O", "status"])]
    return "\n".join(out) + "\n"
