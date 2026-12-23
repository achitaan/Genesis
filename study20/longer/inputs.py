"""Inputs for the longer programs. compare.py runs each program on these and on damaged copies."""
import random
import re
from pathlib import Path

EXAMPLES = re.findall(r"Example:\n(.*?)\n\n(?:Output|With)", (Path(__file__).parent / "tasks.txt").read_text(), re.S)

WICK = r'''
fn fib(n) { if n < 2 { return n; } return fib(n - 1) + fib(n - 2); }
print fib(16), 2 * 3 + 4 * -5 / 3 % 7, "a" + "b", [1, "x", [nil, true]], fib, fn(a) { return a; };
let i = 0; let seen = [];
while i < 30 { set seen = push(seen, i * i % 7); set i = i + 1; }
print seen, len(seen), seen == push(seen, 1), seen[3], "hello"[1], str(seen), len;
fn counter() { let c = 0; return fn() { set c = c + 1; return c; }; }
let a = counter(); let b = counter(); a(); a(); print a(), b(), a == b, a == a, not a == b;
if i > 100 { print 1; } else if i == 30 { print "thirty"; } else { print "other"; }
let big = 1; set i = 0; while i < 60 { set big = big * 97 + i; set i = i + 1; } print big, big / 10007, -big % 1000003;
fn sort(xs) { if len(xs) < 2 { return xs; } let p = xs[0]; let lo = []; let hi = []; let k = 1;
  while k < len(xs) { if xs[k] < p { set lo = push(lo, xs[k]); } else { set hi = push(hi, xs[k]); } set k = k + 1; }
  return sort(lo) + [p] + sort(hi); }
print sort([5, 3, 9, 1, 5, 0]), sort(["pear", "fig", "apple"]);
fn nothing() {} print nothing(), true or 1, false and 1, 1 == true, [1, [2]] == [1, [2]], "a" < "b", nil == nil;
fn deep(n) { if n == 0 { return 0; } return 1 + deep(n - 1); } print deep(99);
'''
FAILS = ["print 1 + true;", "print x;", "let a = 1; let a = 2;", "print 1 / 0;", "print [1][1];", "print [1][-1];", "fn f(a) {} f();", "fn f(n) { return f(n + 1); } f(0);", "set q = 1;", "print len(3);",
         "if 1 {}", "while nil {}", "print not 1;", "print 1 and true;", "print -\"a\";", "1(2);", "print \"a\" < 1;", "push(1, 2);", "len(1, 2);", "print \"ab\"[true];", "print [1] < [2];", "let y = \"open", "print 1 $ 2;",
         "return 1;", "fn f(a, a) {}", "print 1 < 2 < 3;", "print (1;", "print 1", "{ }", "let fn = 1;", "print [1,];", "if true { print 1; } else print 2;", "fn(a) { return a; }(3);", "print fn(a) { return a; }(3);", "# only a comment", ""]


def cases():
    r = random.Random(20)
    out = [(t, e + "\n") for t, e in zip(["wick", "wick", "vault", "harbor", "folio"], EXAMPLES)]
    out.append(("folio", EXAMPLES[4].replace("render", "audit", 1) + "\n"))
    for mode in ("run", "format"):
        out.append(("wick", mode + WICK))
        for k, f in enumerate(FAILS):
            out.append(("wick", f"{mode}\nprint \"start\";\n{f}\n" if k % 2 else f"{mode}\n# note\n{f}"))
        for k in range(40 if mode == "run" else 8):
            out.append(("wick", mode + "\n" + program(r, 4 + 6 * (k % 8))))
    out.append(("wick", "walk\nprint 1;\n"))
    for n in (5, 20, 60, 200, 800, 3000) * 2:
        out += [("vault", vault(r, n)), ("harbor", harbor(r, n)), ("folio", folio(r, n))]
    return out


