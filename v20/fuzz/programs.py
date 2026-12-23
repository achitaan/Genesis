"""Compare whole random programs with CPython, looking above all for output that is wrong without an error.

Usage: programs.py [seed] [number of programs]. Each program holds independent tests. A test that the compiler
refuses is taken out and counted, so that the others can still be compared.
"""
import collections
import os
import random
import re
import signal
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.setrecursionlimit(20000)

HEAD = '''
from collections import deque, defaultdict, Counter, namedtuple
from dataclasses import dataclass, field


class Shape:
    kind = "shape"

    def __init__(self, n):
        self.n = n
        self.log = []

    def size(self):
        return self.n

    def add(self, x):
        self.log.append(x)
        return self

    def __repr__(self):
        return f"{type(self).__name__}({self.n}, {self.log})"


class Box(Shape):
    kind = "box"

    def size(self):
        return self.n * 2 + len(self.log)


@dataclass
class Item:
    name: str
    n: int = 3
    tags: list = field(default_factory=list)


@dataclass(frozen=True, order=True)
class Spot:
    x: int
    y: int


class Coin:
    """Works with whole numbers on both sides."""

    def __init__(self, n):
        self.n = n

    def __add__(self, o):
        return Coin(self.n + (o.n if isinstance(o, Coin) else o))

    def __radd__(self, o):
        return Coin(o + self.n)

    def __sub__(self, o):
        return Coin(self.n - (o.n if isinstance(o, Coin) else o))

    def __rsub__(self, o):
        return Coin(o - self.n)

    def __neg__(self):
        return Coin(-self.n)

    def __abs__(self):
        return Coin(abs(self.n))

    def __lt__(self, o):
        return self.n < (o.n if isinstance(o, Coin) else o)

    def __gt__(self, o):
        return self.n > (o.n if isinstance(o, Coin) else o)

    def __eq__(self, o):
        return isinstance(o, Coin) and self.n == o.n

    def __len__(self):
        return abs(self.n) % 5

    def __contains__(self, x):
        return x == self.n

    def __getitem__(self, i):
        return self.n + i

    def __repr__(self):
        return f"Coin({self.n})"


Pair = namedtuple("Pair", "left right")
YES = len("a") == 1
NO = not YES
'''

# Each test gets its own copy of these, so that the types of one test do not reach another.
HELPERS = '''
def pick(c, a, b):
    return a if c else b


def twice(f, x):
    return f(f(x))


# These show the order in which the parts of a program run, and how often.
def seen(x):
    print("seen", x)
    return x


def heard(x):
    print("heard", x)
    return x


def shape(x):
    print("shape", x.n)
    return x


def item(x):
    print("item", x.name)
    return x


def ints(x):
    print("ints", x)
    return x


def strs(x):
    print("strs", x)
    return x


class Desk_K:
    """Methods with optional and starred parameters, for tables of functions."""

    def __init__(self):
        self.log = []

    def put(self, k, *xs):
        self.log.append((k, len(xs)))
        return k

    def take(self, k, n=2):
        self.log.append((k, n))
        return k

    def all(self, *xs):
        return len(xs)


def held_K(f, *xs):
    return f(*xs)


def folded_K(f, xs):
    return f(xs)
'''

# Types are strings, or tuples such as ("list", T), ("tuple", T, U), ("dict", K, V), ("or", T, U).
BASE = ["int", "int", "int", "str", "str", "bool", "float"]
HASHED = ["int", "str", "bool", ("tuple", "int", "str"), ("tuple", "int", "int"), "Spot"]


