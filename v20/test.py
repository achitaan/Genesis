#!/usr/bin/env python3
"""Compare native builds with CPython on small programs, and check what the prover reports."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import background
import cases
import check
import explore
import genesis  # noqa: E402
import sandbox
from cases import Case  # noqa: E402
from types_ import Refused  # noqa: E402

# Programs whose output, exit code and error must match CPython.
SAME = {
    "integers": "x = 2**62\nfor i in range(5):\n    x = x * 7 - i\n    print(x, -x // 3, -x % 7, x >> 9, x & 255)\nprint(-7 // 2, -7 % 3, 7 // -2, abs(-5), divmod(-9, 4), pow(3, 50, 7))\n",
    "int_edges": "m = 4611686018427387903\nprint(m + 1, -m - 1, -m - 2, m * m, (m + 1) - 1)\nprint(int(' -12_3 '), int('ff', 16), int('\u0663'), hash_free := 5)\n",
    "text": "s = 'a,b,,c'\nprint(s.split(','), s.split(',', 1), s.rsplit(',', 1), s.partition(','), s.rpartition(','), s[::-1], s[1:-1])\nprint('  x y '.strip(), 'aXbX'.replace('X', '--'), 'abc'.find('c'), 'abc'.rfind('z'), 'a b'.title(), 'x'.zfill(4))\n",
    "unicode": "s = 'na\u00efve \u2603!'\nprint(len(s), s[2], s[-2:], s.find('v'), [c for c in s][:3], repr('\\t\\x01\u00e9'))\nprint('\u00b2'.isdigit(), '\u00b2'.isdecimal(), '\u00e9'.isalpha())\n",
    "formats": "x = 1234567\ny = 3.14159\nprint(f'{x:,} {x:>10} {x:<10}| {x:010d} {x:x} {y:.2f} {y:8.3f} {y!r} {\"ab\":^6}|')\nprint('%d %s %5d %-5d| %05d %.3f %%' % (x, 'q', 42, 42, -42, y))\nprint('{} {:>4} {0}'.format(1, 2) if False else '{0} {1:>4} {0}'.format(1, 2))\n",
    "floats": "print(0.1 + 0.2, 1e16, 1e-5, 1.0, 7 / 2, 10**20 / 3, round(2.5), round(2.675, 2), 1e22, 5 // 0.3, -5.5 % 2)\nprint(float('1e3'), int(3.9), float('inf'))\n",
    "containers": "d = {'b': [1, 2], 'a': [3]}\nd['c'] = []\ndel d['b']\nd['b'] = [9]\nprint(d, list(d), sorted(d), (1,), [], (), {1: (2, 'x')}, [True, None])\nd['a'] += [4, 5]\nprint(d.pop('zz', None), d.get('a'), len(d), d)\n",
    "churn": "d = {}\nfor i in range(5000):\n    d[i] = i\n    if i % 3:\n        del d[i]\n    if i > 50 and i - 50 in d:\n        del d[i - 50]\nprint(len(d), sum(d))\nq = {}\nfor i in range(1000):\n    q['k'] = i\n    q[str(i)] = i\n    q.pop(str(i))\nprint(q)\n",
    "closures": "def outer(n):\n    total = 0\n    seen = []\n    def add(x):\n        nonlocal total\n        total += x\n        seen.append(x)\n        if x > 0:\n            add(x - 1)\n    add(n)\n    return total, seen\nprint(outer(4))\n",
    "narrowing": "def num(s):\n    return int(s) if s.isdecimal() else None\nfor w in '1 x 22'.split():\n    v = num(w)\n    if v is None:\n        print('bad', w)\n        continue\n    print(v + 1)\nvals = {'a': 1, 'b': '#E'}\nprint(sum(isinstance(v, str) for v in vals.values()), [v for v in vals.values() if not isinstance(v, str)])\n",
    "order": "log = []\ndef f(x):\n    log.append(x)\n    return x\nt = (f(1), f(2), f(3))\nprint(t, f(4) - f(5) * f(6), [f(7), f(8)], {f(9): f(10)}, log)\nprint(max(f(11), f(12)), f(1) < f(2), log)\n",
    "heap": "import heapq\nh = []\nfor x in [5, 1, 4, 1, 5, 9, 2, 6]:\n    heapq.heappush(h, (x, -x))\nprint(h)\nwhile h:\n    print(heapq.heappop(h), end=' ')\nprint()\n",
    "sorting": "r = [('b', 2), ('a', 2), ('c', 1)]\nprint(sorted(r, key=lambda t: t[1]), sorted(r, key=lambda t: t[1], reverse=True), max(r, key=lambda t: t[1]), min(r))\nr.sort(key=lambda t: (-t[1], t[0]))\nprint(r)\n",
    "library": "from collections import Counter, defaultdict, deque\nc = Counter('mississippi')\nprint(c.most_common(2), c['z'], c)\nd = defaultdict(list)\nd['x'].append(1)\nprint(d['x'], d['y'], len(d))\nq = deque([1, 2, 3], maxlen=3)\nq.append(4)\nprint(q, q.popleft(), list(q))\n",
    "classes": "from dataclasses import dataclass\nclass Acc:\n    def __init__(self, n):\n        self.n = n\n        self.log = []\n    def add(self, x):\n        self.n += x\n        self.log.append(x)\n        return self\n@dataclass\nclass P:\n    x: int\n    y: int = 3\na = Acc(5)\na.add(2).add(3)\np = P(1)\np.y += a.n\nprint(a.n, a.log, p.x, p.y)\n",
    "handled": "class Bad(Exception):\n    pass\ndef f(s):\n    if s == 'q':\n        raise Bad('no ' + s)\n    return 10 // int(s)\nfor s in ['5', '0', 'x', 'q']:\n    try:\n        print(f(s))\n    except (ValueError, ZeroDivisionError) as e:\n        print('err', e)\n    except Bad as e:\n        print('bad', e)\n    else:\n        print('fine')\n",
    "loops": "for i in range(3):\n    for j in range(5):\n        if j == i:\n            break\n    else:\n        print('never')\n    print(i, j)\nelse:\n    print('end')\nfor a, (b, *c) in [(1, (2, 3, 4))]:\n    print(a, b, c)\n",
    "sets": "a = {1, 2, 3}\nb = {3, 4}\nprint(a & b, sorted(a | b), sorted(a - b), a <= b, {1} <= a, a.isdisjoint(b))\na -= b\nprint(len(a), 3 in a)\n",
    "input": "import sys\nrows = [l.split() for l in sys.stdin]\nprint(rows, *rows[0], sep='|')\nn, *rest = rows[1]\nprint(n, rest)\n",
    "fail_index": "import sys\nx = sys.stdin.read().split()\nprint(x[0])\nprint(x[99])\n",
    "fail_key": "d = {'a': 1}\nfor k in ['a', 'b c']:\n    print(d[k])\n",
    "fail_value": "import sys\nprint(int(sys.stdin.read()))\n",
    "fail_zero": "import sys\nprint(5 // (len(sys.stdin.read()) - 14))\n",
    "fail_unbound": "import sys\nif len(sys.stdin.read()) > 99:\n    x = 1\nprint(x)\n",
    "fail_unbound_local": "def f(s):\n    if len(s) > 9:\n        x = 1\n    return x\nprint(f('a'))\n",
    "fail_unpack": "import sys\na, b = sys.stdin.read().split()\n",
    "fail_empty": "xs = []\nxs.append(3)\nxs.pop()\nprint(max(xs))\n",
    "fail_changed": "d = {1: 1, 2: 2}\nfor k in d:\n    d[k + 10] = 1\n",
    "fail_recursion": "def f(n):\n    return f(n + 1) + 1 if n >= 0 else 0\nprint(f(0))\n",
    "fail_exit": "import sys\nprint('partial')\nsys.exit('stopped')\n",
}
DATA = "a b c\nd e  \n\n"

# Programs with the number of run-time checks and unproved loops the prover must report.
PROOFS = {
    "loop index": ("xs = [3, 1, 2]\nfor i in range(len(xs)):\n    print(xs[i])\n", 0),
    "past the end": ("xs = 'a b'.split()\nfor i in range(len(xs) + 1):\n    print(xs[i])\n", 1),
    "shrinking list": ("xs = 'a b'.split()\nfor i in range(len(xs)):\n    print(xs[i])\n    xs.pop()\n", 1),
    "length test": ("f = 'a b'.split()\nif len(f) == 2:\n    print(f[0], f[1])\n", 0),
    "key loop": ("d = {'a': 1}\nfor k in sorted(d):\n    print(d[k])\n", 0),
    "deleted key": ("d = {'a': 1}\nfor k in list(d):\n    del d['a']\n    print(d[k])\n", 2),
    "aliased list": ("xs = 'a b'.split()\nys = xs\nif len(xs) > 1:\n    ys.clear()\n    print(xs[1])\n", 1),
    "cleared by a call": ("xs = 'a b'.split()\ndef f():\n    xs.clear()\nif len(xs) > 1:\n    f()\n    print(xs[1])\n", 1),
    "digits": ("s = str('12')\nif s.isascii() and s.isdigit():\n    print(int(s))\n", 0),
    "digits outside ASCII": ("s = str('12')\nif s.isdigit():\n    print(int(s))\n", 1),
    "divisor": ("n = len('abc'.split())\nprint(7 // n if n else 0)\n", 0),
    "possible zero": ("n = len('abc'.split())\nprint(7 // n)\n", 1),
    "queue ends": ("q = [1, 2]\nwhile q:\n    print(q.pop())\n", 0),
    "queue may grow": ("q = [1, 2]\nwhile q:\n    x = q.pop()\n    q.append(x)\n", 1),
    "handler": ("try:\n    print(int(str('x')))\nexcept ValueError:\n    print('no')\n", 0),
    "wrong handler": ("try:\n    print(int(str('x')))\nexcept KeyError:\n    print('no')\n", 1),
    "assert": ("xs = 'a b'.split()\nassert len(xs) > 1\nprint(xs[1])\n", 0),
    "swapped names": ("a, b = 5, 0\na, b = b, a\nprint(10 // a if b else 0)\n", 1),
}
REFUSED = {
    "import": "import socket\nprint(socket.AF_INET)\n",
    "exec": "exec('x = 1')\n",
}

SAME |= {p.stem: p.read_text() for p in sorted((HERE / "programs").glob("*.py"))}
# Smaller ones share a file: "### name", then the program.
SAME |= {p.split("\n", 1)[0]: p.split("\n", 1)[1] for p in ("\n" + (HERE / "programs/snippets.txt").read_text()).split("\n### ")[1:]}
WITH_FILES = {p.split("\n", 1)[0]: p.split("\n", 1)[1] for p in ("\n" + (HERE / "programs/files.txt").read_text()).split("\n### ")[1:]}

# Programs of several files: "=== path", then the file. main.py starts them.
SEVERAL = {p.split("\n", 1)[0]: p.split("\n", 1)[1] for p in ("\n" + (HERE / "programs/several.txt").read_text()).split("\n### ")[1:]}
# What a program of several files must not do, with the place and part of the message.
SEVERAL_REFUSED = {
    "no such name": ("=== main.py\nimport a\nfrom a import zap\n=== a.py\nx = 1\n", "main.py:2: cannot import name 'zap'"),
    "no such attribute": ("=== main.py\nimport a\nprint(a.zap)\n=== a.py\nx = 1\n", "main.py:2: module 'a' has no attribute 'zap'"),
    "too early": ("=== main.py\nimport a\n=== a.py\nfrom b import f\ndef g(): return 1\n=== b.py\nfrom a import g\ndef f(): return g()\n", "b.py:1: a imports this file before it has defined g"),
    "syntax": ("=== main.py\nimport p.a\n=== p/a.py\nx = 1\ny = (\n", "p/a.py:2: '(' was never closed"),
    "place": ("=== main.py\n\nimport a\n=== a.py\n\n\nimport socket\nprint(socket.AF_INET)\n", "a.py:3: "),
    "prints early": ("=== main.py\ndef f():\n    import a\nprint(1)\nf()\n=== a.py\nprint(2)\n", "a.py:1: this file is first imported inside a function"),
}


PLAIN = ("build", "--no-check", "--no-fallback")


def run(cmd):
    r = subprocess.run(cmd, input=DATA.encode(), capture_output=True, timeout=20)
    err = r.stderr.decode().strip().splitlines()[-1:] or [""]
    err = err[0].split(".py:", 1)[1].split(": ", 1)[1] if ".py:" in err[0] else err[0]
    return r.returncode, r.stdout.decode(), err


def same(item):
    name, src = item
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / f"{name}.py"
        p.write_text(src)
        b = subprocess.run([sys.executable, HERE / "genesis.py", *PLAIN, p, "-o", f"{tmp}/x"], capture_output=True, text=True)
        if b.returncode:
            return name, "does not build: " + b.stderr[:900]
        want, got = run([sys.executable, "-I", p]), run([f"{tmp}/x"])
        return name, None if want == got else f"\n  python  {want}\n  genesis {got}"


def count(src):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "p.py"
        p.write_text(src)
        return genesis.report(genesis.analyse(p)).open


def falls_back():
    """A program that can't be compiled runs with CPython, the build says so, and the others are native."""
    unusual = "from __future__ import annotations\nimport sys, symtable\nfrom dataclasses import dataclass\n@dataclass\nclass P:\n    x: int\nprint(P(3), __name__, sys.argv[1:], '\u00e9', len(list(symtable.symtable('x = 1', 'f', 'exec').get_symbols())))\nsys.exit(3)\n"
    with tempfile.TemporaryDirectory() as tmp:
        for name, text, native in (("a", unusual, False), ("b", "print(1)\n", True)):
            src, out = Path(tmp) / f"{name}.py", Path(tmp) / name
            src.write_text(text, encoding="utf-8")
            r = subprocess.run([sys.executable, HERE / "genesis.py", *PLAIN[:2], src, "-o", out], capture_output=True, text=True)
            if r.returncode or ("NOT NATIVE" in r.stderr) == native or (out.read_bytes()[:4] == b"\x7fELF") != native:
                return f"building {name}: {r.stderr}"
            want, got = (subprocess.run([*cmd, "q"], capture_output=True) for cmd in ([sys.executable, src], [out]))
            if (want.stdout, want.returncode) != (got.stdout, got.returncode):
                return f"running {name}: {got.stdout} {got.stderr}"
    return None


