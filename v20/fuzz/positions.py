"""Every kind of value in every place a value can stand: positions.py [--build] [FILTER].

Refusals of new programs are mostly a value that the compiler knows, in a place it does not expect. Each program here
puts one kind of value in one place, uses it, and must print what CPython prints. Without --build only the analysis
runs, which finds refusals but not wrong output. SAMPLE=300 SEED=2 takes 300 of them.
"""
import os
import random
import re
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

HEAD = '''import collections, enum, functools, itertools, json, math, operator, re, statistics, string, sys, textwrap
from collections import Counter, OrderedDict, defaultdict, deque, namedtuple
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Any, Callable, NamedTuple, Optional

class Color(enum.Enum):
    RED = "r"
    BLUE = "b"

class Level(enum.IntEnum):
    LOW = 1
    HIGH = 2

class Flags(enum.Flag):
    A = enum.auto()
    B = enum.auto()

class Oops(ValueError):
    def __init__(self, text, code=3):
        super().__init__(text)
        self.code = code

class Pt(NamedTuple):
    x: int
    y: int = 0

@dataclass(frozen=True)
class Box:
    w: int
    h: int = 2
    def area(self, k=1): return self.w * self.h * k
    @property
    def wide(self): return self.w > self.h
    @classmethod
    def square(cls, n): return cls(n, n)
    @staticmethod
    def unit(): return Box(1, 1)

class Base:
    kind = "base"
    def __init__(self, n=1): self.n = n
    def name(self): return f"{self.kind}{self.n}"
class Kid(Base):
    kind = "kid"
    def __call__(self, a): return a * self.n

def twice(x): return x * 2
def scaled(x, by=3): return x * by
def total(*xs, start=0): return sum(xs, start)
def count_up(n):
    for i in range(n): yield i
LIMIT = 7

'''