class Test:
    def __init__(self, r):
        self.r, self.vars, self.n, self.lines, self.depth = r, [], 0, [], 0
        self.loud = r.randrange(3) > 0  # whether calls that print are mixed in

    def type(self, d=0):
        r = self.r
        k = r.randrange(20)
        if d > 1 or k < 7:
            return r.choice(BASE)
        if k < 11:
            return ("list", self.type(d + 1))
        if k < 13:
            return ("tuple", *(self.type(d + 1) for _ in range(r.randrange(1, 4))))
        if k < 15:
            return ("dict", r.choice(HASHED), self.type(d + 1))
        if k == 15 and d == 0:  # the order of a set differs, so it is only printed sorted
            return ("set", r.choice(["int", "str", "Spot"]))
        if k == 16:
            return ("deque", self.type(d + 1))
        if k == 17:
            return ("or", *r.sample(["int", "str", "none", ("list", "int"), ("tuple", "int", "int"), "float", "bool"], 2))
        return r.choice(["Shape", "Item", "Spot", "Pair", "Coin", "Coin"])

    # ----- expressions -----
    def e(self, t, d=0):
        r = self.r
        known = [n for n, u in self.vars if u == t]
        if known and r.randrange(5 if d < 3 else 2):
            if d >= 3 or r.randrange(2):
                return r.choice(known)
        watch = {"int": "seen", "str": "heard", "Shape": "shape", "Item": "item", ("list", "int"): "ints", ("list", "str"): "strs"}.get(t)
        if watch and self.loud and r.randrange(6) == 0:
            return f"{watch}({self.leaf(t) if d > 2 and isinstance(t, str) else self.e(t, d + 1)})"
        if d > 3:
            return self.leaf(t)
        if r.randrange(14) == 0:
            return f"({self.e(t, d + 1)} if {self.cond(d + 1)} else {self.e(t, d + 1)})"
        if r.randrange(25) == 0:
            return f"pick({self.cond(d + 1)}, {self.e(t, d + 1)}, {self.e(t, d + 1)})"
        held = [f"{n}[{self.key(u)}]" for n, u in self.vars if u[0] in ("list", "dict", "deque") and u[-1] == t] + [f"{n}[{i}]" for n, u in self.vars if u[0] == "tuple" for i, x in enumerate(u[1:]) if x == t]
        if held and r.randrange(4) == 0:
            return r.choice(held)
        name = t if isinstance(t, str) else t[0]
        return getattr(self, "t_" + name)(t, d + 1)

    def key(self, u):
        return self.r.choice(["0", "-1", "1", self.e("int", 4)]) if u[0] != "dict" else self.leaf(u[1])

    def leaf(self, t):
        r = self.r
        if t == "int":
            return r.choice(["0", "1", "2", "3", "-1", "7", "10", "-5", "100", "2**40", "10**20"])
        if t == "str":
            return r.choice(['""', '"a"', '"b"', '"abc"', '"x y"', '"Zed"', '"12"', '"a,b,,c"'])
        if t == "bool":
            return r.choice(["YES", "NO"] * 6 + ["True", "False"])
        if t == "float":
            return r.choice(["0.5", "2.0", "-1.25", "3.0", "0.0", "1e20"])
        if t == "none":
            return "None"
        if t in ("Shape", "Item", "Spot", "Pair", "Coin"):
            return {"Coin": f"Coin({self.leaf('int')})", "Shape": f"{r.choice(['Shape', 'Box'])}({self.leaf('int')})", "Item": f"Item({self.leaf('str')})", "Spot": f"Spot({self.leaf('int')}, {self.leaf('int')})", "Pair": f"Pair({self.leaf('int')}, {self.leaf('str')})"}[t]
        if t[0] == "or":
            return self.leaf(r.choice(t[1:]))
        if t[0] == "tuple":
            return "(" + "".join(self.leaf(x) + ", " for x in t[1:]) + ")"
        if t[0] == "list":
            return f"[{self.leaf(t[1])}]"
        if t[0] == "dict":
            return f"{{{self.leaf(t[1])}: {self.leaf(t[2])}}}"
        return f"{t[0]}([{self.leaf(t[1])}])"

    def cond(self, d=0):
        r, e = self.r, lambda t: self.e(t, d + 1)
        if d > 3:
            return self.leaf("bool")
        k = r.randrange(13)
        t = r.choice(["int", "int", "str", "float"])
        if k < 4:
            return f"{e(t)} {r.choice(['==', '!=', '<', '<=', '>', '>='])} {e(t if r.randrange(5) or t == 'str' else r.choice(['int', 'float', 'bool']))}"
        if k == 4:
            return f"{e('int')} in {e(r.choice([('list', 'int'), ('set', 'int'), ('dict', 'int', 'str'), ('tuple', 'int', 'int')]))}"
        if k == 5:
            return f"{e(r.choice(['str', 'int', 'bool', 'float']))} in {r.choice([e(('list', 'str')), f'range({e(chr(105) + chr(110) + chr(116))})', e(('tuple', 'int', 'str'))])}"
        if k == 6:
            return f"(not {self.cond(d + 1)})"
        if k == 7:
            return f"({self.cond(d + 1)} {r.choice(['and', 'or'])} {self.cond(d + 1)})"
        if k == 8:
            u = self.type(1)
            return f"{self.e(u, d + 1)} {r.choice(['==', '!='])} {self.e(u, d + 1)}"
        if k == 9:
            return f"{e('int')} {r.choice(['<', '<='])} {self.leaf('int')} {r.choice(['<', '!='])} {self.leaf('int')}"
        if k == 10:
            some = [n for n, u in self.vars if u[0] == "or"]
            if some:
                v = r.choice(some)
                return r.choice([f"{v} is None", f"{v} is not None", f"isinstance({v}, {r.choice(['int', 'str', '(int, float)', 'list', 'tuple', 'bool'])})", f"{v} == {e(r.choice(['int', 'str']))}", f"bool({v})"])
            return f"{e('str')}.{r.choice(['isdigit()', 'startswith(\"a\")', 'islower()', 'isalpha()'])}"
        if k == 11:
            return f"{r.choice(['any', 'all'])}({self.comp('bool', d + 1, '')})"
        return f"{e('bool')} is {self.leaf('bool')}"

    def loop(self, d):
        """A clause for a comprehension or a loop: source text and the variables it binds."""
        r = self.r
        self.n += 1
        v = f"i{self.n}"
        k = r.randrange(9)
        t = self.type(1)
        if k < 3:
            return v, f"range({r.choice(['4', '1, 5', '6, 0, -2', self.e('int', 4) + ' % 5'])})", [(v, "int")]
        if k < 5:
            return v, self.e(("list", t), d + 1), [(v, t)]
        if k == 5:
            return f"{v}, {v}x", f"enumerate({self.e(('list', t), d + 1)}{r.choice(['', ', 1'])})", [(v, "int"), (v + "x", t)]
        if k == 6:
            u = r.choice(HASHED)
            return f"{v}, {v}x", f"{self.e(('dict', u, t), d + 1)}.items()", [(v, u), (v + "x", t)]
        if k == 7:
            return f"{v}, {v}x", f"zip({self.e(('list', t), d + 1)}, {self.e('str', d + 1)})", [(v, t), (v + "x", "str")]
        return v, r.choice([f"reversed({self.e(('list', t), d + 1)})", f"{self.e(('deque', t), d + 1)}"]), [(v, t)]

    def comp(self, t, d, wrap="[]", key=None):
        r = self.r
        target, source, bound = self.loop(d)
        keep, self.vars = self.vars, self.vars + bound
        body = (self.e(key, d + 1) + ": " if key else "") + self.e(t, d + 1)
        test = f" if {self.cond(d + 1)}" if r.randrange(3) == 0 else ""
        more = ""
        if r.randrange(8) == 0:
            more = f" for {bound[0][0]}y in range({r.randrange(3)})"
        self.vars = keep
        text = f"{body} for {target} in {source}{test}{more}"
        return wrap[:1] + text + wrap[1:]

    def t_int(self, t, d):
        r, e = self.r, lambda t: self.e(t, d)
        some = r.choice([("list", "int"), "str", ("dict", "str", "int"), ("set", "int"), ("deque", "int"), ("list", ("list", "int"))])
        return r.choice([
            lambda: self.leaf(t), lambda: self.leaf(t), lambda: f"({e('int')} {r.choice('+-*')} {e('int')})", lambda: f"({e('int')} {r.choice(['//', '%'])} {r.choice(['3', '-4', '7', e('int')])})",
            lambda: f"len({e(some)})", lambda: f"sum({e(('list', 'int'))})", lambda: f"{r.choice(['max', 'min'])}({e('int')}, {e('int')})", lambda: f"{r.choice(['max', 'min'])}({e(('list', 'int'))}, default={self.leaf('int')})",
            lambda: f"abs({e('int')})", lambda: f"-{e('int')}", lambda: f"int({e('bool')})", lambda: f"int({e('float')})", lambda: f"{e('Shape')}.size()", lambda: f"{e('Spot')}.{r.choice('xy')}", lambda: f"{e('Item')}.n", lambda: f"{e('Pair')}.left",
            lambda: f"sum({self.comp('int', d, '')})", lambda: f"{e('str')}.{r.choice(['count(\"a\")', 'find(\"b\")', 'index(\"a\")'])}", lambda: f"{e(('dict', 'str', 'int'))}.get({e('str')}, {e('int')})",
            lambda: f"({e('int')} {r.choice(['&', '|', '^', '>>'])} {r.choice(['3', '12'])})", lambda: f"ord({e('str')}[0])", lambda: f"twice(lambda q: q {r.choice('+*-')} {self.leaf('int')}, {e('int')})", lambda: f"{e(('list', 'int'))}.{r.choice(['pop()', 'index(1)', 'count(2)', 'pop(0)'])}",
            lambda: f"divmod({e('int')}, {r.choice(['3', '-2'])})[{r.randrange(2)}]", lambda: f"({e('int')} and {e('int')})", lambda: f"({e('int')} or {e('int')})", lambda: f"round({e('float')})", lambda: f"(w{self.n} := {e('int')})" if False else self.leaf(t),
            lambda: f"int(str({e('int')})[-1])", lambda: f"next(iter({e(('list', 'int'))}), {self.leaf('int')})", lambda: f"Counter({e('str')})[\"a\"]", lambda: f"sorted({e(('list', 'int'))})[{r.choice(['0', '-1'])}]"])()

    def t_str(self, t, d):
        r, e = self.r, lambda t: self.e(t, d)
        any_ = lambda: self.e(self.type(1), d)
        return r.choice([
            lambda: self.leaf(t), lambda: self.leaf(t), lambda: f"({e('str')} + {e('str')})", lambda: f"({e('str')} * {r.choice(['2', '0', '-1'])})", lambda: f"str({any_()})" if r.randrange(2) else f"repr({any_()})", lambda: f"f\"<{{{self.quote(any_())}}}>\"",
            lambda: f"{e('str')}.{r.choice(['upper()', 'lower()', 'strip()', 'replace(\"a\", \"bb\")', 'title()', 'rjust(5, \".\")', 'zfill(4)', 'center(6)', 'lstrip(\"a\")', 'capitalize()', 'swapcase()'])}",
            lambda: f"{e('str')}[{r.choice(['1:', ':-1', '::-1', '0:2', '-2:', '1:100', '::2'])}]", lambda: f"{e('str')}[{r.choice(['0', '-1', '1'])}]", lambda: f"\"{r.choice(['', ',', '-'])}\".join({r.choice([e(('list', 'str')), self.comp('str', d, '')])})",
            lambda: f"{e('Item')}.name", lambda: f"{e('Shape')}.kind", lambda: f"{e('Pair')}.right", lambda: f"({e('str')} or {e('str')})", lambda: f"f\"{{{self.quote(e('int'))}:{r.choice(['5', '05', '<4', '+', ',', 'x', '>6', '^7'])}}}\"", lambda: f"f\"{{{self.quote(e('float'))}:{r.choice(['.2f', '8.1f', '.3g', '.0f', 'e'])}}}\"",
            lambda: f"\"%s-%d\" % ({any_()}, {e('int')})", lambda: f"{r.choice(['max', 'min'])}({e('str')}, {e('str')})", lambda: f"type({self.e(r.choice(['int', 'str', 'float', 'Shape', ('list', 'int')]), d)}).__name__", lambda: f"chr(97 + {e('int')} % 26)"])()

    @staticmethod
    def quote(text):
        return text.replace('"', "'") if "'" not in text and "\\" not in text and "{" not in text and "f\"" not in text else "1"

    def t_bool(self, t, d):
        return self.leaf(t) if self.r.randrange(4) == 0 else f"({self.cond(d)})"

    def t_float(self, t, d):
        r, e = self.r, lambda t: self.e(t, d)
        return r.choice([lambda: self.leaf(t), lambda: f"({e('float')} {r.choice('+-*')} {e(r.choice(['float', 'int']))})", lambda: f"({e('int')} / {r.choice(['2', '4', e('int')])})", lambda: f"float({e('int')})", lambda: f"round({e('float')}, {r.randrange(3)})", lambda: f"abs({e('float')})",
                         lambda: f"sum({e(('list', 'float'))}, 0.0)", lambda: f"max({e('float')}, {e('float')})", lambda: f"({e('float')} // 2)", lambda: f"({e('float')} % 3)", lambda: f"float({r.choice(['\"1.5\"', '\" 2 \"', '\"x\"'])})"])()

    def t_none(self, t, d):
        return "None"

    def t_or(self, t, d):
        r, e = self.r, lambda t: self.e(t, d)
        return r.choice([lambda: e(r.choice(t[1:])), lambda: f"({e(t[1])} if {self.cond(d)} else {e(t[2])})", lambda: f"pick({self.cond(d)}, {e(t[1])}, {e(t[2])})", lambda: f"[{e(t[1])}, {e(t[2])}][{r.randrange(2)}]"])()

    def t_tuple(self, t, d):
        r = self.r
        if len(t) == 3 and t[1] == t[2] == "int" and r.randrange(4) == 0:
            return f"divmod({self.e('int', d)}, 7)"
        return "(" + "".join(self.e(x, d) + ", " for x in t[1:]) + ")"

    def t_list(self, t, d):
        r, e = self.r, lambda t: self.e(t, d)
        x = t[1]
        out = [lambda: "[" + ", ".join(e(x) for _ in range(r.randrange(4))) + "]", lambda: "[" + ", ".join(e(x) for _ in range(r.randrange(1, 4))) + "]", lambda: self.comp(x, d), lambda: self.comp(x, d), lambda: f"({e(t)} + {e(t)})", lambda: f"({e(t)} * {r.randrange(3)})",
               lambda: f"{e(t)}[{r.choice(['1:', ':-1', '::-1', ':2', '-1:', ':', '::2'])}]", lambda: f"list({r.choice([e(('deque', x)), f'reversed({e(t)})', e(t)])})", lambda: f"[*{e(t)}, {e(x)}]", lambda: f"{e(t)}.copy()", lambda: f"list({e(('dict', r.choice(HASHED), x))}.values())"]
        if x in ("int", "str", "float", "bool", "Spot") or x[0] == "tuple" and all(y in ("int", "str") for y in x[1:]):
            out += [lambda: f"sorted({e(t)}{r.choice(['', ', reverse=True'])})"] * 2
        if x == "int":
            out += [lambda: f"list(range({e('int')} % 6))", lambda: f"list(map(lambda q: q * 2, {e(t)}))", lambda: f"[ord(c) for c in {e('str')}]", lambda: f"({e('Shape')}.log and [1])", lambda: f"list(map(int, {e(('list', 'str'))}))"]
        if x == "str":
            out += [lambda: f"{e('str')}.split({r.choice(['', '\",\"'])})", lambda: f"list({e('str')})", lambda: f"sorted({e(t)}, key={r.choice(['len', 'str.lower', 'lambda s: s[::-1]', 'lambda s: (len(s), s)'])})", lambda: f"{e('Item')}.tags"]
        if x[0] == "tuple" and len(x) == 3:
            out += [lambda: f"list(zip({e(('list', x[1]))}, {e(('list', x[2]))}))"]
            if x[1] in HASHED:
                out += [lambda: f"list({e(('dict', x[1], x[2]))}.items())"]
        return r.choice(out)()

    def t_dict(self, t, d):
        r, e = self.r, lambda t: self.e(t, d)
        return r.choice([lambda: "{" + ", ".join(f"{e(t[1])}: {e(t[2])}" for _ in range(r.randrange(4))) + "}", lambda: self.comp(t[2], d, "{}", t[1]), lambda: f"dict({e(('list', ('tuple', t[1], t[2])))})", lambda: f"{{**{e(t)}, {e(t[1])}: {e(t[2])}}}", lambda: f"dict(zip({e(('list', t[1]))}, {e(('list', t[2]))}))", lambda: f"({e(t)} | {e(t)})", lambda: f"dict({e(t)})"])()

    def t_set(self, t, d):
        r, e = self.r, lambda t: self.e(t, d)
        return r.choice([lambda: f"set({e(('list', t[1]))})", lambda: f"{{{e(t[1])}, {e(t[1])}}}", lambda: f"({e(t)} {r.choice('|&-^')} {e(t)})", lambda: self.comp(t[1], d, "{}")])()

    def t_deque(self, t, d):
        return f"deque({self.e(('list', t[1]), d)}{self.r.choice(['', '', ', maxlen=2'])})"

    def t_Shape(self, t, d):
        r, e = self.r, lambda t: self.e(t, d)
        return r.choice([lambda: f"Shape({e('int')})", lambda: f"Box({e('int')})", lambda: f"{e('Shape')}.add({e('int')})", lambda: f"max([{e('Shape')}, {e('Shape')}], key=lambda q: q.size())"])()

    def t_Item(self, t, d):
        r, e = self.r, lambda t: self.e(t, d)
        return r.choice([lambda: f"Item({e('str')})", lambda: f"Item({e('str')}, {e('int')})", lambda: f"Item({e('str')}, tags={e(('list', 'str'))})"])()

    def t_Coin(self, t, d):
        r, e = self.r, lambda t: self.e(t, d)
        some = lambda: r.choice([e("Coin"), f"pick({e('bool')}, {e('int')}, {e('Coin')})", f"heard({e('Coin')})", e("int")])
        a, b = r.choice([(e("Coin"), some()), (some(), e("Coin"))])
        return r.choice([lambda: f"({a} {r.choice('+-')} {b})", lambda: f"({a} {r.choice('+-')} {b})", lambda: f"(-{e('Coin')})", lambda: f"abs(pick({e('bool')}, {e('Coin')}, {e('Coin')}))", lambda: f"pick({a} {r.choice('<>')} {b}, {e('Coin')}, {e('Coin')})",
                         lambda: f"Coin(len(pick({e('bool')}, {e('Coin')}, {e(('list', 'int'))})))", lambda: f"Coin(int({e('int')} in pick({e('bool')}, {e('Coin')}, {e(('list', 'int'))})))", lambda: f"Coin(pick({e('bool')}, {e('Coin')}, [4, 5, 6])[{r.randrange(3)}])"])()

    def t_Spot(self, t, d):
        return f"Spot({self.e('int', d)}, {self.e('int', d)})"

    def t_Pair(self, t, d):
        r = self.r
        return r.choice([f"Pair({self.e('int', d)}, {self.e('str', d)})", f"Pair(right={self.e('str', d)}, left={self.e('int', d)})"])

    # ----- statements -----
    def put(self, text):
        self.lines.append("    " * (self.depth + 1) + text)

    def block(self, n):
        self.depth += 1
        keep = list(self.vars)
        for _ in range(n):
            self.stmt()
        self.vars = keep
        self.depth -= 1

    def let(self, t=None):
        t = t or self.type()
        text = self.e(t)
        self.n += 1
        self.put(f"v{self.n} = {text}")
        self.vars.append((f"v{self.n}", t))

    def stmt(self):
        r = self.r
        k = r.randrange(26)
        e = self.e
        if k < 6 or not self.vars:
            return self.let()
        v, t = r.choice(self.vars)
        if k < 9:
            return self.put(f"{v} = {e(t)}") if v[0] == "v" else self.let()
        if k < 15:
            return self.change(v, t)
        if self.depth > 2:
            return self.let()
        if k < 17:
            self.put(f"if {self.cond()}:")
            self.block(r.randrange(1, 3))
            if r.randrange(3) == 0:
                self.put(f"elif {self.cond()}:")
                self.block(1)
            if r.randrange(2):
                self.put("else:")
                self.block(r.randrange(1, 3))
        elif k < 20:
            target, source, bound = self.loop(0)
            self.put(f"for {target} in {source}:")
            keep, self.vars = list(self.vars), self.vars + bound
            self.block(r.randrange(1, 4))
            if r.randrange(4) == 0:
                self.depth += 1
                self.put(f"if {self.cond()}:")
                self.depth += 1
                self.put(r.choice(["break", "continue"]))
                self.depth -= 2
            self.vars = keep
        elif k == 20:
            self.n += 1
            c = f"c{self.n}"
            self.put(f"{c} = 0")
            self.put(f"while {c} < {r.randrange(1, 5)}{r.choice(['', ' and ' + self.cond()])}:")
            self.depth += 1
            self.put(f"{c} += 1")
            self.depth -= 1
            self.block(r.randrange(1, 3))
        elif k == 21:
            self.put("try:")
            self.block(r.randrange(1, 3))
            self.put(f"except {r.choice(['Exception', '(ValueError, KeyError)', '(IndexError, KeyError, ZeroDivisionError)', 'LookupError', 'ArithmeticError'])}:")
            self.block(1)
        elif k == 22:
            self.n += 1
            f, t, u = f"f{self.n}", self.type(1), self.type(1)
            self.put(f"def {f}(p{self.n}, q{self.n}={self.leaf(r.choice(['int', 'str']))}):")
            keep = list(self.vars)
            self.vars.append((f"p{self.n}", t))
            p = self.n
            self.depth += 1
            if r.randrange(2):
                self.put(f"if {self.cond(1)}:")
                self.depth += 1
                self.put(f"return {self.e(u, 1)}")
                self.depth -= 1
            self.put(f"return {self.e(u, 1)}")
            self.depth -= 1
            self.vars = keep
            self.n += 1
            self.put(f"v{self.n} = {f}({self.e(t, 1)})")
            self.vars.append((f"v{self.n}", u))
            del p
        elif k == 24:
            self.table()
        else:
            self.put(self.show(v, t))

    def change(self, v, t):
        """Change a value in place, or a number or text by an operator."""
        r, e = self.r, lambda t: self.e(t, 1)
        k = t if isinstance(t, str) else t[0]
        i = lambda: r.choice(["0", "-1", "1"])
        if k == "int":
            text = f"{v} {r.choice(['+=', '-=', '*='])} {e('int')}"
        elif k == "str":
            text = f"{v} += {e('str')}"
        elif k == "float":
            text = f"{v} {r.choice(['+=', '*=', '-='])} {e(r.choice(['float', 'int']))}"
        elif k == "list":
            v = {"int": f"ints({v})", "str": f"strs({v})"}.get(t[1], v) if self.loud and r.randrange(3) == 0 else v
            text = r.choice([f"{v}.append({e(t[1])})", f"{v}.extend({e(t)})", f"{v}[{i()}] = {e(t[1])}", f"{v}.insert({i()}, {e(t[1])})", f"del {v}[{i()}]", f"{v}.pop({r.choice(['', '0'])})", f"{v}.reverse()", f"{v} += {e(t)}", f"{v}[1:] = {e(t)}", f"{v}.append({e(t[1])})", f"{v}.clear()", f"{v}[:0] = {e(t)}"] + ([f"{v}.sort()", f"{v}[{i()}] += {e(t[1])}", f"{v}.remove({e(t[1])})", f"{v}[0], {v}[-1] = {v}[-1], {v}[0]"] if t[1] in ("int", "str") else []))
            text = re.sub(r"^\w+\((\w+)\) \+= ", r"\1 += ", text)
        elif k == "dict":
            text = r.choice([f"{v}[{e(t[1])}] = {e(t[2])}", f"{v}[{e(t[1])}] = {e(t[2])}", f"{v}.setdefault({e(t[1])}, {e(t[2])})", f"{v}.pop({e(t[1])}, None)", f"{v}.update({e(t)})", f"del {v}[{e(t[1])}]", f"{v} |= {e(t)}"] + ([f"{v}[{e(t[1])}] = {v}.get({e(t[1])}, 0) + 1"] if t[2] == "int" else []) + ([f"{v}.setdefault({e(t[1])}, []).append({e(t[2][1])})"] if t[2][0] == "list" else []))
        elif k == "set":
            text = r.choice([f"{v}.add({e(t[1])})", f"{v}.discard({e(t[1])})", f"{v} |= {e(t)}", f"{v} -= {e(t)}", f"{v}.update({e(('list', t[1]))})", f"{v}.remove({e(t[1])})"])
        elif k == "deque":
            text = r.choice([f"{v}.append({e(t[1])})", f"{v}.appendleft({e(t[1])})", f"{v}.popleft()", f"{v}.rotate(1)", f"{v}.extend({e(('list', t[1]))})", f"{v}[0] = {e(t[1])}"])
        elif k == "Shape":
            v = f"shape({v})" if self.loud and r.randrange(3) == 0 else v
            text = r.choice([f"{v}.add({e('int')})", f"{v}.n = {e('int')}", f"{v}.n += 1", f"{v}.log = {e(('list', 'int'))}", f"{v}.log.append({e('int')})"])
        elif k == "Item":
            v = f"item({v})" if self.loud and r.randrange(3) == 0 else v
            text = r.choice([f"{v}.n -= {e('int')}", f"{v}.tags.append({e('str')})", f"{v}.tags = {e(('list', 'str'))}", f"{v}.name += {e('str')}"])
        else:
            text = f"{v} = {e(t)}" if v[0] == "v" else self.show(v, t)
        self.put(text)

    def table(self):
        """Functions kept in a table or passed along, called with lists of arguments, and tuples of several shapes."""
        r, e = self.r, self.e
        self.n += 1
        h, t = f"h{self.n}", r.choice(["int", "int", "str"])
        k = r.randrange(5)
        if k == 0:
            # Called with one collection or with several values.
            fs = r.sample(["max", "min", "sorted", "len", "list", "lambda *a: len(a)", "lambda a: a[-1]"], 3)
            one = [f for f in fs if f != "lambda *a: len(a)"]
            self.put(f"{h} = {{{', '.join(f'{i}: {f}' for i, f in enumerate(fs))}}}")
            for f in one[:2]:
                self.put(f"print({h}[{fs.index(f)}]([{e(t, 2)}, {e(t, 2)}, {e(t, 2)}]))")
            for f in fs:
                if f in ("max", "min", "lambda *a: len(a)"):
                    self.put(f"print({h}[{fs.index(f)}](" + r.choice([f"*[{e(t, 2)}, {e(t, 2)}, {e(t, 2)}]", f"{e(t, 2)}, {e(t, 2)}"]) + "))")
        elif k == 1:
            self.put(f"{h} = Desk_K()")
            names = r.sample(["put", "take", "all"], 2)
            self.put(f"g{h} = {{{', '.join(f'{n!r}: (len, Desk_K.{n})' for n in names)}}}")
            for n in names * 2:
                args = [e(t, 2) for _ in range(r.randrange(1, 3))] + [e("int", 2)] * (n != "take") * r.randrange(3)
                self.put(f"print(g{h}[{n!r}][1]({h}, " + r.choice([", ".join(args), f"*[{', '.join(args)}]"]) + "))")
            self.put(f"print({h}.log)")
        elif k == 2:
            shapes = [f"({', '.join(e(r.choice(['int', 'str', t]), 2) for _ in range(r.randrange(2, 5)))})" for _ in range(3)]
            target = r.choice(["a{0}, *b{0}", "*b{0}, a{0}", "a{0}, *b{0}, c{0}"]).format(h)
            self.put(f"for {target} in [{', '.join(shapes)}]:")
            self.put(f"    print(a{h}, b{h}, len(b{h}))")
        elif k == 3:
            f = r.choice(["max", "min", "print"])
            self.put(f"print(held_K({f}, {e(t, 2)}, {e(t, 2)}))")
            if f != "print":
                self.put(f"print(folded_K({f}, [{e(t, 2)}, {e(t, 2)}]))")
        else:
            f = r.choice(["max", "min"])
            self.put(f"{h} = {f} if {self.cond(1)} else {r.choice(['max', 'min', 'sum' if t == 'int' else 'len'])}")
            self.put(f"print({h}([{e(t, 2)}, {e(t, 2)}]))")

    def show(self, v, t):
        return f"print(\"{v}\", {f'sorted({v}, key=repr)' if t[0] == 'set' else v})"

    def text(self, k):
        for _ in range(self.r.randrange(3, 9)):
            self.stmt()
        for v, t in self.vars:
            self.put(self.show(v, t))
        text = f"def t{k}():\n" + "\n".join(self.lines) + "\n"
        parts = {re.match(r"(?:#.*\n)*(?:def|class) (\w+?)(?:_K)?[(:]", p)[1]: p for p in re.split(r"\n\n\n", HELPERS.strip("\n"))}
        used = [n for n in parts if re.search(rf"\b{n}(_K)?\b(?=[(.])", text)]
        for n in used:
            text = re.sub(rf"\b{n}(_K)?\b(?=[(.])", f"{n}_{k}", text)
        return "\n\n\n".join([re.sub(rf"\b{n}(_K)?\b(?=[(:])", f"{n}_{k}", parts[n]) for n in used] + [text])