def defaults():
    """What a build does and says without options, and with those that turn the check and the fallback off."""
    right = "import sys\nprint(sum(int(x) for x in sys.stdin.read().split() if x.isdigit()))\n"
    refused = "import symtable, sys\nprint(len(symtable.symtable('x = 1', 'f', 'exec').get_symbols()), sys.stdin.read())\n"
    late = "import sys\nw = sys.stdin.read().split()\nclass A:\n    def __init__(self): self.x = self.y = 0\na = A()\nif len(w) > 1: setattr(a, w[0] + w[1], 1)\nprint(len(w), a.x)\n"  # stops when it runs
    outside = "open('/nowhere/genesis', 'w').write('x')\nimport subprocess\nsubprocess.run(['touch', 'started'])\n"
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in (("right", right), ("refused", refused), ("late", late), ("outside", outside), ("wrong", "x = = 1\n")):
            Path(tmp, f"{name}.py").write_text(text)
        Path(tmp, "sample").write_text("a b\n")

        def genesis_(*args):
            r = subprocess.run([sys.executable, HERE / "genesis.py", *args], capture_output=True, text=True, cwd=tmp, input="3 4\n")
            return r.returncode, r.stderr, r.stdout
        for args, status, native, says, not_ in (
                (("right.py",), 0, True, ("native, matches Python on", "No typical input was given"), "NOT NATIVE"),
                (("right.py", "--sample", "sample"), 0, True, ("native, matches Python on",), "No typical input"),
                (("right.py", "--no-check"), 0, True, ("native, not checked against Python",), "matches"),
                (("refused.py",), 0, False, ("symtable", "NOT NATIVE: refused runs with Python"), "matches"),
                (("refused.py", "--no-fallback"), 1, None, ("symtable",), "NOT NATIVE"),
                (("refused.py", "--strict"), 1, None, ("symtable",), "NOT NATIVE"),
                (("late.py", "--sample", "sample"), 0, False, ("differs from Python", "NOT NATIVE: late runs with Python"), "matches"),
                (("late.py", "--sample", "sample", "--no-fallback"), 1, None, ("differs from Python",), "NOT NATIVE"),
                (("late.py", "--no-check"), 0, True, ("not checked",), "NOT NATIVE"),
                (("late.py", "--same-as", "right.py"), 1, None, ("differs from Python",), "NOT NATIVE"),
                (("outside.py",), 0, False, ("NOT NATIVE",), "matches"),
                (("wrong.py",), 1, None, ("wrong.py:1:",), "NOT NATIVE"),
                (("none.py",), 2, None, ("there is no file none.py",), "NOT NATIVE"),
                (("right.py", "--same-as", "right.py", "--fallback"), 2, None, ("--fallback goes with",), "NOT NATIVE"),
                (("right.py", "--no-check", "--sample", "sample"), 2, None, ("go with the check",), "NOT NATIVE")):
            out = Path(tmp, args[0][:-3])
            out.unlink(missing_ok=True)
            code, said, _ = genesis_("build", *args)
            kind = out.read_bytes()[:4] == b"\x7fELF" if out.exists() else None
            if code != status or kind != native or not all(x in said for x in says) or not_ in said:
                return f"{' '.join(args)}: {code} {kind} {said}"
        if Path(tmp, "started").exists():
            return "the check started a program that the compiler refuses"
        code, said, printed = genesis_("run", "refused.py")
        if code or "NOT NATIVE: the program runs with Python" not in said or printed != "1 3 4\n\n":
            return f"run: {code} {said} {printed}"
        # A build that is not native is told also when a newer one follows.
        genesis_("build", "--background", "refused.py", "-o", "x")
        shutil.copy(f"{tmp}/right.py", f"{tmp}/refused.py")
        genesis_("build", "--background", "refused.py", "-o", "x")
        code, said, _ = genesis_("wait", "refused.py", "-o", "x")
        if code or "NOT NATIVE" not in said or "native, matches" not in said:
            return f"in the background: {code} {said}"
    return None