# name: (the value, how it is used through V)
KINDS = {
    "int": ("5", "V + 1"),
    "float": ("2.5", "V * 2"),
    "str": ("'hey'", "V.upper() + V[0]"),
    "none": ("None", "V is None"),
    "bool": ("True", "not V"),
    "bytes": ("b'ab'", "V[0], V.hex()"),
    "tuple": ("(1, 'a')", "V[0] + len(V[1])"),
    "list": ("[3, 1, 2]", "sorted(V)"),
    "dict": ("{'a': 1, 'b': 2}", "V['b'], list(V.items())"),
    "set": ("{4}", "4 in V, len(V)"),
    "frozenset": ("frozenset('ab')", "'a' in V, sorted(V)"),
    "range": ("range(2, 9, 3)", "list(V), len(V)"),
    "slice": ("slice(1, 3)", "'abcdef'[V]"),
    "constant": ("LIMIT", "V - 1"),
    "negative": ("-LIMIT", "abs(V)"),
    "decimal": ("Decimal('1.50')", "V + 1"),
    "fraction": ("Fraction(1, 3)", "V * 2"),
    "date": ("date(2024, 2, 28)", "(V + timedelta(days=2)).isoformat()"),
    "delta": ("timedelta(minutes=90)", "V.total_seconds()"),
    "enum": ("Color.RED", "V.value, V is Color.RED, V.name"),
    "intenum": ("Level.HIGH", "V + 1, V.name"),
    "flag": ("Flags.A | Flags.B", "Flags.A in V"),
    "ntuple": ("Pt(1, 2)", "V.x, V[1], V._replace(x=5)"),
    "dataclass": ("Box(3)", "V.area(), V"),
    "object": ("Kid(4)", "V.name(), V(2)"),
    "counter": ("Counter('abca')", "V['a'], V.most_common(1)"),
    "defaultdict": ("defaultdict(list)", "V['x'], len(V)"),
    "deque": ("deque([1, 2], maxlen=2)", "V[-1], len(V)"),
    "ordered": ("OrderedDict(a=1)", "list(V)"),
    "function": ("twice", "V(4)"),
    "function_default": ("scaled", "V(4), V(4, 5)"),
    "function_keyword": ("scaled", "V(4, by=2)"),
    "function_star": ("total", "V(1, 2), V(1, 2, start=5)"),
    "function_name": ("twice", "V.__name__"),
    "generator_function": ("count_up", "list(V(3))"),
    "lambda": ("(lambda a: a + 1)", "V(4)"),
    "lambda_two": ("(lambda a, b=2: a * b)", "V(4), V(4, 3)"),
    "partial": ("functools.partial(scaled, by=10)", "V(4)"),
    "bound": ("Box(3).area", "V(), V(2)"),
    "bound_keyword": ("Box(3).area", "V(k=2)"),
    "unbound": ("Box.area", "V(Box(5))"),
    "classmethod": ("Box.square", "V(4)"),
    "staticmethod": ("Box.unit", "V()"),
    "type_int": ("int", "V('12')"),
    "type_float": ("float", "V('1.5')"),
    "type_str": ("str", "V(12)"),
    "type_list": ("list", "V('ab')"),
    "type_set": ("set", "len(V('aab'))"),
    "type_tuple": ("tuple", "V([1, 2])"),
    "type_name": ("int", "V.__name__"),
    "type_check": ("int", "isinstance(3, V), isinstance('a', V)"),
    "type_check_two": ("(int, str)", "isinstance(3, V), isinstance(2.5, V)"),
    "class": ("Box", "V(2, 3).area(), V.__name__"),
    "class_plain": ("Kid", "V(3).name(), V.kind"),
    "class_error": ("ValueError", "str(V('bad'))"),
    "class_enum": ("Color", "V('b')"),
    "class_enum_walk": ("Color", "[c.name for c in V]"),
    "class_decimal": ("Decimal", "V('1.10')"),
    "class_ntuple": ("Pt", "V(3), V(3, 4)"),
    "error": ("Oops('bad', 9)", "str(V), V.code"),
    "error_builtin": ("KeyError('k')", "str(V), type(V).__name__"),
    "len": ("len", "V('abc')"),
    "min": ("min", "V(3, 1), V([4, 2])"),
    "max_key": ("max", "V(['a', 'ccc', 'bb'], key=len)"),
    "sorted": ("sorted", "V([2, 1]), V([2, 1, 3], reverse=True)"),
    "sum": ("sum", "V([1, 2])"),
    "abs": ("abs", "V(-3)"),
    "ord": ("ord", "V('a')"),
    "any": ("any", "V([0, 1])"),
    "round": ("round", "V(2.567, 1), V(2.5)"),
    "repr": ("repr", "V('a')"),
    "print": ("print", "V('out', 3)"),
    "divmod": ("divmod", "V(7, 2)"),
    "str_upper": ("str.upper", "V('ab')"),
    "str_strip": ("str.strip", "V(' ab ')"),
    "text_join": ("', '.join", "V(['a', 'b'])"),
    "text_format": ("'{}-{}'.format", "V(1, 'b')"),
    "text_startswith": ("'abc'.startswith", "V('ab')"),
    "op_add": ("operator.add", "V(1, 2)"),
    "op_itemgetter": ("operator.itemgetter(1)", "V([5, 6])"),
    "op_attrgetter": ("operator.attrgetter('w')", "V(Box(8))"),
    "op_lt": ("operator.lt", "V(1, 2)"),
    "math_sqrt": ("math.sqrt", "V(9)"),
    "math_floor": ("math.floor", "V(9.5)"),
    "math_inf": ("math.inf", "V > 3"),
    "math_gcd": ("math.gcd", "V(12, 18)"),
    "median": ("statistics.median", "V([1, 2, 9])"),
    "pattern": ("re.compile(r'(\\d+)(?P<u>[a-z]*)')", "V.match('12ab').group('u')"),
    "pattern_method": ("re.compile(r'\\d').findall", "V('a1b2')"),
    "match": ("re.match(r'(a+)(b)?', 'aab')", "V.group(1), V.groups()"),
    "module_letters": ("string.ascii_lowercase", "V[:3]"),
    "module_function": ("textwrap.dedent", "V('  a')"),
    "json_dumps": ("json.dumps", "V({'a': 1})"),
    "stdout": ("sys.stdout", "V.write('out\\n')"),
    "stdin": ("sys.stdin", "V.read()"),
    "iterator": ("iter([1, 2])", "next(V)"),
    "generator": ("(i * i for i in range(4))", "list(V)"),
    "generator_object": ("count_up(3)", "sum(V)"),
    "zip": ("zip('ab', [1, 2])", "list(V)"),
    "map": ("map(int, ['1', '2'])", "list(V)"),
    "enumerate": ("enumerate('ab', 1)", "list(V)"),
    "reversed": ("reversed([1, 2])", "list(V)"),
    "chain": ("itertools.chain([1], [2])", "list(V)"),
    "count": ("itertools.count(5)", "next(V)"),
    "keys": ("{'a': 1}.keys()", "'a' in V, list(V)"),
    "items": ("{'a': 1}.items()", "list(V)"),
    "nested": ("{'a': [Box(1), Box(2)]}", "V['a'][1].w"),
    "table": ("{'t': twice, 's': str}", "V['t'](2), V['s'](3)"),
    "empty_list": ("[]", "V, len(V)"),
    "empty_dict": ("{}", "V, len(V)"),
    "conditional": ("(3 if LIMIT > 5 else None)", "V"),
    "ellipsis": ("...", "V is ..."),
    "sentinel": ("object()", "V is not None"),
}