def program(r, n):
    """Mostly well-typed programs, with an odd operand now and then."""
    kinds = {"i": ["a", "b", "count"], "s": ["word", "name"], "b": ["flag"], "l": ["items", "rows"]}

    def e(t, d=0):
        if r.randrange(60) == 0:
            t = r.choice("isbln")
        a = lambda u: e(u, d + 1)
        op = lambda *ops: r.choice(ops) if r.randrange(2) else f" {r.choice(ops)} "
        if t == "n":
            return r.choice(["nil", "f", "len", "fn(q) { return q; }", "missing"])
        if d > 3 or r.randrange(3) == 0:
            return r.choice(kinds[t] + {"i": ["7", "0", "12", "007", str(10**20)], "s": ['"s"', '"caf\u00e9"', '""'], "b": ["true", "false"], "l": ["[]", "[1, \"x\", nil]"]}[t])
        k = r.randrange(6)
        if t == "i":
            return [lambda: f"{a('i')}{op('+', '-', '*')}{a('i')}", lambda: f"({a('i')}){op('/', '%')}{r.choice(['7', '-3', 'a', '1'])}", lambda: f"-{e('i', 9)}", lambda: f"len({a(r.choice('ls'))})", lambda: f"add({a('i')}, {a('i')})", lambda: f"[{a('i')}, {a('i')}][{r.choice(['0', '1', '1', 'count'])}]"][k]()
        if t == "s":
            return [lambda: f"{a('s')}{op('+')}{a('s')}", lambda: f"str({a(r.choice('isbln'))})", lambda: f"({a('s')} + \"z\")[0]", lambda: f"f({a('s')})[1]", lambda: f"({a('s')})", lambda: f"str({a('l')})"][k]()
        if t == "b":
            u = r.choice("is")
            return [lambda: f"{a(u)}{op('<', '<=', '>', '>=')}{a(u)}", lambda: f"({a(u)}{op('==', '!=')}{a(r.choice('isbl'))})", lambda: f"(not {a('b')})", lambda: f"({a('b')} and {a('b')})", lambda: f"({a('b')} or {a('b')})", lambda: f"{a('l')} == {a('l')}"][k]()
        return [lambda: f"push({a('l')}, {a(r.choice('isbl'))})", lambda: f"[{a('i')}, {a('s')}]", lambda: f"{a('l')} + {a('l')}", lambda: f"f({a(r.choice('isb'))})", lambda: f"[{a('l')}]", lambda: f"fn(q) {{ return push(q, 1); }}({a('l')})"][k]()

    def s(d=0):
        k = r.randrange(9) if d < 3 else r.randrange(4)
        if k < 2:
            return f"print {e(r.choice('isbl'))}, {e(r.choice('isbln'), 3)};"
        t = r.choice("isbl")
        if k < 4:
            return f"set {r.choice(kinds[t])} = {e(t, 1)};"
        body = "\n".join(s(d + 1) for _ in range(r.randrange(4)))
        i = r.randrange(9**9)
        return [lambda: f"if {e('b')} {{ {body} }}", lambda: f"if {e('b')} {{ {body} }} else if {e('b')} {{ {s(d + 1)} }} else {{ {body} }}",
                lambda: f"let k{i} = {e(t)}; print k{i};", lambda: f"let w{i} = 0; while w{i} < {r.randrange(5)} {{ set w{i} = w{i} + 1; {body} }}",
                lambda: f"fn g{i}(a, word) {{ {body} if {e('b')} {{ return a; }} let own = word; return own; }} print g{i}({e('i')}, {e('s')});"][k - 4]()
    start = 'let a = 3; let b = -8; let count = 0; let word = "text"; let name = "n"; let flag = true; let items = [1, 2, 3]; let rows = [[1], ["r"]];\nfn f(x) { return [x, str(x)]; }\nfn add(x, y) { return x + y; }\n'
    return start + "\n".join(s() for _ in range(n)) + "\nprint a, b, count, word, name, flag, items, rows;\n"


def vault(r, n):
    paths = ["a.txt", "b/c.txt", "readme", "x_1-2", "Bad Name", "z"]
    branches = ["main", "dev", "topic", "c1", "c12", "fix.1", "UP"]
    text = lambda: r.choice(["one", "two", "three  spaced words", "caf\u00e9", "~", "1"])
    rev = lambda: r.choice(branches + [f"c{r.randrange(1, 9)}"])
    out = ["write a.txt one", "commit first", "branch dev"]
    for _ in range(n):
        out.append(pick(r.randrange(24), r, paths, branches, text, rev))
        if r.randrange(6) == 0:
            # A pair of edits that meet in a merge.
            p = r.choice(paths[:4])
            out += ["commit save", "switch dev", f"write {p} {text()}", "commit left", "switch main", f"write {p} {text()}", "commit right", "merge dev", "status", f"take {p} {r.choice(['ours', 'theirs'])}", r.choice(["commit joined", "abort"])]
    return "\n".join(out + ["status", "log", "history a.txt"]) + "\n"