CALL = '''
try:
    print("== {k}")
    t{k}()
except Exception as e:
    print("error", type(e).__name__)
'''


def usable(text):
    """Whether CPython runs the test quickly, with little output and without warnings."""
    try:
        p = subprocess.run([sys.executable, "-I", "-W", "error", "-c", HEAD + text], capture_output=True, text=True, timeout=5)
    except subprocess.TimeoutExpired:
        return False
    return p.returncode == 0 and len(p.stdout) < 3000


def outcomes(text):
    return {int(a): b for a, b in re.findall(r"^== (\d+)\n(.*?)(?=^== |\Z)", text, re.S | re.M)}


class Slow(Exception):
    pass


def alarm(*_):
    raise Slow


def one(seed, size=30):
    import genesis
    os.environ.setdefault("GENESIS_CXXFLAGS", "-O0")
    signal.signal(signal.SIGALRM, alarm)
    r = random.Random(seed)
    tests, refused, notes = {}, collections.Counter(), []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "p.py"

        def write(ks):
            path.write_text(HEAD + "".join(tests[k] + CALL.format(k=k) for k in ks))
        for k in range(size):
            tests[k] = Test(r).text(k)
            write([k])
            signal.alarm(20)
            try:
                genesis.analyse(path)
                signal.alarm(0)
                continue
            except genesis.Refused as x:
                why = x.msg
            except Slow:
                why = "slow to analyse"
            except Exception as x:
                why = f"CRASH {type(x).__name__}: {x}"
                notes.append(("compiler fault", why[:400], tests[k]))
            finally:
                signal.alarm(0)
            refused[re.sub(r"\b[vipqcf]\d+x?\b|'[^']*'|\d+", "_", why)[:90]] += 1
            del tests[k]
        tests = {k: t for k, t in tests.items() if usable(t + CALL.format(k=k))}

        def build(ks):
            """Build these tests together; if that fails, in halves, to find the ones at fault."""
            if not ks:
                return
            write(ks)
            try:
                genesis.compile_(genesis.analyse(path), f"{tmp}/p")
            except Exception as x:
                if len(ks) > 1:
                    build(ks[:len(ks) // 2]), build(ks[len(ks) // 2:])
                else:
                    notes.append(("compiler fault", str(getattr(x, "msg", x))[:400], tests[ks[0]]))
                return
            a = subprocess.run([sys.executable, "-I", path], capture_output=True, text=True, env={**os.environ, "PYTHONHASHSEED": "0"})
            b = subprocess.run([f"{tmp}/p"], capture_output=True, text=True, timeout=60)
            x, y = outcomes(a.stdout), outcomes(b.stdout)
            for k in ks:
                if x.get(k) != y.get(k):
                    p, q = x.get(k, ""), y.get(k, "missing " + b.stderr[-200:])
                    loud = "error RuntimeError" in q or q.startswith("missing") or "error" in q and p.startswith(q.split("error")[0])
                    if "error" in p and "error RuntimeError" in q and p.startswith(q.split("error")[0]):
                        continue  # Both fail at the same place.
                    diff = next(((i, j) for i, j in zip(p.split("\n"), q.split("\n")) if i != j), ("", ""))
                    notes.append(("stops" if loud else "WRONG OUTPUT", f"python  {diff[0][:200]}\n  genesis {diff[1][:200]}", tests[k]))
        build(list(tests))
    return seed, len(tests), sum(refused.values()), refused, notes


def main():
    first = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    ran = dropped = 0
    refused, kinds = collections.Counter(), collections.Counter()
    with ProcessPoolExecutor(4) as ex:
        for seed, n, d, why, notes in ex.map(one, range(first * 1000, first * 1000 + count)):
            ran, dropped = ran + n, dropped + d
            print(f"seed {seed}: {n} tests", file=sys.stderr, flush=True)
            refused += why
            for kind, text, test in notes:
                kinds[kind] += 1
                print(f"--- seed {seed}: {kind}\n  {text}\n{test}", flush=True)
    print(f"{ran} random tests compared, {dropped} refused, {dict(kinds) or 'no differences'}")
    for why, n in refused.most_common(25):
        print(f"  {n:4} {why}")
    return bool(kinds)


if __name__ == "__main__":
    sys.exit(main())