def checks():
    """--check hands over a build that does what Python does, and tells when another program does not."""
    text = "import sys\nfor line in sys.stdin:\n    w = line.split()\n    if w and w[0] == 'twice':\n        print(int(w[1]) * 2)\n    else:\n        print('no', len(w))\n"
    with tempfile.TemporaryDirectory() as tmp:
        src, other, sample = Path(tmp) / "p.py", Path(tmp) / "other", Path(tmp) / "sample"
        src.write_text(text)
        sample.write_text("twice 4\nx\n")
        r = subprocess.run([sys.executable, HERE / "genesis.py", "build", "--check", "--sample", sample, src, "-o", f"{tmp}/x"], capture_output=True, text=True)
        if r.returncode or "matches Python on" not in r.stderr or not Path(f"{tmp}/x").exists():
            return f"a right build: {r.stderr}"
        other.write_text(f"#!{sys.executable}\n" + text.replace("* 2", "+ 4"))
        other.chmod(0o755)
        python = check.Python(src, [Case(b"twice 4\n")], runs=300)
        try:
            found = check.compare(*python.results(), other, src)
        finally:
            python.close()
        if not found.differ or not found.example[0].stdin.startswith(b"twice"):
            return f"a wrong build: {found.text()}"
    return None


def checks_files():
    """--check --case also compares the files that a program leaves, for many command lines."""
    text = """import argparse

p = argparse.ArgumentParser()
p.add_argument("source")
p.add_argument("-o", "--out", default="total.txt")
p.add_argument("--twice", action="store_true")
a = p.parse_args()
with open(a.source) as f:
    total = sum(int(line) for line in f if line.strip())
with open(a.out, "w") as f:
    f.write(f"total {total * 2 if a.twice else total}\\n")
print("done")
"""
    given = Case(b"", ("numbers", "-o", "a file"), (("empty/", b""), ("numbers", b"1\n2\n40\n")))
    with tempfile.TemporaryDirectory() as tmp:
        src, folder = Path(tmp) / "p.py", Path(tmp) / "case"
        src.write_text(text)
        cases.save(given, folder)
        if cases.read([], [folder]) != [given]:
            return "a case is not read as it was written"
        r = subprocess.run([sys.executable, HERE / "genesis.py", "build", "--case", folder, src, "-o", f"{tmp}/x"], capture_output=True, text=True)
        if r.returncode or "matches Python on" not in r.stderr or not Path(f"{tmp}/x").exists():
            return f"a right build: {r.stderr}"
        other = Path(tmp) / "other" / src.name  # the same name, because the program prints it
        other.parent.mkdir()
        other.write_text(f"#!{sys.executable}\n" + text.replace("total * 2", "total * 3"))
        other.chmod(0o755)
        python = check.Python(src, [given], runs=300)
        try:
            records, reached = python.results()
            found = check.compare(records, reached, other, src)
        finally:
            python.close()
        if not found.differ or "the file " not in found.text() or "--twice" not in found.example[0].args:
            return f"a wrong file: {found.text()}"
        if len({r[0].args for r in records}) < 20 or len({r[0].files for r in records}) < 20:
            return "too few command lines or files were tried"
    return None


