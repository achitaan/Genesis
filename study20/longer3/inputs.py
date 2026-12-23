"""Inputs for the third set of longer programs. compare.py runs each program on these and on damaged copies."""
import random


def cases():
    r = random.Random(30)
    out = []
    for make in (siphon, gates, dialer, reagent):
        for n in (10, 30, 100, 300) * 6 + (1500, 1500):
            out.append((make.__name__, make(r, n)))
    return out


def siphon(r, n, rows=0.45):
    """Statements on a few tables whose columns share names, so that joins and groups meet clashes."""
    tables = {}
    out = []

    def wrong(p=40):
        return r.randrange(p) == 0

    def value(t):
        if wrong():
            t = r.choice(["int", "text"])
        if r.randrange(9) == 0:
            return "null"
        if t == "int":
            return r.choice([str(r.randrange(10)), str(r.randrange(100)), f"-{r.randrange(1, 30)}", str(10 ** r.randrange(1, 25) + 7)])
        return f"'{r.choice(['', 'a', 'b', 'ab', 'Zed', 'x y', 'a,b', 'it', 'wide value here'])}'"

    def expr(cols, t, d=0):
        k = r.randrange(9) if d < 4 else 0
        mine = [c for c, u in cols.items() if u == t] or ["nope" if wrong(10) else "0" if t == "int" else "'q'"]
        if wrong(90):
            return expr(cols, "text" if t != "text" else "int", d + 1)
        if t == "bool":
            if k < 4:
                u = r.choice(["int", "int", "text"])
                return f"{expr(cols, u, d + 2)} {r.choice(['=', '!=', '<', '<=', '>', '>='])} {expr(cols, u, d + 2)}"
            if k == 4:
                return f"{expr(cols, r.choice(['int', 'text']), d + 2)} is null"
            if k == 5:
                return f"not {expr(cols, t, d + 1)}"
            if k == 6:
                return f"({expr(cols, t, d + 1)})"
            return f"{expr(cols, t, d + 1)} {r.choice(['and', 'or'])} {expr(cols, t, d + 1)}"
        if k < 4:
            return r.choice(mine)
        if k == 4 and not wrong():
            return value(t).replace("-", "- ")
        if k == 5:
            return f"({expr(cols, t, d + 1)})"
        if t == "int":
            if k == 6:
                return f"-{expr(cols, t, d + 1)}"
            return f"{expr(cols, t, d + 1)}{r.choice([' + ', ' - ', '*', ' * ', '/', ' / ', '-'])}{expr(cols, t, d + 1)}"
        return f"{expr(cols, t, d + 1)} + {expr(cols, t, d + 1)}"

    def column(cols):
        return "nope" if wrong() or not cols else r.choice(list(cols))

    def query():
        t = r.choice(list(tables))
        cols, parts = dict(tables[t]), [f"from {t if not wrong() else 'missing'}"]
        for _ in range(r.choice([0, 1, 1, 2, 2, 3, 4, 6])):
            k = r.randrange(8)
            if k < 2:
                parts.append("where " + expr(cols, "bool"))
            elif k == 2:
                c, u = r.choice([*cols, "extra", "more"]), r.choice(["int", "int", "text"])
                parts.append(f"set {c} = {expr(cols, u)}")
                cols[c] = u
            elif k == 3:
                o = r.choice(list(tables))
                a = column(cols)
                same = [c for c, u in tables[o].items() if u == cols.get(a)]
                b = r.choice(same) if same and not wrong(10) else column(tables[o])
                parts.append(f"join {o} on {a} = {b}")
                cols.update({c: u for c, u in tables[o].items() if c != b})
            elif k == 4:
                keys = r.sample(list(cols), min(len(cols), r.choice([1, 1, 2])))
                new, aggs = {c: cols[c] for c in keys}, []
                for i in range(r.choice([1, 2, 3])):
                    name = f"n{i}" if not wrong(20) else "n0"
                    ints = [c for c, u in cols.items() if u == "int"] or ["nope"]
                    f, c = r.choice([("count", ""), ("sum", " " + r.choice(ints)), ("max", " " + column(cols))])
                    aggs.append(f"{f}{c} as {name}")
                    new[name] = cols.get(c[1:], "int") if f == "max" else "int"
                parts.append(f"group {', '.join(keys)} : {', '.join(aggs)}")
                cols = new
            elif k == 5:
                parts.append("sort " + ", ".join(column(cols) + r.choice(["", " desc"]) for _ in range(r.choice([1, 1, 2, 3]))))
            elif k == 6:
                keep = r.sample(list(cols), r.randrange(1, len(cols) + 1))
                parts.append("keep " + ", ".join(keep + (keep[:1] if wrong(15) else [])))
                cols = {c: cols[c] for c in keep}
            else:
                parts.append(f"top {r.choice([0, 1, 3, 5, 100])}")
        return r.choice([" | ", "|", "  |  "]).join(parts)
    for _ in range(n):
        if not tables or len(tables) < 5 and r.randrange(12) == 0 or wrong(60):
            t = f"t{len(tables)}" if not tables or not wrong(8) else r.choice(list(tables))
            cs = r.sample(["id", "name", "qty", "kind", "price", "note", "ref"], r.randrange(1, 6))
            cols = {c: r.choice(["int", "int", "text"]) for c in cs}
            out.append(f"table {t} ({', '.join(f'{c} {u}' for c, u in cols.items())}{', id int, id text' if wrong() else ''})")
            tables.setdefault(t, cols)
        elif r.random() < rows:
            t = r.choice(list(tables))
            vs = [value(u) for u in tables[t].values()] + (["1"] if wrong() else [])
            out.append(f"row {t if not wrong() else 'gone'} ({', '.join(vs)})")
        elif r.randrange(15) == 0:
            out.append(r.choice(["", "# note", "  # note", "from", "row t0 (1", "from t0 | where", "from t0 where id = 1", "from t0 | top -1", "from t0 | where 'open", "table (id int)", "from t0 | group id", "from t0 | keep", "from t0 | set int = 1", "from t0 | where (id = 1", "from t0 | where id = 1 = 1", "from t0 | sort id asc", "from t0 ? x"]))
        else:
            out.append(query())
    return "\n".join(out) + "\n"