# name: (program with K for the value and U for the use, where V is what it is called there)
PLACES = {
    "local": ("def f():\n    v = K\n    print(U)\nf()", "v"),
    "global": ("v = K\ndef f(): print(U)\nf()", "v"),
    "argument": ("def f(v): print(U)\nf(K)", "v"),
    "keyword": ("def f(a, *, v): print(a, U)\nf(1, v=K)", "v"),
    "default": ("def f(a, v=K): print(a, U)\nf(1)\nf(2, K)", "v"),
    "default_keyword": ("def f(a, *, v=K): print(a, U)\nf(1)\nf(2, v=K)", "v"),
    "default_none": ("def f(a, v=None):\n    if v is None: v = K\n    print(a, U)\nf(1)\nf(2, K)", "v"),
    "default_method": ("class T:\n    def f(self, a, v=K): print(a, U)\nT().f(1)\nT().f(2, K)", "v"),
    "default_init": ("class T:\n    def __init__(self, v=K): self.v = v\n    def show(self): print(U)\nT().show()\nT(K).show()", "self.v"),
    "field": ("@dataclass\nclass T:\n    v: Any\n    def show(self): print(U)\nT(K).show()", "self.v"),
    "field_default": ("@dataclass\nclass T:\n    a: int\n    v: Any = field(default_factory=lambda: K)\n    def show(self): print(U)\nT(1).show()\nT(1, K).show()", "self.v"),
    "attribute": ("class T:\n    def __init__(self): self.v = K\nt = T()\nprint(U)", "t.v"),
    "attribute_late": ("class T:\n    def __init__(self): self.v = None\n    def fill(self): self.v = K\n    def show(self):\n        if self.v is None: print('none')\n        print(U)\nt = T()\nt.fill()\nt.show()", "self.v"),
    "class_attribute": ("class T:\n    LOOK = (K,)\n    def show(self):\n        v, = self.LOOK\n        print(U)\nT().show()", "v"),
    "returned": ("def g(): return K\ndef f():\n    v = g()\n    print(U)\nf()", "v"),
    "returned_method": ("class T:\n    def g(self): return K\n    @property\n    def p(self): return K\nv = T().g()\nprint(U)\nv = T().p\nprint(U)", "v"),
    "returned_maybe": ("def g(n):\n    if n < 0: return None\n    return K\nfor n in (1, -1):\n    v = g(n)\n    if v is not None: print(U)\n    else: print('none')", "v"),
    "returned_pair": ("def g(): return 1, K\na, v = g()\nprint(a, U)", "v"),
    "ternary": ("def f(c):\n    v = K if c else K\n    print(U)\nf(True)\nf(False)", "v"),
    "or_default": ("def f(v=None):\n    v = v or K\n    print(U)\nf()", "v"),
    "closure": ("def g():\n    v = K\n    def h(): print(U)\n    return h\ng()()", "v"),
    "closure_argument": ("def g(v):\n    def h(a): print(a, U)\n    return h\ng(K)(1)", "v"),
    "loop_tuple": ("for v in (K, K): print(U)", "v"),
    "loop_pairs": ("for a, v in [('p', K), ('q', K)]: print(a, U)", "v"),
    "loop_dict": ("for a, v in {'p': K, 'q': K}.items(): print(a, U)", "v"),
    "list_item": ("x = [K, K]\nprint(*(repr(U) for v in x[:1]))\nv = x[1]\nprint(U)", "v"),
    "list_append": ("x = []\nx.append(K)\nfor v in x: print(U)", "v"),
    "tuple_item": ("x = ('n', K)\nprint(x[0], U)", "x[1]"),
    "dict_item": ("x = {'k': K}\nif 'k' in x:\n    v = x['k']\n    print(U)", "v"),
    "dict_get": ("x = {'k': K}\nfor n in ('k', 'z'):\n    v = x.get(n)\n    if v is None: print('none', n)\n    else: print(U)", "v"),
    "dict_stored": ("x = {}\nx['k'] = K\nv = x.pop('k')\nprint(U, len(x))", "v"),
    "spread": ("def f(a, v): print(a, U)\nx = (1, K)\nf(*x)", "v"),
    "spread_keywords": ("def f(a, v): print(a, U)\nf(**{'a': 1, 'v': K})", "v"),
    "comprehension": ("print([U for v in [K]])", "v"),
    "walrus": ("if (v := K) is not None or True: print(U)", "v"),
    "matched": ("x = ('n', K)\nmatch x:\n    case ('n', v): print(U)\n    case _: print('no')", "v"),
    "wrapped": ("def deco(g):\n    @functools.wraps(g)\n    def h(*a): return g(*a)\n    return h\n@deco\ndef f(v): print(U)\nf(K)", "v"),
    "cached": ("@functools.lru_cache(maxsize=None)\ndef g(n): return K\nv = g(1)\nprint(U)", "v"),
    "yielded": ("def g(): yield K\nfor v in g(): print(U)", "v"),
    "raised": ("class E(Exception):\n    def __init__(self, v): self.v = v\ntry: raise E(K)\nexcept E as e: print(U)", "e.v"),
    "ntuple_field": ("class N(NamedTuple):\n    a: int\n    v: Any\nn = N(1, K)\nprint(n.a, U)", "n.v"),
    "inherited": ("class P:\n    def __init__(self, v): self.v = v\nclass Q(P):\n    def show(self): print(U)\nQ(K).show()", "self.v"),
    "overridden": ("class P:\n    def get(self): raise NotImplementedError\n    def show(self):\n        v = self.get()\n        print(U)\nclass Q(P):\n    def get(self): return K\nQ().show()", "v"),
    "in_try": ("def f():\n    try: v = K\n    except ValueError: v = None\n    if v is not None: print(U)\nf()", "v"),
    "reassigned": ("def f():\n    v = None\n    for i in range(2):\n        if i: v = K\n    if v is None: return\n    print(U)\nf()", "v"),
    "mixed": ("def f(v, k):\n    if k: print(U)\n    else: print('plain', v)\nf(K, True)\nf(0, False)", "v"),
}
NOT_IN = {("none", "returned_maybe")}