# The folder that each program of programs/files.txt starts in.
FILES = (("a.txt", b"one\ntwo words\nthree\n"), ("bad.bin", b"ab\xff\ncd\xc3\n"), ("c.ini", b"[one]\nk = v = 1\n"), ("crlf.txt", b"a\r\nb\rc\n"), ("d/", b""), ("d/e.txt", b"eee\n"), ("d/skip/", b""), ("d/skip/s.txt", b"s\n"),
         ("d/sub/", b""), ("d/sub/f.md", b"f\n"), ("s.json", b'{"n": 3, "items": [{"name": "a", "q": 2}, {"name": "b", "q": 5}]}\n'), ("t.csv", b'a,b\n1,"x, y"\n2,z\n'))


def with_files(item):
    """A small program that works with files gives the output, status and files of Python."""
    name, src = item
    case = Case(b"in 1\nin 2\n", (), FILES)
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / f"{name}.py"
        p.write_text(src)
        b = subprocess.run([sys.executable, HERE / "genesis.py", *PLAIN, p, "-o", f"{tmp}/x"], capture_output=True, text=True)
        if b.returncode:
            return name, "does not build: " + b.stderr[:900]
        want, got = (check.once(c, case, 20, tmp) for c in ([sys.executable, "-I", str(p)], [f"{tmp}/x"]))
        return name, None if check.same(want, got) else f"\n  python  {want}\n  genesis {got}"