KINDS = {"not": (1, 1), "reg": (1, 1), "and": (2, 1), "or": (2, 1), "xor": (2, 1)}


def gates(r, n):
    """Chips that use earlier chips, then commands on loaded ones."""
    chips, out = {}, []

    def wrong(p=60):
        return r.randrange(p) == 0

    def chip():
        name = f"c{len(chips)}" if not wrong() else r.choice([*chips, "and", "end", "in"])
        ins = [f"a{i}" for i in range(r.randrange(1, 5))]
        have, parts, labels = list(ins), [], []
        for i in range(r.randrange(1, 9)):
            kind = r.choice([*KINDS] * 2 + [*chips] * 3) if not wrong() else "nand"
            k, m = chips[kind][:2] if kind in chips else KINDS.get(kind, (2, 1))
            args = [r.choice(have if not wrong(40) else [*have, "zz", "late0", "late1"]) for _ in range(k + wrong())]
            outs = [f"s{i}x{j}" for j in range(m + wrong())]
            if wrong():
                outs[0] = r.choice(have)
            labels.append((f"p{i}" if not wrong() else "p0", kind))
            parts.append(f"  {kind} {labels[-1][0]} {' '.join(args)} > {' '.join(outs)}")
            have += outs
        if r.randrange(3) == 0:  # A register that feeds back.
            parts.append(f"  xor fb state {r.choice(ins)} > next")
            parts.append("  reg keep next > state")
            have += ["next", "state"]
            labels += [("fb", "xor"), ("keep", "reg")]
        if wrong(25):
            parts.append("  and la late1 a0 > late0")
            parts.append("  or lb late0 a0 > late1")
        made = [x for x in have if x not in ins] or ins
        outs = r.sample(made, min(len(made), r.randrange(1, 5)))
        lines = [f"  in {' '.join(ins)}"] if r.randrange(2) else [f"  in {x}" for x in ins]
        lines += [f"  out {' '.join(outs + (outs[:1] if wrong() else []))}"] + parts
        if r.randrange(3) == 0:
            keep = [x for x in lines if x.startswith("  in ")]
            rest = [x for x in lines if not x.startswith("  in ")]
            r.shuffle(rest)
            lines = keep + rest
        out.append(f"chip {name}")
        out.extend(lines + (["  load c0"] if wrong() else []))
        out.append("end")
        if name not in chips:
            chips[name] = len(ins), len(outs), ins, have, labels
    for _ in range(max(2, min(12, n // 12))):
        chip()
    now = None

    def path(c, d=0):
        inner = [(a, k) for a, k in chips[c][4] if k in chips]
        if inner and d < 4 and r.randrange(2):
            a, k = r.choice(inner)
            return f"{a}.{path(k, d + 1)}"
        return r.choice(chips[c][3]) if not wrong(20) else "nowhere"
    while len(out) < n:
        k = r.randrange(16)
        if now is None or k == 0:
            now = r.choice(list(chips)) if not wrong(20) else "none"
            out.append(f"load {now}")
            now = now if now in chips else None
        elif k < 5:
            ins = r.sample(chips[now][2], r.randrange(1, len(chips[now][2]) + 1))
            out.append("set " + " ".join(f"{a}={r.randrange(2)}" for a in ins) + (f" {ins[0]}=1" if wrong(20) else " s0=1" if wrong(20) else ""))
        elif k < 7:
            out.append(f"tick {r.choice([1, 1, 2, 3, 10, 77])}")
        elif k < 9:
            out.append(f"fault {path(now)} {r.choice(['0', '1', 'off', 'off'])}")
        elif k < 12:
            out.append(f"peek {path(now)}")
        elif k == 12 and wrong(3):
            out.append(r.choice(["", "# x", "tick 0", "tick 01", "tick 10000", "set a0=2", "peek", "show all", "end", "in a", "fault a0", "chip", "Load c0", "chip Q", "peek a..b"]))
        elif k == 13:
            out.append("stats")
        else:
            out.append("show")
    return "\n".join(out + ["show", "stats"] + (["chip last", "  in a"] if r.randrange(3) == 0 else [])) + "\n"


def dialer(r, n):
    lines, groups, out = [], [], []
    names = [f"l{i}" for i in range(r.choice([3, 5, 9]))]

    def who():
        return r.choice(lines) if lines and r.randrange(50) else r.choice(["ghost", "g0"])

    def target():
        return r.choice(groups) if groups and r.randrange(3) == 0 else who()
    for i in range(n):
        k = r.randrange(24)
        if len(lines) < len(names) and (len(lines) < 3 or k == 0):
            lines.append(names[len(lines)])
            out.append(f"line {lines[-1]}")
        elif k == 1 and len(groups) < 4:
            ms = r.sample(lines, r.randrange(1, len(lines) + 1))
            out.append(f"group g{len(groups)} {' '.join(ms + (ms[:1] if r.randrange(12) == 0 else []))}")
            if len(ms) == len(set(ms)):
                groups.append(f"g{len(groups)}")
        elif k < 4:
            out.append(f"forward {who()} {r.choice(['always', 'busy', 'busy', 'noanswer', 'noanswer'])} {r.choice([target(), target(), 'off'])}")
        elif k < 10:
            out.append(f"call {who()} {target()}")
        elif k < 14:
            out.append(f"answer {who()}")
        elif k < 16:
            out.append(f"hang {who()}")
        elif k == 16:
            out.append(f"hold {who()}")
        elif k == 17:
            out.append(f"swap {who()}")
        elif k == 18:
            out.append(f"transfer {who()}")
        elif k < 22:
            out.append(f"wait {r.choice([1, 3, 7, 19, 20, 21, 65])}")
        elif k == 22:
            out.append(r.choice(["status", "calls" if i % 5 == 0 or n < 200 else "status"]))
        else:
            out.append(r.choice(["", "line l0", "line off", "line g0", "group g0 l0", "wait 0", "wait 05", "call l0", "nope", "Line x", "forward l0 never l1", "status now", "group gx ghost", "forward off busy l0"]))
    return "\n".join(out + ["status", "calls"]) + "\n"


REACTIONS = ["H2 + O2 -> H2O", "CH4 + O2 -> CO2 + H2O", "N2 + H2 -> NH3", "Fe + O2 -> Fe2O3", "Fe2O3 + CO -> Fe + CO2", "C + O2 -> CO2", "C + O2 -> CO", "CO + O2 -> CO2", "Ca(OH)2 + HCl -> CaCl2 + H2O", "NaOH + HCl -> NaCl + H2O",
             "H2 + Cl2 -> HCl", "Na + Cl2 -> NaCl", "Na + H2O -> NaOH + H2", "CaO + H2O -> Ca(OH)2", "Ca + O2 -> CaO", "H2O -> H2 + O2", "NH3 + O2 -> NO + H2O", "NO + O2 -> NO2", "KMnO4 + HCl -> KCl + MnCl2 + H2O + Cl2", "C6H12O6 + O2 -> CO2 + H2O",
             "CO2 + H2O -> C6H12O6 + O2", "Al2(SO4)3 + Ca(OH)2 -> Al(OH)3 + CaSO4", "H2O2 -> H2O + O2", "C + H2 -> C6H12O6", "KClO3 -> KCl + O2", "H2 + CO -> CH4 + H2O", "C + CO2 -> CO", "Na + O2 -> Na", "Xx + O2 -> XxO", "H2 + H2 -> H2"]
MASSES = {"H": "1.008", "O": "15.999", "C": "12.011", "N": "14", "Fe": "55.845", "Na": "22.99", "Cl": "35.45", "Ca": "40.078", "K": "39.1", "Mn": "54.938", "Al": "26.98", "S": "32.06"}


def reagent(r, n):
    names, out = [], [f"atom {s} {m}" for s, m in MASSES.items() if r.randrange(30)]
    known = sorted({f for x in REACTIONS for f in x.split() if f not in ("+", "->")})

    def qty():
        return r.choice([str(r.randrange(1, 9)), str(r.randrange(1, 100)), f"{r.randrange(9)}.{r.randrange(1, 99)}", f"{r.randrange(1, 9)}/{r.randrange(1, 9)}", "0.5"])

    def odd():
        return "".join(r.choice(["H", "O2", "C", "Fe3", "(OH)2", "(NH4)3", "((CH3)2N)4", "Cl", "Zz"]) for _ in range(r.randrange(1, 5)))
    while len(out) < n + len(MASSES):
        k = r.randrange(20)
        if len(names) < 12 and k < 5:
            names.append(f"r{len(names)}")
            out.append(f"react {names[-1]} {r.choice(REACTIONS)}")
        elif k < 9:
            out.append(f"add {r.choice(known)} {qty()} {r.choice(['mol', 'g'])}")
        elif k < 12 and names:
            out.append(f"run {r.choice(names)}" + r.choice(["", " " + qty()]))
        elif k < 16:
            out.append(f"make {r.choice(known)} {qty()}")
        elif k == 16:
            out.append(f"mass {r.choice([odd(), r.choice(known)])}")
        elif k == 17:
            out.append("stock")
        elif k == 18:
            out.append(r.choice(["", "atom H 2", "atom hh 3", "mass h2", "mass (H2", "mass H02", "mass ()2", "add H2 0 mol", "add H2 1/0 mol", "add H2 3 kg", "run zz", "run r0 0", "react r0 H2 + O2 -> H2O", "react q H2 O2 -> H2O", "react q -> H2", "make H2", "stock now", "add H2O 1. g", "mass H2)3", "atom S 7/0"]))
        elif len(names) < 20:
            names.append(f"r{len(names)}")
            out.append(f"react {names[-1]} {odd()} + {odd()} -> {odd()}")
        else:
            out.append("stock")
    return "\n".join(out + ["stock"]) + "\n"