def pick(k, r, paths, branches, text, rev):
    if k < 7:
        return f"write {r.choice(paths)} {text()}"
    if k < 12:
        return f"commit {text()}"
    return [f"remove {r.choice(paths)}", f"show {r.choice(paths)}", f"branch {r.choice(branches)}", f"switch {r.choice(branches)}", f"merge {r.choice(branches)}", f"take {r.choice(paths[:4])} {r.choice(['ours', 'theirs', 'none'])}",
            r.choice(["abort", "status extra"]), "status", "log", f"history {r.choice(paths)}", f"diff {rev()} {rev()}", r.choice(["", "  ", "help", "commit", "write a"])][k - 12]


def harbor(r, n):
    n = min(n, 400)
    out = [f"limit {r.choice([10, 50, 200, 2000])}", f"cranes {r.randrange(1, 9)} {r.randrange(1, 30)} {r.randrange(1, 5)}"]
    t = 0
    for _ in range(r.randrange(2 + n // 5)):
        t += r.randrange(1, 9)
        out.append(f"tide {t} {r.randrange(-3, 5)}")
    out += [f"berth b{i} {r.randrange(50, 200)} {r.randrange(6, 14)}" for i in range(r.randrange(1, 3 + n // 10))]
    out += [f"ship s{i} {r.randrange(40, 180)} {r.randrange(4, 13)} {r.randrange(1, 90)} {r.randrange(1 + n)} {r.randrange(4)}" for i in range(n)]
    out += ["", "  # note"] + [f"report {x}" for x in ("log", "ships", "berths", "summary", "summary")]
    if r.randrange(3) == 0:
        out += ["limit 4", "ship s0 1 1 1 1 1", "berth q 0 4", "tide 1 1", "report all", "dock 4", "ship z 1 x 1 1 1"]
        r.shuffle(out)
    return "\n".join(out) + "\n"


def folio(r, n):
    n = min(n, 800)
    words = "plain text is durable and the numbers in a long column were counted twice caf\u00e9 extraordinarily-long-hyphenated-word".split()
    labels = [f"l{i}" for i in range(2 + n // 4)]
    text = lambda k: " ".join(r.choice(words) if r.randrange(9) else r.choice(["{%s}" % r.choice(labels), "{Bad One}", "{", "x{}"]) for _ in range(r.randrange(1, k)))
    out, refs = [], []
    if r.randrange(4):
        out.append(f"@width {r.randrange(30, 101)}")
    if r.randrange(2):
        out.append("@contents")
    for i, x in enumerate(labels):
        k = i % 3
        if k == 0:
            out.append(f"@section {x} Title {text(4).replace('{', '(')}")
        elif k == 1:
            cols = r.randrange(1, 5)
            rows = [" | ".join(r.choice([str(r.randrange(999)), f"{r.randrange(99)}.5", "-3", "word"] if c else ["name", "other one"]) for c in range(cols)) for _ in range(r.randrange(1, 7))]
            out.append(f"@table {x} Caption  here\n" + "\n".join(rows))
        else:
            out.append(f"@note {x} {text(20)}\n{text(9)}")
            refs.append("{%s}" % x)
        if r.randrange(2):
            out.append("\n".join(text(30) for _ in range(r.randrange(1, 5))))
        if r.randrange(3) == 0:
            out.append("\n".join(r.choice(["* ", "* ", ""]) + text(25) for _ in range(5)))
    out.append("See " + " ".join(refs))
    if r.randrange(4) == 0:
        out += ["@width 20", "@section", "@table l1 Again", "@figure x y\nmore", "@note lost", "@table t3 Rows\na | b\nc", "{nowhere} here", "@section s9 Two\nlines"]
        r.shuffle(out)
    return r.choice(["render", "audit"]) + "\n" + "\n\n".join(out) + "\n"