def lay(text, folder):
    for part in ("\n" + text).split("\n=== ")[1:]:
        path, _, source = part.partition("\n")
        p = Path(folder) / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(source.rstrip("\n") + "\n")


def several(item):
    """A program of several files gives the output, status and error of Python."""
    name, text = item
    with tempfile.TemporaryDirectory() as tmp:
        lay(text, tmp)
        b = subprocess.run([sys.executable, HERE / "genesis.py", *PLAIN, f"{tmp}/main.py", "-o", f"{tmp}/x"], capture_output=True, text=True)
        if b.returncode:
            return name, "does not build: " + b.stderr[:900]
        want, got = run([sys.executable, "-E", "-s", "-B", f"{tmp}/main.py"]), run([f"{tmp}/x"])
        return name, None if want == got else f"\n  python  {want}\n  genesis {got}"


def several_refused(item):
    name, (text, said) = item
    with tempfile.TemporaryDirectory() as tmp:
        lay(text, tmp)
        b = subprocess.run([sys.executable, HERE / "genesis.py", *PLAIN, "main.py", "-o", "x"], capture_output=True, text=True, cwd=tmp)
        return name, None if b.returncode and b.stderr.startswith(said) else f"status {b.returncode}: {b.stderr[:300]}"


def checks_several():
    """--check, background builds and --fallback take all files of a program."""
    text = "=== main.py\nimport cases\nfrom lib.calc import total, Bad\nimport sys\ntry:\n    print(total([cases.num(x) for x in sys.stdin.read().split()]))\nexcept Bad as e:\n    print('bad', e)\n"
    text += "=== cases.py\ndef num(x):\n    return int(x)\n=== lib/calc.py\nclass Bad(Exception):\n    pass\ndef total(xs):\n    if len(xs) > 3:\n        raise Bad(len(xs))\n    return sum(xs)\n"
    with tempfile.TemporaryDirectory() as tmp:
        lay(text, f"{tmp}/a")
        lay(text.replace("> 3", "> 2"), f"{tmp}/b")
        lay(text.replace("return sum(xs)", "import symtable\n    return sum(xs) + len(symtable.symtable('x = 1', 'f', 'exec').get_symbols())"), f"{tmp}/c")
        Path(f"{tmp}/sample").write_text("1 2 3\n")

        def genesis_(command, *args):
            r = subprocess.run([sys.executable, HERE / "genesis.py", command, *args, "-o", "x"], capture_output=True, text=True, cwd=tmp)
            return r.returncode, r.stderr
        check_ = ("--sample", "sample")
        code, said = genesis_("build", *check_, "a/main.py")
        if code or "15 of 15 lines reached" not in said:
            return f"a right build: {code} {said}"
        code, said = genesis_("build", *check_, "--same-as", "a/main.py", "b/main.py")
        if not code or "differs from Python" not in said:
            return f"another program: {code} {said}"
        genesis_("build", "--background", *check_, "a/main.py")
        code, said = genesis_("wait", "a/main.py")
        if code or "matches Python on" not in said:
            return f"in the background: {code} {said}"
        with open(f"{tmp}/a/lib/calc.py", "a") as f:
            f.write("# changed\n")
        code, said = genesis_("wait", "a/main.py")
        if code != background.STALE:
            return f"another file changed: {code} {said}"
        code, said = genesis_(*PLAIN[:2], "c/main.py")
        r = subprocess.run([f"{tmp}/x"], input="4 5", capture_output=True, text=True)
        if code or "NOT NATIVE" not in said or r.stdout != "10\n":
            return f"fallback: {code} {said} {r}"
        if [*Path(tmp).rglob("__pycache__")]:
            return "a run left __pycache__"
    return None