def programs(only=""):
    for k, (value, use) in KINDS.items():
        for p, (text, name) in PLACES.items():
            if only not in f"{k}.{p}" or (k, p) in NOT_IN:
                continue
            body = re.sub(r"\bU\b", "\1", re.sub(r"\bK\b", "\0", text))
            use_here = re.sub(r"\bV\b", name, use)
            if "," in use:
                use_here = f"({use_here})"
            yield f"{k}.{p}", HEAD + body.replace("\1", use_here).replace("\0", value) + "\n"


def python(text):
    p = subprocess.run([sys.executable, "-I", "-c", text], input="one\ntwo\n", capture_output=True, text=True, timeout=20)
    return p.stdout, p.returncode, p.stderr.strip().split("\n")[-1]


def one(job):
    name, text, build = job
    want = python(text)
    if want[1]:
        return name, "skip", want[2]
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "p.py"
        src.write_text(text)
        cmd = [sys.executable, str(HERE / "genesis.py"), *(["build", "--no-check", "--no-fallback", str(src), "-o", str(Path(d) / "p")] if build else ["prove", str(src)])]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            return name, "refused", "too slow"
        if p.returncode or build and not (Path(d) / "p").exists():
            lines = [x for x in (p.stdout + p.stderr).strip().split("\n") if x and not x.startswith("  ")]
            return name, "refused", (lines or ["?"])[-1].split("/")[-1]
        if build:
            q = subprocess.run([str(Path(d) / "p")], input="one\ntwo\n", capture_output=True, text=True, timeout=20)
            if (q.stdout, q.returncode) != want[:2]:
                return name, "stopped" if q.returncode == 70 else "WRONG", (q.stdout[-150:] + q.stderr[-150:]).replace("\n", " | ") + " INSTEAD OF " + want[0][-150:].replace("\n", " | ")
    return name, "same", ""


def main():
    args = [a for a in sys.argv[1:] if a != "--build"]
    some = int(os.environ.get("SAMPLE", 0))
    jobs = [(n, t, "--build" in sys.argv) for n, t in programs(args[0] if args else "")]
    if some:
        jobs = random.Random(int(os.environ.get("SEED", 1))).sample(jobs, min(some, len(jobs)))
    seen, by_kind, by_place = Counter(), Counter(), Counter()
    with ProcessPoolExecutor(int(os.environ.get("JOBS", 4))) as pool:
        for name, result, note in pool.map(one, jobs):
            seen[result] += 1
            if result not in ("same", "skip"):
                k, p = name.split(".")
                by_kind[k] += 1
                by_place[p] += 1
                print(result, name, note, flush=True)
    print(dict(seen))
    print("kinds:", by_kind.most_common(25))
    print("places:", by_place.most_common(25))


if __name__ == "__main__":
    main()
