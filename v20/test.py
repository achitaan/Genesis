#!/usr/bin/env python3
"""Compare native builds with CPython on small programs, and check what the prover reports."""
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check
import genesis  # noqa: E402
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
        b = subprocess.run([sys.executable, HERE / "genesis.py", "build", p, "-o", f"{tmp}/x"], capture_output=True, text=True)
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
    """--fallback runs a program that can't be compiled with CPython, says so, and leaves the others native."""
    unusual = "from __future__ import annotations\nimport sys, symtable\nfrom dataclasses import dataclass\n@dataclass\nclass P:\n    x: int\nprint(P(3), __name__, sys.argv[1:], '\u00e9', len(list(symtable.symtable('x = 1', 'f', 'exec').get_symbols())))\nsys.exit(3)\n"
    with tempfile.TemporaryDirectory() as tmp:
        for name, text, native in (("a", unusual, False), ("b", "print(1)\n", True)):
            src, out = Path(tmp) / f"{name}.py", Path(tmp) / name
            src.write_text(text, encoding="utf-8")
            r = subprocess.run([sys.executable, HERE / "genesis.py", "build", "--fallback", src, "-o", out], capture_output=True, text=True)
            if r.returncode or ("runs with CPython" in r.stderr) == native or (out.read_bytes()[:4] == b"\x7fELF") != native:
                return f"building {name}: {r.stderr}"
            want, got = (subprocess.run([*cmd, "q"], capture_output=True) for cmd in ([sys.executable, src], [out]))
            if (want.stdout, want.returncode) != (got.stdout, got.returncode):
                return f"running {name}: {got.stdout} {got.stderr}"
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
        python = check.Python(src, [b"twice 4\n"], runs=300)
        try:
            found = check.compare(*python.results(), other, src)
        finally:
            python.close()
        if not found.differ or not found.example[0].startswith(b"twice"):
            return f"a wrong build: {found.text()}"
    return None


def main():
    bad = 0
    with ThreadPoolExecutor(os.cpu_count()) as ex:
        for name, problem in ex.map(same, SAME.items()):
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
                if subprocess.run([sys.executable, HERE / "genesis.py", "build", p, "-o", f"{tmp}/x"], capture_output=True).returncode == 0:
                    s = "built"
        except Refused:
            s = None
        if s:
            bad += 1
            print(f"FAIL {name} was accepted")
    if problem := falls_back():
        bad += 1
        print(f"FAIL fallback: {problem}")
    if problem := checks():
        bad += 1
        print(f"FAIL check: {problem}")
    print(f"{len(SAME) + len(PROOFS) + len(REFUSED) + 2 - bad} passed, {bad} failed")
    return bad != 0


if __name__ == "__main__":
    sys.exit(main())