def confined():
    """What runs in the sandbox can write in its folder and not beside it, and no made argument leads out of it."""
    with tempfile.TemporaryDirectory() as tmp:
        inside, beside = Path(tmp) / "inside", Path(tmp) / "beside"
        inside.mkdir()
        code = f"import sys; sys.path.insert(0, {str(HERE)!r}); import sandbox; print(sandbox.only({str(inside)!r})); open({str(inside / 'x')!r}, 'w').close(); open({str(beside)!r}, 'w')"
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        if r.stdout.strip() == "True" and ("PermissionError" not in r.stderr or beside.exists() or not (inside / "x").exists()):
            return f"a write outside the folder: {r.stderr}"
    for word in ("/", "/x", "~", "../x", "a/../../x", "--out=/x", "..", "x=.."):
        if not explore.outside(word):
            return f"{word} leads out of the folder"
    for word in ("a/b", "a..b", "-", "--out=x", "...", "1/2"):
        if explore.outside(word):
            return f"{word} stays in the folder"
    return None


def in_background():
    """A background build counts for the version it was made from, and for no other."""
    text = "import sys\nfor line in sys.stdin:\n    print(int(line) * 2)\n"
    with tempfile.TemporaryDirectory() as tmp:
        src, out, sample = Path(tmp) / "p.py", Path(tmp) / "p", Path(tmp) / "sample"
        sample.write_text("4\n")

        def genesis_(*args):
            r = subprocess.run([sys.executable, HERE / "genesis.py", *args, "-o", out], capture_output=True, text=True)
            return r.returncode, r.stderr

        def start(source):
            src.write_text(source)
            genesis_("build", "--background", "--no-fallback", "--sample", sample, src)

        def runs():
            return out.exists() and subprocess.run([out], input="5\n", capture_output=True, text=True).stdout

        src.write_text(text)
        if genesis_("wait", src)[0] != background.STALE:
            return "waiting for nothing"
        start(text)
        code, said = genesis_("wait", src)
        if code or "matches Python on" not in said or runs() != "10\n":
            return f"a right build: {code} {said}"
        # Edited while it is built.
        start(text.replace("* 2", "* 3"))
        if out.exists():
            return "the program of an earlier version is still there"
        src.write_text(text.replace("* 2", "* 4"))
        code, said = genesis_("wait", src)
        if code != background.STALE or "has changed" not in said:
            return f"edited during the build: {code} {said}"
        # Edited while someone waits for the build.
        start(text.replace("* 2", "* 8"))
        waiting = subprocess.Popen([sys.executable, HERE / "genesis.py", "wait", src, "-o", out], stderr=subprocess.PIPE, text=True)
        time.sleep(1)
        src.write_text(text)
        said = waiting.communicate()[1]
        if waiting.returncode != background.STALE or "has changed" not in said:
            return f"edited during the wait: {waiting.returncode} {said}"
        # A refused version, and a right one right after it: the refusal is told once, and the program is the new one.
        start("import symtable\nprint(symtable.symtable('x = 1', 'f', 'exec'))\n" + text)
        start(text.replace("* 2", "* 5"))
        code, said = genesis_("wait", "--earlier", src)
        if not code or "symtable" not in said:
            return f"a refusal: {code} {said}"
        code, said = genesis_("wait", src)
        if code or "symtable" in said or runs() != "25\n":
            return f"after a refusal: {code} {said}"
        # The older of two builds ends last: here it is held up until the newer one is there.
        start(text.replace("* 2", "* 6"))
        old = background.builds(background.home(out))[-1]
        background.result(old)
        start(text.replace("* 2", "* 7"))
        background.result(background.builds(background.home(out))[-1])
        background.work(old)
        if runs() != "35\n":
            return f"an older build that ends last: {runs()}"
        # The build is killed.
        start(text.replace("* 2", "* 8"))
        job = background.builds(background.home(out))[-1]
        subprocess.run(["pkill", "-KILL", "-f", f"background.py {job}$"])
        code, said = genesis_("wait", src)
        if not code or "was stopped" not in said or out.exists():
            return f"a killed build: {code} {said}"
        # A build that was not made in the background takes the place of one that was.
        start(text)
        background.result(background.builds(background.home(out))[-1])
        src.write_text(text.replace("* 2", "* 9"))
        genesis_(*PLAIN, src)
        src.write_text(text)
        code, said = genesis_("wait", src)
        if code != background.STALE or runs() != "45\n":
            return f"another build in its place: {code} {said}"
    return None


def main():
    bad = 0
    with ThreadPoolExecutor(os.cpu_count()) as ex:
        for name, problem in [*ex.map(same, SAME.items()), *ex.map(with_files, WITH_FILES.items()), *ex.map(several, SEVERAL.items()), *ex.map(several_refused, SEVERAL_REFUSED.items())]:
            if problem:
                bad += 1
                print(f"FAIL {name}: {problem}")
    for name, (src, want) in PROOFS.items():
        got = count(src)
        if len(got) != want:
            bad += 1
            print(f"FAIL proof {name}: expected {want}, got {got}")
    for name, src in REFUSED.items():
        try:
            count(src)
            s = None
            with tempfile.TemporaryDirectory() as tmp:
                p = Path(tmp) / "p.py"
                p.write_text(src)
                if subprocess.run([sys.executable, HERE / "genesis.py", *PLAIN, p, "-o", f"{tmp}/x"], capture_output=True).returncode == 0:
                    s = "built"
        except Refused:
            s = None
        if s:
            bad += 1
            print(f"FAIL {name} was accepted")
    if problem := falls_back():
        bad += 1
        print(f"FAIL fallback: {problem}")
    if problem := defaults():
        bad += 1
        print(f"FAIL defaults: {problem}")
    if problem := checks():
        bad += 1
        print(f"FAIL check: {problem}")
    if problem := checks_files():
        bad += 1
        print(f"FAIL check of files: {problem}")
    if problem := checks_several():
        bad += 1
        print(f"FAIL check of several files: {problem}")
    if problem := confined():
        bad += 1
        print(f"FAIL sandbox: {problem}")
    if problem := in_background():
        bad += 1
        print(f"FAIL background: {problem}")
    print(f"{len(SAME) + len(WITH_FILES) + len(PROOFS) + len(REFUSED) + len(SEVERAL) + len(SEVERAL_REFUSED) + 7 - bad} passed, {bad} failed")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main())
