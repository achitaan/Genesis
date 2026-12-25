"""Library features that can be written as ordinary Python before anything else looks at the program."""
import ast
import builtins
import copy
import enum
import importlib
import inspect
import string
import sys

from library import placed
from idioms import LIBRARY, partials
from arguments import arguments
from arrays import arrays
from consoles import consoles, readers
from files import files
from mixins import mixins
from rewrites import DID_YOU_MEAN
from generators import generators
from generators import own
from types_ import Refused, place

TEXT = {
    "string.capwords": '''
def capwords_(s, sep=None):
    if sep is None:
        return ' '.join([w.capitalize() for w in s.split()])
    return sep.join([w.capitalize() for w in s.split(sep)])
''',
    "string.Template": '''
class Template_:
    def __init__(self, template):
        self.template = template
    def fill_(self, given, safe):
        text, out, i = self.template, [], 0
        first = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_"
        while True:
            j = text.find("$", i)
            if j < 0:
                out.append(text[i:])
                return "".join(out)
            out.append(text[i:j])
            i = j + 1
            if text[i:i + 1] == "$":
                out.append("$")
                i += 1
                continue
            brace = text[i:i + 1] == "{"
            k = i + brace
            start = k
            if k < len(text) and text[k] in first:
                while k < len(text) and (text[k] in first or text[k] in "0123456789"):
                    k += 1
            if k == start or brace and text[k:k + 1] != "}":
                if not safe:
                    lines = text[:j + 1].splitlines(True)
                    raise ValueError("Invalid placeholder in string: line " + str(len(lines)) + ", col " + str(j - len("".join(lines[:-1])) + 1))
                out.append("$")
                continue
            word = text[start:k]
            end = k + brace
            if safe and word not in given:
                out.append(text[j:end])
            else:
                out.append(given[word])
            i = end
''',
    "dataclasses.fields": '''
class Field_:
    def __init__(self, name, type): self.name, self.type = name, type
''',
    "zlib.adler32": '''
def adler32_(data, value=1):
    a, b = value & 65535, value >> 16 & 65535
    for x in data:
        a = (a + x) % 65521
        b = (b + a) % 65521
    return b << 16 | a
''',
}
KINDS = ("pack", "unpack", "unpack_from", "iter_unpack", "calcsize")
ERROR = "class struct_error_(Exception): pass"
FROM = '''
def record_at_(d, at, n):
    if at < 0:
        if at + n > 0:
            raise struct_error_(f"not enough data to unpack {n} bytes at offset {at}")
        if at + len(d) < 0:
            raise struct_error_(f"offset {at} out of range for {len(d)}-byte buffer")
        at += len(d)
    if len(d) - at < n:
        raise struct_error_(f"unpack_from requires a buffer of at least {at + n} bytes for unpacking {n} bytes at offset {at} (actual buffer size is {len(d)})")
    return d[at:at + n]
'''
CALENDAR = '''
import calendar as calendar_
import datetime as datetime_
class Calendar_:
    def __init__(self, firstweekday=0):
        self.first_ = firstweekday
    def getfirstweekday(self):
        return self.first_ % 7
    def setfirstweekday(self, firstweekday):
        self.first_ = firstweekday
    def iterweekdays(self):
        for i in range(self.first_, self.first_ + 7):
            yield i % 7
    def span_(self, year, month):
        start, size = calendar_.monthrange(year, month)
        before = (start - self.first_) % 7
        return before, size, (self.first_ - start - size) % 7
    def itermonthdays(self, year, month):
        before, size, after = self.span_(year, month)
        for i in range(before): yield 0
        for i in range(1, size + 1): yield i
        for i in range(after): yield 0
    def itermonthdays2(self, year, month):
        for i, d in enumerate(self.itermonthdays(year, month), self.first_): yield d, i % 7
    def itermonthdates(self, year, month):
        before, size, after = self.span_(year, month)
        start = datetime_.date(year, month, 1)
        for i in range(-before, size + after): yield start + datetime_.timedelta(days=i)
    def monthdayscalendar(self, year, month):
        days = list(self.itermonthdays(year, month))
        return [days[i:i + 7] for i in range(0, len(days), 7)]
    def monthdays2calendar(self, year, month):
        days = list(self.itermonthdays2(year, month))
        return [days[i:i + 7] for i in range(0, len(days), 7)]
    def monthdatescalendar(self, year, month):
        days = list(self.itermonthdates(year, month))
        return [days[i:i + 7] for i in range(0, len(days), 7)]
'''
ISO = '''
import datetime as datetime_
def iso_day_(year, week, day):
    if not 1 <= year <= 9999:
        raise ValueError("year must be in 1..9999, not " + str(year))
    first = datetime_.date(year, 1, 1)
    if not 0 < week < 53 and not (week == 53 and (first.weekday() == 3 or first.weekday() == 2 and (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)))):
        raise ValueError("Invalid week: " + str(week))
    if not 0 < day < 8:
        raise ValueError("Invalid day: " + str(day) + " (range is [1, 7])")
    start = datetime_.date(year, 1, 4)
    return datetime_.date.fromordinal(start.toordinal() - start.weekday() + (week - 1) * 7 + day - 1)
'''
MOMENT = '''
import datetime as datetime_
def iso_moment_(s):
    if len(s) < 7 or not s[:4].isdigit():
        raise ValueError("Invalid isoformat string: " + repr(s))
    if s[4] != "-" or s[7:8] != "-":
        native_stop("this form of a date is not supported by the experiment")
    try:
        d = datetime_.date.fromisoformat(s[:10])
        if len(s) == 10:
            return datetime_.datetime(d.year, d.month, d.day)
        for i in range(11, len(s)):
            if s[i] in "+-Z":
                d2 = datetime_.datetime.combine(d, datetime_.time.fromisoformat(s[11:i]))
                return clock_zone_(d2, clock_suffix_(s[i:]))
        return datetime_.datetime.combine(d, datetime_.time.fromisoformat(s[11:]))
    except ValueError as e:
        if str(e).startswith("Invalid isoformat"):
            raise ValueError("Invalid isoformat string: " + repr(s))
        raise
'''
DIFF = '''
class SequenceMatcher_:
    def __init__(self, isjunk=None, a='', b='', autojunk=True):
        if isjunk is not None:
            native_stop("difflib with a function for junk is not supported by the experiment")
        self.a, self.b, self.autojunk = a, b, autojunk
        self.places = {}
        self.index_()
    def index_(self):
        places = {}
        for j, x in enumerate(self.b):
            if x in places:
                places[x].append(j)
            else:
                places[x] = [j]
        n = len(self.b)
        if self.autojunk and n >= 200:
            most = n // 100 + 1
            places = {x: js for x, js in places.items() if len(js) <= most}
        self.places = places
    def set_seq1(self, a):
        self.a = a
    def set_seq2(self, b):
        self.b = b
        self.index_()
    def set_seqs(self, a, b):
        self.a = a
        self.b = b
        self.index_()
    def longest_(self, alo, ahi, blo, bhi):
        a, b, places = self.a, self.b, self.places
        i0, j0, size = alo, blo, 0
        ends = {}
        for i in range(alo, ahi):
            now = {}
            if a[i] in places:
                for j in places[a[i]]:
                    if j < blo:
                        continue
                    if j >= bhi:
                        break
                    k = ends.get(j - 1, 0) + 1
                    now[j] = k
                    if k > size:
                        i0, j0, size = i - k + 1, j - k + 1, k
            ends = now
        while i0 > alo and j0 > blo and a[i0 - 1] == b[j0 - 1]:
            i0, j0, size = i0 - 1, j0 - 1, size + 1
        while i0 + size < ahi and j0 + size < bhi and a[i0 + size] == b[j0 + size]:
            size += 1
        return i0, j0, size
    def find_longest_match(self, alo=0, ahi=None, blo=0, bhi=None):
        i, j, k = self.longest_(alo, len(self.a) if ahi is None else ahi, blo, len(self.b) if bhi is None else bhi)
        return Match_(i, j, k)
    def get_matching_blocks(self):
        todo = [(0, len(self.a), 0, len(self.b))]
        found = []
        while todo:
            alo, ahi, blo, bhi = todo.pop()
            i, j, k = self.longest_(alo, ahi, blo, bhi)
            if k:
                found.append((i, j, k))
                if alo < i and blo < j:
                    todo.append((alo, i, blo, j))
                if i + k < ahi and j + k < bhi:
                    todo.append((i + k, ahi, j + k, bhi))
        found.sort()
        i1, j1, k1 = 0, 0, 0
        out = []
        for i2, j2, k2 in found:
            if i1 + k1 == i2 and j1 + k1 == j2:
                k1 += k2
            else:
                if k1:
                    out.append(Match_(i1, j1, k1))
                i1, j1, k1 = i2, j2, k2
        if k1:
            out.append(Match_(i1, j1, k1))
        out.append(Match_(len(self.a), len(self.b), 0))
        return out
    def get_opcodes(self):
        i, j = 0, 0
        out = []
        for ai, bj, size in self.get_matching_blocks():
            tag = "replace" if i < ai and j < bj else "delete" if i < ai else "insert" if j < bj else ""
            if tag:
                out.append((tag, i, ai, j, bj))
            i, j = ai + size, bj + size
            if size:
                out.append(("equal", ai, i, bj, j))
        return out
    def ratio(self):
        n = len(self.a) + len(self.b)
        same = sum([m.size for m in self.get_matching_blocks()])
        return 2.0 * same / n if n else 1.0
    def quick_ratio(self):
        left = {}
        for x in self.b:
            left[x] = left.get(x, 0) + 1
        same = 0
        for x in self.a:
            k = left.get(x, 0)
            left[x] = k - 1
            if k > 0:
                same += 1
        n = len(self.a) + len(self.b)
        return 2.0 * same / n if n else 1.0
    def real_quick_ratio(self):
        n = len(self.a) + len(self.b)
        return 2.0 * min(len(self.a), len(self.b)) / n if n else 1.0
from typing import NamedTuple
class Match_(NamedTuple):
    a: int
    b: int
    size: int
def get_close_matches_(word, possibilities, n=3, cutoff=0.6):
    if not n > 0:
        raise ValueError(f"n must be > 0: {n!r}")
    if not 0.0 <= cutoff <= 1.0:
        raise ValueError(f"cutoff must be in [0.0, 1.0]: {cutoff!r}")
    found = []
    s = SequenceMatcher_(None, "", word)
    for x in possibilities:
        s.set_seq1(x)
        if s.real_quick_ratio() >= cutoff and s.quick_ratio() >= cutoff:
            r = s.ratio()
            if r >= cutoff:
                found.append((r, x))
    found.sort(reverse=True)
    return [x for r, x in found[:n]]
def diff_groups_(a, b, n):
    codes = SequenceMatcher_(None, a, b).get_opcodes()
    if not codes:
        codes = [("equal", 0, 1, 0, 1)]
    if codes[0][0] == "equal":
        tag, i1, i2, j1, j2 = codes[0]
        codes[0] = tag, max(i1, i2 - n), i2, max(j1, j2 - n), j2
    if codes[-1][0] == "equal":
        tag, i1, i2, j1, j2 = codes[-1]
        codes[-1] = tag, i1, min(i2, i1 + n), j1, min(j2, j1 + n)
    out = []
    group = []
    for tag, i1, i2, j1, j2 in codes:
        if tag == "equal" and i2 - i1 > n + n:
            group.append((tag, i1, min(i2, i1 + n), j1, min(j2, j1 + n)))
            out.append(group)
            group = []
            i1, j1 = max(i1, i2 - n), max(j1, j2 - n)
        group.append((tag, i1, i2, j1, j2))
    if group and not (len(group) == 1 and group[0][0] == "equal"):
        out.append(group)
    return out
def diff_range_(start, stop):
    first = start + 1
    size = stop - start
    if size == 1:
        return str(first)
    if not size:
        first -= 1
    return f"{first},{size}"
def unified_diff_(a, b, fromfile='', tofile='', fromfiledate='', tofiledate='', n=3, lineterm='\\n'):
    out = []
    for group in diff_groups_(a, b, n):
        if not out:
            out.append(f"--- {fromfile}" + ("\\t" + fromfiledate if fromfiledate else "") + lineterm)
            out.append(f"+++ {tofile}" + ("\\t" + tofiledate if tofiledate else "") + lineterm)
        first, last = group[0], group[-1]
        out.append(f"@@ -{diff_range_(first[1], last[2])} +{diff_range_(first[3], last[4])} @@{lineterm}")
        for tag, i1, i2, j1, j2 in group:
            if tag == "equal":
                for x in a[i1:i2]:
                    out.append(" " + x)
                continue
            if tag != "insert":
                for x in a[i1:i2]:
                    out.append("-" + x)
            if tag != "delete":
                for x in b[j1:j2]:
                    out.append("+" + x)
    return iter(out)
'''
TEXT["calendar.Calendar"] = CALENDAR
TEXT["statistics.linear_regression"] = '''
import math as math_
from typing import NamedTuple
class LinearRegression(NamedTuple):
    slope: float
    intercept: float
def linear_regression_(x, y):
    n = len(x)
    if len(y) != n:
        raise StatisticsError('linear regression requires that both inputs have same number of data points')
    if n < 2:
        raise StatisticsError('linear regression requires at least two data points')
    xbar, ybar = math_.fsum(x) / n, math_.fsum(y) / n
    xs = [a - xbar for a in x]
    sxy, sxx = native_sumprod(xs, [b - ybar for b in y]) + 0.0, native_sumprod(xs, xs)
    if not sxx:
        raise StatisticsError('x is constant')
    slope = sxy / sxx
    return LinearRegression(slope, ybar - slope * xbar)
'''
TEXT["statistics.multimode"] = '''
def multimode_(data):
    count = {}
    for x in data:
        count[x] = count.get(x, 0) + 1
    top = max(count.values(), default=0)
    return [x for x, k in count.items() if k == top]
'''
TEXT |= {"difflib." + k: DIFF for k in ("SequenceMatcher", "get_close_matches", "unified_diff")}
TEXT |= {"os.path." + k: v for k, v in {
    "basename": "def basename_(p):\n return p[p.rfind('/') + 1:]",
    "dirname": "def dirname_(p):\n head = p[:p.rfind('/') + 1]\n return head.rstrip('/') if head.strip('/') else head",
    "split": "def split_(p):\n i = p.rfind('/') + 1\n head = p[:i]\n return (head.rstrip('/') if head.strip('/') else head), p[i:]",
    "splitext": "def splitext_(p):\n base = p.rfind('/') + 1\n i = p.rfind('.')\n if i > base and p[base:i].strip('.'):\n  return p[:i], p[i:]\n return p, ''",
    "join": "def join_(p, *more):\n for x in more:\n  if x.startswith('/'):\n   p = x\n  elif not p or p.endswith('/'):\n   p = p + x\n  else:\n   p = p + '/' + x\n return p",
    "isabs": "def isabs_(p):\n return p.startswith('/')",
    "normpath": "def normpath_(p):\n if not p:\n  return '.'\n lead = 0 if not p.startswith('/') else 2 if p.startswith('//') and not p.startswith('///') else 1\n out = []\n for x in p.split('/'):\n  if x in ('', '.'):\n   continue\n  if x != '..' or not lead and not out or out and out[-1] == '..':\n   out.append(x)\n  elif out:\n   out.pop()\n return '/' * lead + '/'.join(out) or '.'",
}.items()}
LIMIT = '''
from fractions import Fraction as Fraction_
def limit_denominator_(x, top=1000000):
    if top < 1:
        raise ValueError("max_denominator should be at least 1")
    if x.denominator <= top:
        return Fraction_(x)
    p0, q0, p1, q1 = 0, 1, 1, 0
    n, d = x.numerator, x.denominator
    while True:
        a = n // d
        q2 = q0 + a * q1
        if q2 > top:
            break
        p0, q0, p1, q1 = p1, q1, p0 + a * p1, q2
        n, d = d, n - a * d
    k = (top - q0) // q1
    if 2 * d * (q0 + k * q1) <= x.denominator:
        return Fraction_(p1, q1)
    return Fraction_(p0 + k * p1, q0 + k * q1)
'''
CHECK = '''
def fits_(name, n):
    if name not in SHAPES_:
        native_stop("inspect.signature of this function is not supported by the experiment")
    low, high, names = SHAPES_[name]
    if n > high >= 0:
        raise TypeError("too many positional arguments")
    if n < low:
        raise TypeError("missing a required argument: " + repr(names[n]))
'''
CMP = '''
class Key_:
    def __init__(self, obj): self.obj = obj
    def __lt__(self, other): return F_(self.obj, other.obj) < 0
    def __gt__(self, other): return F_(self.obj, other.obj) > 0
    def __eq__(self, other): return F_(self.obj, other.obj) == 0
    def __le__(self, other): return F_(self.obj, other.obj) <= 0
    def __ge__(self, other): return F_(self.obj, other.obj) >= 0
'''
SIGNS = {"add": "a + b", "sub": "a - b", "mul": "a * b", "truediv": "a / b", "floordiv": "a // b", "mod": "a % b", "pow": "a ** b", "and": "a & b", "or": "a | b", "xor": "a ^ b",
         "lt": "a < b", "le": "a <= b", "gt": "a > b", "ge": "a >= b", "eq": "a == b", "ne": "a != b", "neg": "-a", "abs": "abs(a)", "len": "len(a)", "contains": "b in a", "getitem": "a[b]", "str": "str(a)", "repr": "repr(a)", "bool": "bool(a)"}
SIZES = {"b": 1, "B": 1, "h": 2, "H": 2, "i": 4, "I": 4, "l": 4, "L": 4, "q": 8, "Q": 8}


TEE = """
from collections import deque as deque_
def tee_(source, mine, other):
    while True:
        if mine:
            yield mine.popleft()
        else:
            try: x = next(source)
            except StopIteration: return
            other.append(x)
            yield x
"""


def expr(text, at, **parts):
    e = placed(ast.parse(text, mode="eval").body, at)

    class Put(ast.NodeTransformer):
        def visit_Name(self, n):
            return parts.get(n.id, n)
    return Put().visit(e)


def shown_doc(n):
    """The __doc__ of a function, class or module, with the indentation that Python takes away."""
    text = ast.get_docstring(n, False)
    if text is None:
        return None
    got = {}
    exec(f"def f():\n    {text!r}", got)
    return got["f"].__doc__


SLICE = '''
class slice_:
    def __init__(self, start, stop, step):
        self.start = start
        self.stop = stop
        self.step = step
    def __repr__(self): return f"slice({self.start!r}, {self.stop!r}, {self.step!r})"
    def __eq__(self, o): return isinstance(o, slice_) and self.start == o.start and self.stop == o.stop and self.step == o.step
'''


class Shims:
    def __init__(self, module):
        self.module, self.mods, self.froms = module, {}, {}
        for s in ast.walk(module):
            if isinstance(s, ast.Import):
                self.mods.update({a.asname or a.name: a.name for a in s.names})
            elif isinstance(s, ast.ImportFrom):
                self.froms.update({a.asname or a.name: f"{s.module}.{a.name}" for a in s.names})
        self.used, self.after = {}, []
        methods = {id(f) for c in ast.walk(module) if isinstance(c, ast.ClassDef) for f in c.body}  # their names hide nothing
        self.stored = {n.id for n in ast.walk(module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.arg for n in ast.walk(module) if isinstance(n, ast.arg)} | {n.name for n in ast.walk(module) if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and id(n) not in methods}

    def full(self, n):
        if isinstance(n, ast.Name):
            return None if n.id in self.stored else self.froms.get(n.id, n.id)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in self.mods and n.value.id not in self.stored:
            return f"{self.mods[n.value.id]}.{n.attr}"
        if isinstance(n, ast.Attribute) and self.full(n.value) == "os.path":
            return "os.path." + n.attr
        return None

    def computed_defaults(self):
        """def f(rate=str(RATE)): the value is computed once, where the def or its class stands."""
        hints = {h[2:4] for h in getattr(self.module, "hints", ()) if h[0] == "a computed default"}
        if not hints:
            return
        body = []
        for s in self.module.body:
            attributes = {t.id for t in ast.walk(s) if isinstance(t, ast.Name) and not isinstance(t.ctx, ast.Load)} | {f.name for f in s.body if isinstance(f, (ast.FunctionDef, ast.ClassDef))} if isinstance(s, ast.ClassDef) else set()
            for f in [s] if isinstance(s, ast.FunctionDef) else [f for f in s.body if isinstance(f, ast.FunctionDef)] if isinstance(s, ast.ClassDef) else []:
                for ds in (f.args.defaults, f.args.kw_defaults):
                    for i, d in enumerate(ds):
                        if d is not None and any((getattr(n, "lineno", 0), getattr(n, "col_offset", 0)) in hints for n in ast.walk(d)) and not any(isinstance(n, ast.Name) and n.id in attributes for n in ast.walk(d)):
                            k = f"default_{d.lineno}_{d.col_offset}_"
                            body.append(ast.copy_location(ast.Assign([ast.copy_location(ast.Name(k, ast.Store()), d)], d), d))
                            ds[i] = ast.copy_location(ast.Name(k, ast.Load()), d)
            body.append(s)
        self.module.body = body

    def inner_defaults(self):
        """def move(x, side=step[0]) inside a function that only calls it: the default is computed where the def stands and given at each call."""
        fixed = lambda v: isinstance(v, (ast.Constant, ast.Lambda)) or isinstance(v, ast.Name) and v.id not in mine or isinstance(v, (ast.Tuple, ast.UnaryOp, ast.USub, ast.Load)) and all(fixed(y) for y in ast.iter_child_nodes(v))
        for f in [f for f in ast.walk(self.module) if isinstance(f, ast.FunctionDef)]:
            inner = [n for n in own(f) if isinstance(n, ast.FunctionDef)]
            mine = {n.id for n in ast.walk(f) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.arg for n in ast.walk(f) if isinstance(n, ast.arg)} if inner else set()
            for g in inner:
                a = g.args
                named = a.posonlyargs + a.args
                asked = [(p, d, None) for p, d in zip(named[len(named) - len(a.defaults):], a.defaults)] + [(p, d, 1) for p, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None]
                moved = [(p, d) for p, d, _ in asked if not fixed(d)]
                if not moved or a.posonlyargs or a.vararg or a.kwarg or g.decorator_list or sum(h.name == g.name for h in inner) != 1:
                    continue
                uses = [n for n in ast.walk(f) if isinstance(n, ast.Name) and n.id == g.name]
                late = {id(n) for h in ast.walk(f) if h is not f and isinstance(h, (ast.FunctionDef, ast.Lambda, ast.ClassDef, ast.GeneratorExp)) for n in ast.walk(h)}
                calls = [n for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == g.name]
                if len(uses) != len(calls) or any(id(n) in late for n in uses) or any(isinstance(x, ast.Starred) for n in calls for x in n.args) or any(k.arg is None for n in calls for k in n.keywords):
                    continue
                before = []
                for p, d in moved:
                    k = f"{g.name}_{p.arg}_{g.lineno}_"
                    before.append(ast.copy_location(ast.Assign([ast.copy_location(ast.Name(k, ast.Store()), d)], d), d))
                    at = named.index(p) if p in named else None
                    for n in calls:
                        if not (at is not None and len(n.args) > at) and not any(w.arg == p.arg for w in n.keywords):
                            n.keywords.append(ast.copy_location(ast.keyword(p.arg, ast.copy_location(ast.Name(k, ast.Load()), n)), n))
                    if at is not None:
                        a.defaults[at - len(named) + len(a.defaults)] = ast.copy_location(ast.Constant(None), d)
                    else:
                        a.kw_defaults[a.kwonlyargs.index(p)] = None
                # Parameters without a default may not follow one that has one, so None stands in where every call gives a value.
                if len(moved) == len([1 for *_, k in asked if k is None]):
                    a.defaults = []
                for h in ast.walk(f):
                    for name in ("body", "orelse", "finalbody"):
                        b = getattr(h, name, None)
                        if isinstance(b, list) and any(s is g for s in b):
                            i = next(i for i, s in enumerate(b) if s is g)
                            b[i:i] = before

    def field_tables(self):
        """self.__dict__.update(table), and a loop over a table with setattr(self, name, ...): one assignment for each field."""
        uses = [s for s in ast.walk(self.module) if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)]
        update = lambda s: isinstance(s, ast.Expr) and isinstance(c := s.value, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "update" and isinstance(c.func.value, ast.Attribute) and c.func.value.attr == "__dict__" and isinstance(c.func.value.value, ast.Name)
        if not any(update(s) or isinstance(s.value.func, ast.Name) and s.value.func.id == "setattr" for s in uses):
            return
        inner = {id(m) for s in uses if update(s) for m in ast.walk(s.value.func)}
        asks = any(isinstance(n, ast.Attribute) and n.attr == "__dict__" and id(n) not in inner or isinstance(n, ast.Name) and n.id in ("vars", "hasattr") for n in ast.walk(self.module))
        others = any(isinstance(n, ast.Name) and n.id == "getattr" for n in ast.walk(self.module))
        texts = {n.value for n in ast.walk(self.module) if isinstance(n, ast.Constant) and isinstance(n.value, str)} | {k.arg for n in ast.walk(self.module) if isinstance(n, ast.Call) for k in n.keywords if k.arg}

        def table(x, c):
            """The items of NAME or self.NAME, a dictionary that is written once and never changed."""
            where = self.module.body if isinstance(x, ast.Name) else c.body if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id in ("self", "cls", c.name) else None
            if where is None:
                return None
            k = x.id if isinstance(x, ast.Name) else x.attr
            made = [s for s in where if isinstance(s, (ast.Assign, ast.AnnAssign)) and any(isinstance(t, ast.Name) and t.id == k for t in (s.targets if isinstance(s, ast.Assign) else [s.target]))]
            same = lambda n: isinstance(n, ast.Name) and n.id == k or isinstance(n, ast.Attribute) and n.attr == k
            stores = sum(same(n) and not isinstance(n.ctx, ast.Load) or isinstance(n, ast.arg) and n.arg == k for n in ast.walk(self.module))
            changed = any(isinstance(n, ast.Subscript) and same(n.value) and not isinstance(n.ctx, ast.Load) or isinstance(n, ast.Attribute) and same(n.value) and n.attr in ("update", "pop", "popitem", "clear", "setdefault") for n in ast.walk(self.module))
            if len(made) != 1 or stores != 1 or changed or not isinstance(made[0].value, ast.Dict):
                return None
            d = made[0].value
            if not all(isinstance(q, ast.Constant) and isinstance(q.value, str) and q.value.isidentifier() for q in d.keys):
                return None
            return [(q.value, v) for q, v in zip(d.keys, d.values)]
        fixed = lambda v: isinstance(v, ast.Constant) or isinstance(v, (ast.Tuple, ast.UnaryOp, ast.USub, ast.Load)) and all(fixed(y) for y in ast.iter_child_nodes(v))

        class Put(ast.NodeTransformer):
            def __init__(self, names):
                self.names = names

            def visit_Name(self, n):
                v = self.names.get(n.id)
                return ast.copy_location(copy.deepcopy(v), n) if v is not None and isinstance(n.ctx, ast.Load) else n

        for c in [c for c in ast.walk(self.module) if isinstance(c, ast.ClassDef)]:
            methods = {f.name for f in c.body if isinstance(f, ast.FunctionDef)}

            def rewrite(s, me):
                if update(s) and s.value.func.value.value.id == me:
                    c_ = s.value
                    if len(c_.args) > 1 or any(k.arg is None for k in c_.keywords):
                        return [s]
                    out = []
                    if c_.args:
                        x = c_.args[0]
                        known = table(x, c)
                        if known is not None:
                            out = [placed(ast.parse(f"{me}.{k} = {ast.unparse(v) if fixed(v) else f'{ast.unparse(x)}[{k!r}]'}").body[0], s) for k, v in known]
                        else:
                            if asks:
                                return [s]
                            read = {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute)} - methods
                            mine = {n.attr for n in ast.walk(c) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)} - methods
                            names = sorted((read & texts - set(dir(dict)) - set(dir(str)) - set(dir(list))) | mine & texts)
                            if not names:
                                return [s]
                            t = f"given_{s.lineno}_"
                            text = f"{t} = X_\nfor k_ in {t}:\n if k_ {'not in' if others else 'in'} {(*(names if others else sorted((read | methods) - set(names))), '')!r}: native_stop('a field with this name is not supported by the experiment here')\n"
                            text += "".join(f"if {k!r} in {t}: {me}.{k} = {t}[{k!r}]\n" for k in names)
                            out = [placed(y, s) for y in ast.parse(text).body]
                            out[0].value = x
                    return out + [ast.copy_location(ast.Assign([ast.copy_location(ast.Attribute(ast.copy_location(ast.Name(me, ast.Load()), s), k.arg, ast.Store()), s)], k.value), s) for k in c_.keywords]
                if isinstance(s, ast.For) and not s.orelse and isinstance(s.iter, ast.Call) and isinstance(s.iter.func, ast.Attribute) and s.iter.func.attr == "items" and not s.iter.args and isinstance(s.target, ast.Tuple) and len(s.target.elts) == 2 and isinstance(s.target.elts[0], ast.Name):
                    key, value = s.target.elts
                    sets = [y for y in ast.walk(s) if isinstance(y, ast.Call) and isinstance(y.func, ast.Name) and y.func.id == "setattr" and len(y.args) == 3 and ast.unparse(y.args[0]) == me and ast.unparse(y.args[1]) == key.id]
                    known = table(s.iter.func.value, c) if sets else None
                    names = [value] if isinstance(value, ast.Name) else value.elts if isinstance(value, ast.Tuple) else []
                    if not known or len(known) > 60 or not all(isinstance(q, ast.Name) for q in names) or any(isinstance(y, (ast.Break, ast.Continue)) or isinstance(y, ast.Name) and y.id in {key.id, *(q.id for q in names)} and isinstance(y.ctx, ast.Store) for b in s.body for y in ast.walk(b)):
                        return [s]
                    out = []
                    for k, v in known:
                        if isinstance(value, ast.Tuple):
                            if not isinstance(v, ast.Tuple) or len(v.elts) != len(names):
                                return [s]
                            got = dict(zip([q.id for q in names], v.elts))
                        else:
                            got = {value.id: v}
                        used = {y.id for b in s.body for y in ast.walk(b) if isinstance(y, ast.Name)}
                        if any(q in used and not fixed(v) for q, v in got.items()):
                            return [s]
                        out += [Put({**got, key.id: ast.Constant(k)}).visit(copy.deepcopy(b)) for b in s.body]
                    after = {y.id for f in c.body if isinstance(f, ast.FunctionDef) for y in ast.walk(f) if isinstance(y, ast.Name) and isinstance(y.ctx, ast.Load) and s in ast.walk(f) and y.lineno > s.end_lineno}
                    if after & {key.id, *(q.id for q in names)}:
                        return [s]
                    return out
                return [s]
            for f in [f for f in c.body if isinstance(f, ast.FunctionDef) and f.args.args]:
                f.body = [y for s in f.body for y in rewrite(s, f.args.args[0].arg)]

    def own_names(self):
        """for name in vars(self): the names of the fields, where the class sets each of them when an object is made."""
        classes = [c for c in ast.walk(self.module) if isinstance(c, ast.ClassDef)]
        for c in classes:
            loops = [(f, n) for f in c.body if isinstance(f, ast.FunctionDef) and f.args.args and not f.decorator_list for n in ast.walk(f) if isinstance(n, (ast.For, ast.comprehension)) and ast.unparse(n.iter) == f.args.args[0].arg + ".__dict__"]
            if not loops or c.bases or any(ast.unparse(b) == c.name for d in classes for b in d.bases):
                continue
            stored = {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load)}
            if any("dataclass" in ast.unparse(d) for d in c.decorator_list):
                if any(isinstance(s, ast.AnnAssign) and ("ClassVar" in ast.unparse(s.annotation) or "InitVar" in ast.unparse(s.annotation)) for s in c.body):
                    continue
                names = [s.target.id for s in c.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)]
            else:
                first = next((f for f in c.body if isinstance(f, ast.FunctionDef) and f.name == "__init__"), None)
                if first is None or any(isinstance(n, ast.Return) for n in ast.walk(first)):
                    continue
                me, names = first.args.args[0].arg, []
                for s in first.body:
                    for t in s.targets if isinstance(s, ast.Assign) else [s.target] if isinstance(s, ast.AnnAssign) and s.value else []:
                        names += [x.attr for x in (t.elts if isinstance(t, ast.Tuple) else [t]) if isinstance(x, ast.Attribute) and ast.unparse(x.value) == me and x.attr not in names]
            mine = {n.attr for f in c.body if isinstance(f, ast.FunctionDef) and f.args.args for n in ast.walk(f) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load) and ast.unparse(n.value) == f.args.args[0].arg}
            others = {s.target.id for d in classes if d is not c for s in d.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)} | {n.attr for d in classes if d is not c for n in ast.walk(d) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load)}
            if not names or not mine <= set(names) or stored - set(names) - others:
                continue
            for f, n in loops:
                n.iter = placed(ast.Tuple([ast.Constant(x) for x in names], ast.Load()), n.iter)

    def pattern_texts(self):
        """WORD.pattern, where WORD = re.compile("...") at the top of the module, is that text."""
        if not any(isinstance(n, ast.Attribute) and n.attr == "pattern" for n in ast.walk(self.module)):
            return
        count, texts = {}, {}
        for n in ast.walk(self.module):
            k = n.id if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) else n.arg if isinstance(n, ast.arg) else n.name if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else None
            count[k] = count.get(k, 0) + 1

        class Put(ast.NodeTransformer):
            def visit_Attribute(self, n):
                self.generic_visit(n)
                if n.attr == "pattern" and isinstance(n.value, ast.Name) and n.value.id in texts:
                    return ast.copy_location(ast.Constant(texts[n.value.id]), n)
                return n
        for s in self.module.body:
            Put().visit(s)
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and count[s.targets[0].id] == 1 and isinstance(s.value, ast.Call) and s.value.args and self.full(s.value.func) == "re.compile":
                x = s.value.args[0]
                if all(isinstance(n, (ast.Constant, ast.JoinedStr, ast.FormattedValue, ast.BinOp, ast.Add, ast.Load)) for n in ast.walk(x)):
                    text = eval(compile(ast.fix_missing_locations(ast.Expression(x)), "pattern", "eval"), {"__builtins__": {}})
                    if isinstance(text, str):
                        texts[s.targets[0].id] = text

    def aliases(self):
        """D = Decimal: another name for something that a module holds."""
        count = {}
        for n in ast.walk(self.module):
            k = n.id if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) else n.arg if isinstance(n, ast.arg) else n.name if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else None
            count[k] = count.get(k, 0) + 1
        named = {}
        for s in self.module.body:
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and count[s.targets[0].id] == 1 and isinstance(s.value, (ast.Name, ast.Attribute)):
                f = self.full(s.value) or ""
                if f.rpartition(".")[0] in ("decimal", "fractions", "datetime", "collections") and isinstance(getattr(importlib.import_module(f.rpartition(".")[0]), f.rpartition(".")[2], None), type):
                    named[s.targets[0].id] = s
        if not named:
            return
        self.module.body = [s for s in self.module.body if s not in named.values()]

        class Do(ast.NodeTransformer):
            def visit_Name(self, n):
                return placed(copy.deepcopy(named[n.id].value), n) if n.id in named else n
        Do().visit(self.module)

    def returned_names(self):
        """x = E; return x is return E, which also works for an iterator and for a name that has held values of other types."""
        for f in [n for n in ast.walk(self.module) if isinstance(n, ast.FunctionDef)]:
            nested = {id(y) for n in ast.walk(f) if n is not f and isinstance(n, (ast.FunctionDef, ast.Lambda, ast.ClassDef)) for y in ast.walk(n)}
            kept = {y.id for n in ast.walk(f) if id(n) in nested or isinstance(n, ast.Try) for y in ([n] if id(n) in nested else [z for s in n.finalbody for z in ast.walk(s)]) if isinstance(y, ast.Name)}
            kept |= {k for n in ast.walk(f) if isinstance(n, (ast.Global, ast.Nonlocal)) for k in n.names}
            for n in ast.walk(f):
                for ss in (getattr(n, "body", None), getattr(n, "orelse", None), getattr(n, "finalbody", None)):
                    if id(n) in nested or not isinstance(ss, list) or len(ss) < 2 or not isinstance(ss[-1], ast.Return) or not isinstance(ss[-1].value, ast.Name):
                        continue
                    x, s = ss[-1].value.id, ss[-2]
                    if x not in kept and isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and s.targets[0].id == x:
                        ss[-2:] = [ast.copy_location(ast.Return(s.value), s)]

    def run(self):
        for n in ast.walk(self.module):
            # setattr(x, "name", v) as a statement is x.name = v.
            for ss in (getattr(n, "body", None), getattr(n, "orelse", None), getattr(n, "finalbody", None)):
                for i, y in enumerate(ss if isinstance(ss, list) else ()):
                    c = y.value if isinstance(y, ast.Expr) else None
                    if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "setattr" and len(c.args) == 3 and not c.keywords and isinstance(c.args[0], (ast.Name, ast.Attribute)) and isinstance(c.args[1], ast.Constant) and isinstance(c.args[1].value, str) and c.args[1].value.isidentifier():
                        ss[i] = ast.copy_location(ast.Assign([ast.copy_location(ast.Attribute(c.args[0], c.args[1].value, ast.Store()), y)], c.args[2]), y)
        self.returned_names()
        rounds = {"__floor__": "math_lib_.floor", "__ceil__": "math_lib_.ceil", "__trunc__": "math_lib_.trunc", "__round__": "round", "__abs__": "abs"}
        rounds = {k: v for k, v in rounds.items() if not any(isinstance(f, ast.FunctionDef) and f.name == k for f in ast.walk(self.module)) and v not in self.stored}
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in rounds and not n.args and not n.keywords and not (isinstance(n.func.value, ast.Call) and ast.unparse(n.func.value.func) == "super"):
                # x.__floor__() of a number is math.floor(x).
                n.args, n.func = [n.func.value], placed(ast.parse(rounds[n.func.attr], mode="eval").body, n)
                if isinstance(n.func, ast.Attribute) and "math_lib_" not in self.mods:
                    self.mods["math_lib_"] = "math"
                    at = next((i for i, s in enumerate(self.module.body) if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) and not (isinstance(s, ast.ImportFrom) and s.module == "__future__")), 0)
                    self.module.body.insert(at, ast.copy_location(ast.Import([ast.copy_location(ast.alias("math", "math_lib_"), n)]), self.module.body[at]))
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and self.full(n.func) == "dict" and len(n.args) < 2 and any(k.arg is None for k in n.keywords) and not any(isinstance(a, ast.Starred) for a in n.args):
                # dict(x, a=1, **y) is {**dict(x), "a": 1, **y}.
                first = [ast.copy_location(ast.Call(n.func, n.args, []), n)] if n.args else []
                keys = [None] * len(first) + [k.arg and ast.copy_location(ast.Constant(k.arg), k) for k in n.keywords]
                values = first + [k.value for k in n.keywords]
                n.__class__, n._fields, n.keys, n.values = ast.Dict, ast.Dict._fields, keys, values
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call):
                # f(*(a, b)) is f(a, b).
                n.args = [y for x in n.args for y in (x.value.elts if isinstance(x, ast.Starred) and isinstance(x.value, (ast.Tuple, ast.List)) else [x])]
        for n in ast.walk(self.module):
            for k, x in ast.iter_fields(n):
                for i, y in enumerate(x if isinstance(x, list) else [x]):
                    if isinstance(y, (ast.Name, ast.Attribute)) and self.full(y) == "types.NoneType":
                        new = placed(ast.parse("type(None)", mode="eval").body, y)
                        if isinstance(x, list):
                            x[i] = new
                        else:
                            setattr(n, k, new)
        # A library module that is imported and never used.
        names = {n.id for n in ast.walk(self.module) if isinstance(n, ast.Name)}
        for s in ast.walk(self.module):
            if isinstance(s, (ast.Import, ast.ImportFrom)) and (s.module if isinstance(s, ast.ImportFrom) else "") not in ("__future__", "this") and not getattr(s, "level", 0):
                s.names = [a for a in s.names if (a.asname or a.name.split(".")[0]) in names or a.name in ("*", "this", "antigravity") or (s.module if isinstance(s, ast.ImportFrom) else a.name).split(".")[0] not in sys.stdlib_module_names]
        self.module.class_values = {t.id for c in ast.walk(self.module) if isinstance(c, ast.ClassDef) for s in c.body if isinstance(s, ast.Assign) and not isinstance(s.value, ast.Name) for t in s.targets if isinstance(t, ast.Name)}
        self.aliases()
        self.pattern_texts()
        self.plain_bodies()
        partials(self.module)
        self.group_heads()
        self.written_tables()
        self.field_names()
        self.optional_parameters()
        self.shared_keywords()
        self.keyword_tables()
        self.keyword_handlers()
        self.split_choices()
        self.class_helpers()
        self.code_objects()
        consoles(self)
        readers(self)
        arrays(self)
        arguments(self, getattr(self.module, "path", "program.py"))
        files(self)
        mixins(self.module, self.full)
        given = {k.arg for n in ast.walk(self.module) if isinstance(n, ast.Call) for k in n.keywords}
        for n in ast.walk(self.module):
            if isinstance(n, ast.arguments) and n.posonlyargs:
                # def f(x, /): only matters where a keyword argument has the same name.
                if n.kwarg and given & {a.arg for a in n.posonlyargs}:
                    raise Refused(n.posonlyargs[0].lineno, "this use of / among the parameters is not supported yet")
                n.args, n.posonlyargs = n.posonlyargs + n.args, []
        self.streams()
        self.flag_choices()
        self.def_or_value()
        self.field_defaults()
        generators(self.module)
        self.unsent()
        self.star_texts()
        self.tees()
        self.guarded()
        self.init_vars()
        self.local_decorators()
        self.held_functions()
        self.held_slices()
        self.nested()
        by = {c.name: c for c in ast.walk(self.module) if isinstance(c, ast.ClassDef)}
        up = lambda c, deep=0: {t.id for s in c.body if isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value for t in (s.targets if isinstance(s, ast.Assign) else [s.target]) if isinstance(t, ast.Name)} | {n for b in c.bases if ast.unparse(b) in by and deep < 9 for n in up(by[ast.unparse(b)], deep + 1)}
        self.module.class_attributes = {k: up(c) for k, c in by.items()}
        self.caches()
        if "vars" not in self.stored:
            for n in ast.walk(self.module):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "vars" and len(n.args) == 1:
                    n.__class__, n._fields, n.value, n.attr, n.ctx = ast.Attribute, ast.Attribute._fields, n.args[0], "__dict__", ast.Load()
        self.computed_defaults()
        self.inner_defaults()
        self.field_tables()
        self.own_names()
        shown = any(isinstance(n, ast.keyword) and n.arg == "default" for n in ast.walk(self.module))
        for n in ast.walk(self.module):
            # A copy will do for __dict__ where nothing can be stored through it.
            read = n.args if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("dict", "str", "repr", "len", "sorted", "list", "print") else [n.left, *n.comparators] if isinstance(n, ast.Compare) else [n.body] if isinstance(n, ast.Lambda) and shown else [n.value] if isinstance(n, ast.Return) and shown else [n.func.value] if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("items", "keys", "values", "get", "copy") else []
            if isinstance(n, (ast.For, ast.comprehension)) and isinstance(n.iter, ast.Attribute):
                read = [*read, n.iter]  # only the names, which stay the same
            for x in read:
                if isinstance(x, ast.Attribute) and x.attr == "__dict__":
                    x.only_read = True
        self.encoders()
        self.not_implemented()
        self.delegates()
        self.spelled_out()
        self.unusual_caches()
        self.protocols()
        self.unused_types()
        self.class_keywords()
        self.by_class()
        self.walk()
        done = {"inspect", "struct", "cmd"} | ({"zlib"} if not any(isinstance(n, (ast.Name, ast.Attribute)) and (self.full(n) or "").startswith("zlib.") for n in ast.walk(self.module)) else set())
        if not any(isinstance(n, (ast.Name, ast.Attribute)) and (self.full(n) or "").startswith("difflib.") for n in ast.walk(self.module)):
            done.add("difflib")
        for s in ast.walk(self.module):
            if isinstance(s, ast.Import):
                s.names = [a for a in s.names if a.name not in done]
            elif isinstance(s, ast.ImportFrom):
                gone = set(self.gone)
                s.names = [a for a in s.names if s.module not in done and f"{s.module}.{a.name}" not in gone]
        for s in ast.walk(self.module):
            if isinstance(getattr(s, "body", None), list):
                s.body = [x for x in s.body if not (isinstance(x, (ast.Import, ast.ImportFrom)) and not x.names)] or ([] if isinstance(s, ast.Module) else [placed(ast.Pass(), s)])
        at = next((i for i, s in enumerate(self.module.body) if not (isinstance(s, (ast.Import, ast.ImportFrom)) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))), len(self.module.body))
        last = max((i for i, s in enumerate(self.module.body) if isinstance(s, ast.ClassDef)), default=-1) + 1
        self.module.body[last:last] = self.after
        self.module.body[at:at] = [placed(s, n) for text, n in self.used.items() for s in ast.parse(text).body]

    def add(self, text, n):
        self.used.setdefault(text, n)

    def plain_bodies(self):
        """One name for each assignment in a class, with those that follow the class at once in it."""
        for c in ast.walk(self.module):
            if isinstance(c, ast.ClassDef):
                out = []
                for s in c.body:
                    t = s.targets[0] if isinstance(s, ast.Assign) else None
                    if t is not None and len(s.targets) > 1 and all(isinstance(x, ast.Name) for x in s.targets) and isinstance(s.value, (ast.Constant, ast.Name)):
                        out += [ast.copy_location(ast.Assign([x], copy.deepcopy(s.value)), s) for x in s.targets]
                    elif isinstance(t, ast.Tuple) and len(s.targets) == 1 and isinstance(s.value, ast.Tuple) and len(t.elts) == len(s.value.elts) and all(isinstance(x, ast.Name) for x in t.elts) and all(isinstance(x, ast.Constant) for x in s.value.elts):
                        out += [ast.copy_location(ast.Assign([x], v), s) for x, v in zip(t.elts, s.value.elts)]
                    else:
                        out.append(s)
                c.body = out
        out = []
        for s in self.module.body:
            t = s.targets[0] if isinstance(s, ast.Assign) and len(s.targets) == 1 else None
            c = out[-1] if out else None
            if isinstance(c, ast.ClassDef) and isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == c.name and isinstance(s.value, ast.Constant) and not any(ast.unparse(b).split(".")[-1] == "Enum" for b in c.bases):
                if not any(isinstance(x, ast.Name) and x.id == t.attr and not isinstance(x.ctx, ast.Load) or getattr(x, "name", None) == t.attr for b in c.body for x in ([b] if isinstance(b, ast.FunctionDef) else ast.walk(b))):
                    c.body.append(ast.copy_location(ast.Assign([ast.copy_location(ast.Name(t.attr, ast.Store()), t)], s.value), s))
                    continue
            out.append(s)
        self.module.body = out
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "format_map" and len(n.args) == 1 and not n.keywords:
                n.func.attr, n.args, n.keywords = "format", [], [ast.keyword(None, n.args[0])]

    def optional_parameters(self):
        """map(self.merged, names), where merged has more parameters with a default value: it gets a function of one parameter."""
        many = {f.name for c in ast.walk(self.module) if isinstance(c, ast.ClassDef) for f in c.body if isinstance(f, ast.FunctionDef) and f.args.defaults}
        called = {id(n.func) for n in ast.walk(self.module) if isinstance(n, ast.Call)}
        for n in ast.walk(self.module):
            for name, x in list(ast.iter_fields(n)):
                for i, f in enumerate(x) if isinstance(x, list) else [(None, x)]:
                    if isinstance(f, (ast.Name, ast.Attribute)) and id(f) not in called and isinstance(f.ctx, ast.Load) and self.full(f) == "re.escape":
                        new = placed(ast.parse("lambda a_: F(a_)", mode="eval").body, f)
                        new.body.func = f
                        called.add(id(f))
                        if i is None:
                            setattr(n, name, new)
                        else:
                            x[i] = new
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call):
                uses = [(n.keywords[i], "value", 1) for i, k in enumerate(n.keywords) if k.arg == "key"]
                if isinstance(n.func, ast.Name) and n.func.id in ("map", "filter") and len(n.args) > 1 and not any(isinstance(a, ast.Starred) for a in n.args):
                    uses.append((n, None, len(n.args) - 1))
                for x, name, k in uses:
                    f = x.value if name else n.args[0]
                    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.attr in many:
                        ps = ", ".join(f"a{i}_" for i in range(k))
                        new = placed(ast.parse(f"lambda {ps}: F({ps})", mode="eval").body, f)
                        new.body.func = f
                        if name:
                            x.value = new
                        else:
                            n.args[0] = new

    def field_names(self):
        """namedtuple("P", FIELDS), where FIELDS is a constant, and *Color, where Color is an enumeration, are written out."""
        kinds = ("enum.Enum", "enum.IntEnum", "enum.StrEnum")
        members = {}
        for c in self.module.body:
            if isinstance(c, ast.ClassDef) and any(self.full(b) in kinds for b in c.bases):
                rows = [(s.targets[0].id, s.value) for s in c.body if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and not s.targets[0].id.startswith("_")]
                values = [ast.unparse(v) for _, v in rows if not (isinstance(v, ast.Call) and self.full(v.func) == "enum.auto")]
                if len(set(values)) == len(values) and len(values) in (0, len(rows)):
                    members[c.name] = [k for k, _ in rows]
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and self.full(n.func) == "collections.namedtuple" and len(n.args) == 2:
                x = n.args[1]
                if isinstance(x, ast.Name):
                    same = [t for t in ast.walk(self.module) if isinstance(t, ast.Name) and t.id == x.id and not isinstance(t.ctx, ast.Load)]
                    x = next((copy.deepcopy(t.value) for t in self.module.body if isinstance(t, ast.Assign) and len(same) == 1 and t.targets == same), x)
                if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr == "split" and isinstance(x.func.value, ast.Constant) and not x.args:
                    x = x.func.value
                if not (isinstance(x, ast.Constant) or isinstance(x, (ast.Tuple, ast.List)) and all(isinstance(y, ast.Constant) for y in x.elts)):
                    raise Refused(n.lineno, "the fields of this namedtuple are not supported yet")
                n.args[1] = placed(x, n)
            for xs in (n.args if isinstance(n, ast.Call) else n.elts if isinstance(n, (ast.List, ast.Tuple, ast.Set)) else (),):
                for i, x in reversed(list(enumerate(xs))):
                    if isinstance(x, ast.Starred) and isinstance(x.value, ast.Name) and x.value.id in members:
                        xs[i:i + 1] = [placed(ast.parse(f"{x.value.id}.{k}", mode="eval").body, x) for k in members[x.value.id]]

    def keyword_tables(self):
        """TABLE[name](data, *rest, options=x), where every function in the table has the parameter after a *: it becomes the first parameter."""
        defs = {f.name: f for f in self.module.body if isinstance(f, ast.FunctionDef) and not f.decorator_list}
        calls = [n for n in ast.walk(self.module) if isinstance(n, ast.Call)]
        direct = {id(n.func) for n in calls}
        kept = {n.id for n in ast.walk(self.module) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and id(n) not in direct and n.id in defs and defs[n.id].args.kwonlyargs}
        if not kept or any(isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) and n.id in kept or isinstance(n, ast.arg) and n.arg in kept for n in ast.walk(self.module)):
            return
        shapes = {tuple(a.arg for a in defs[k].args.kwonlyargs) for k in kept}
        names = min(shapes)
        given = lambda n: {k.arg for k in n.keywords}
        still = lambda xs: all(isinstance(x.value if isinstance(x, ast.Starred) else x, (ast.Name, ast.Constant)) for x in xs)  # so the order does not matter
        held = [n for n in calls if (isinstance(n.func, ast.Name) and n.func.id in self.stored - {*defs} or isinstance(n.func, ast.Subscript)) and given(n) & {*names}]
        mine = held + [n for n in calls if isinstance(n.func, ast.Name) and n.func.id in kept]
        plain = all(given(n) == {*names} and (still(k.value for k in n.keywords) or still(n.args)) for n in mine)


        if len(shapes) != 1 or not held or not plain or any(any(defs[k].args.kw_defaults) or defs[k].args.kwarg or defs[k].args.posonlyargs for k in kept):
            return
        for k in kept:
            a = defs[k].args
            a.args, a.kwonlyargs, a.kw_defaults = a.kwonlyargs + a.args, [], []
        for n in mine:
            by = {k.arg: k.value for k in n.keywords}
            n.args, n.keywords = [by[k] for k in names] + n.args, []

    def shared_keywords(self):
        """common = {"day": d, "memo": m}, which is only used as **common in calls: each value becomes a variable of its own."""
        for f in ast.walk(self.module):
            if not isinstance(f, ast.FunctionDef):
                continue
            for body in [b for n in ast.walk(f) for k in ("body", "orelse", "finalbody") if isinstance(b := getattr(n, k, None), list)]:
                for s in body[:]:
                    t = s.targets[0] if isinstance(s, ast.Assign) and len(s.targets) == 1 else s.target if isinstance(s, ast.AnnAssign) else None
                    d = s.value if isinstance(t, ast.Name) else None
                    if isinstance(d, ast.Call) and ast.unparse(d.func) == "dict" and not d.args and all(k.arg for k in d.keywords):
                        d = ast.copy_location(ast.Dict([ast.copy_location(ast.Constant(k.arg), d) for k in d.keywords], [k.value for k in d.keywords]), d)
                    if not isinstance(d, ast.Dict) or not d.keys or not all(isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value.isidentifier() for k in d.keys):
                        continue
                    keys = [k.value for k in d.keys]
                    uses = [n for n in ast.walk(self.module) if isinstance(n, ast.Name) and n.id == t.id and n is not t or isinstance(n, ast.arg) and n.arg == t.id]
                    calls = [(n, w) for n in ast.walk(f) if isinstance(n, ast.Call) for w in n.keywords if w.arg is None and any(w.value is u for u in uses)]
                    if not calls or len(calls) != len(uses) or len({*keys}) != len(keys) or any({*keys} & {w.arg for w in n.keywords} for n, _ in calls):
                        continue
                    if any(isinstance(n, (ast.For, ast.While)) and any(x is s for x in ast.walk(n)) and not all(any(x is c for x in ast.walk(n)) for c, _ in calls) for n in ast.walk(f)):
                        continue
                    i = next(i for i, x in enumerate(body) if x is s)
                    names = {k: v if isinstance(v, ast.Constant) else ast.copy_location(ast.Name(f"{t.id}_{k}_", ast.Load()), v) for k, v in zip(keys, d.values)}
                    body[i:i + 1] = [ast.copy_location(ast.Assign([ast.copy_location(ast.Name(f"{t.id}_{k}_", ast.Store()), v)], v), s) for k, v in zip(keys, d.values) if not isinstance(v, ast.Constant)] or [ast.copy_location(ast.Pass(), s)]
                    for n, w in calls:
                        j = next(j for j, x in enumerate(n.keywords) if x is w)
                        n.keywords[j:j + 1] = [ast.copy_location(ast.keyword(k, copy.deepcopy(names[k])), w) for k in keys]

    def split_choices(self):
        """x = a if c else map(f, b): as a statement each part can keep its own type."""
        hints = {h[1:] for h in getattr(self.module, "hints", ()) if h[0] == "a conditional iterator"}
        if not hints:
            return
        asked = lambda x: isinstance(x, ast.IfExp) and (place(x) in hints or asked(x.body) or asked(x.orelse))

        def split(x, make):
            if not asked(x):
                return make(x)
            return ast.copy_location(ast.If(x.test, [split(x.body, make)], [split(x.orelse, make)]), x)

        class Do(ast.NodeTransformer):
            def visit_Assign(self, s):
                return split(s.value, lambda x: ast.copy_location(ast.Assign(copy.deepcopy(s.targets), x), s))

            def visit_AnnAssign(self, s):
                return split(s.value, lambda x: ast.copy_location(ast.AnnAssign(copy.deepcopy(s.target), s.annotation, x, s.simple), s)) if asked(s.value) else s

            def visit_Return(self, s):
                return split(s.value, lambda x: ast.copy_location(ast.Return(x), s))

            def visit_For(self, s):
                self.generic_visit(s)
                if not asked(s.iter):
                    return s
                name = f"chosen_{s.lineno}_"
                first = split(s.iter, lambda x: ast.copy_location(ast.Assign([ast.copy_location(ast.Name(name, ast.Store()), x)], x), x))
                s.iter = ast.copy_location(ast.Name(name, ast.Load()), s.iter)
                return [first, s]
        Do().visit(self.module)
        simple = lambda x: isinstance(x, (ast.Name, ast.Attribute)) or isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in ("reversed", "range", "enumerate", "zip", "sorted", "list") and all(simple(y) or isinstance(y, ast.Constant) for y in x.args)
        for c in ast.walk(self.module):
            if isinstance(c, ast.comprehension) and asked(c.iter) and simple(c.iter.body) and simple(c.iter.orelse):
                # Nothing runs while these are read, so lists do as well.
                c.iter.body, c.iter.orelse = (ast.copy_location(ast.Call(ast.copy_location(ast.Name("list", ast.Load()), y), [y], []), y) for y in (c.iter.body, c.iter.orelse))

    def keyword_handlers(self):
        """h = getattr(self, f"on_{word}", None), then h(*args, **options): a method that asks for each name in turn."""
        for c in [c for c in self.module.body if isinstance(c, ast.ClassDef)]:
            methods = [m for m in c.body if isinstance(m, ast.FunctionDef) and m.args.args and not m.decorator_list]
            for f in methods[:]:
                me = f.args.args[0].arg
                for s in [s for s in ast.walk(f) if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name)]:
                    g, h = s.value, s.targets[0].id
                    if not (isinstance(g, ast.Call) and isinstance(g.func, ast.Name) and g.func.id == "getattr" and len(g.args) == 3 and ast.unparse(g.args[0]) == me and ast.unparse(g.args[2]) == "None"):
                        continue
                    key = g.args[1]
                    head = key.values[0].value if isinstance(key, ast.JoinedStr) and isinstance(key.values[0], ast.Constant) else key.left.value if isinstance(key, ast.BinOp) and isinstance(key.left, ast.Constant) else ""
                    calls = [n for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == h]
                    tests = [n for n in ast.walk(f) if isinstance(n, ast.Compare) and isinstance(n.left, ast.Name) and n.left.id == h and isinstance(n.ops[0], (ast.Is, ast.IsNot)) and ast.unparse(n.comparators[0]) == "None"]
                    if not isinstance(head, str) or not head or len(calls) != 1 or sum(isinstance(n, ast.Name) and n.id == h for n in ast.walk(f)) != 2 + len(tests):
                        continue
                    n = calls[0]
                    spread = [k for k in n.keywords if k.arg is None]
                    mine = [m for m in methods if m.name.startswith(head)]
                    if len(spread) != 1 or len(n.keywords) != 1 or not mine or any(isinstance(b, ast.Name) and any(isinstance(d, ast.ClassDef) and d.name == b.id for d in self.module.body) for b in c.bases) or any(isinstance(d, ast.ClassDef) and any(ast.unparse(b) == c.name for b in d.bases) for d in self.module.body):
                        continue
                    pick = f"{head}named_"
                    text = f"def {pick}(self_, name_, args_, options_):\n"
                    for m in mine:
                        text += f" if name_ == {m.name!r}:\n" + self.bound_by_hand(m)
                    c.body.append(placed(ast.parse(text + " return None").body[0], n))
                    names = [m.name for m in mine]
                    s.value = expr(f"K if K in {(*names, '')!r} else None", s, K=key) if isinstance(key, (ast.Name, ast.Constant)) else expr(f"next((k_ for k_ in [K] if k_ in {(*names, '')!r}), None)", s, K=key)
                    args = placed(ast.List(n.args, ast.Load()), n)
                    n.func = placed(ast.Attribute(ast.Name(me, ast.Load()), pick, ast.Load()), n)
                    n.args, n.keywords = [placed(ast.Name(h, ast.Load()), n), args, spread[0].value], []

    def bound_by_hand(self, m):
        """Code that calls the method m with args_ and options_, or raises the TypeError that Python would."""
        a = m.args
        ps = [p.arg for p in a.args[1:]]
        defaults = dict(zip(ps[len(ps) - len(a.defaults):], a.defaults)) if a.defaults else {}
        only = {p.arg: d for p, d in zip(a.kwonlyargs, a.kw_defaults)}
        shown = any(isinstance(h, ast.ExceptHandler) and h.name and (h.type is None or any(isinstance(k, ast.Name) and k.id in ("TypeError", "Exception", "BaseException") for k in ast.walk(h.type))) for h in ast.walk(self.module))
        wrong = "native_stop('the text of this TypeError is not supported by the experiment')" if shown else f"raise TypeError({m.name + '() got arguments that do not fit'!r})"
        out = []
        if not a.vararg:
            out.append(f"if len(args_) > {len(ps)}: {wrong}")
        if not a.kwarg:
            out.append(f"if any([k_ not in {(*ps, *only, '')!r} for k_ in options_]): {wrong}")
        for i, p in enumerate(ps):
            out.append(f"if len(args_) > {i} and {p!r} in options_: {wrong}")
            if p not in defaults:
                out.append(f"if len(args_) <= {i} and {p!r} not in options_: {wrong}")
        out += [f"if {p!r} not in options_: {wrong}" for p, d in only.items() if d is None]
        value = lambda p, d: f"(options_[{p!r}] if {p!r} in options_ else {ast.unparse(d)})" if d is not None else f"options_[{p!r}]"
        given = [f"args_[{i}] if len(args_) > {i} else {value(p, defaults.get(p))}" for i, p in enumerate(ps)]
        given += [f"*args_[{len(ps)}:]"] * bool(a.vararg) + [f"{p}={value(p, d)}" for p, d in only.items()]
        if a.kwarg:
            given.append(f"**{{k_: v_ for k_, v_ in options_.items() if k_ not in {(*ps, *only, '')!r}}}")
        out.append(f"return self_.{m.name}({', '.join(given)})")
        return "".join(f"  {x}\n" for x in out)

    def class_helpers(self):
        """A plain function in a class that only decorates the methods below it moves in front of the class."""
        for home in [self.module.body]:
            for c in [s for s in home if isinstance(s, ast.ClassDef)]:
                for f in [s for s in c.body if isinstance(s, ast.FunctionDef) and not s.decorator_list]:
                    uses = [n for n in ast.walk(c) if isinstance(n, ast.Name) and n.id == f.name]
                    within = {id(n) for g in c.body if isinstance(g, ast.FunctionDef) for d in g.decorator_list for n in ast.walk(d)}
                    if uses and all(id(n) in within for n in uses) and not any(isinstance(n, ast.Attribute) and n.attr == f.name and (not kept or isinstance(n.value, ast.Name) and n.value.id == c.name) for kept in [any(isinstance(n, ast.Attribute) and n.attr == f.name and isinstance(n.ctx, ast.Store) for n in ast.walk(self.module))] for n in ast.walk(self.module)):
                        if any(isinstance(n, ast.Name) and n.id == f.name for s in home if s is not c for n in ast.walk(s)) or any(getattr(s, "name", None) == f.name for s in home):
                            continue
                        c.body.remove(f)
                        home.insert(home.index(c), f)

    def code_objects(self):
        """code = f.__func__.__code__, and what the program asks of it."""
        for f in ast.walk(self.module):
            if not isinstance(f, ast.FunctionDef):
                continue
            named = {}
            stores = [n.id for n in ast.walk(f) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)]
            for b in ast.walk(f):
                for part in ("body", "orelse"):
                    for s in list(getattr(b, part, None) or ()) if isinstance(getattr(b, part, None), list) else ():
                        if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Attribute) and s.value.attr == "__code__" and stores.count(s.targets[0].id) == 1:
                            root = s.value.value.value if isinstance(s.value.value, ast.Attribute) and s.value.value.attr == "__func__" else s.value.value
                            if isinstance(root, ast.Name) and stores.count(root.id) <= 1:
                                named[s.targets[0].id] = s.value
                                getattr(b, part)[getattr(b, part).index(s)] = placed(ast.Pass(), s)

            class Do(ast.NodeTransformer):
                def visit_Name(self, n):
                    return placed(copy.deepcopy(named[n.id]), n) if n.id in named and isinstance(n.ctx, ast.Load) else n
            if named:
                Do().visit(f)
        for n in ast.walk(self.module):
            if isinstance(n, ast.Attribute) and n.attr in ("__code__", "__defaults__") and isinstance(n.value, ast.Attribute) and n.value.attr == "__func__":
                n.value = n.value.value
        for n in ast.walk(self.module):
            if isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitAnd) and isinstance(x := n.left, ast.Attribute) and x.attr == "co_flags" and (isinstance(n.right, ast.Constant) and n.right.value == 4 or self.full(n.right) == "inspect.CO_VARARGS"):
                n.__class__, n._fields, n.value, n.attr, n.ctx = ast.Attribute, ast.Attribute._fields, x.value, "co_star_", ast.Load()  # whether it has *args
        for n in ast.walk(self.module):
            if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Attribute) and n.value.attr == "co_varnames" and isinstance(n.slice, ast.Slice) and n.slice.step is None and n.slice.upper is not None and ast.unparse(n.slice.upper) == ast.unparse(n.value.value) + ".co_argcount":
                n.value.attr, n.slice.upper = "co_varnames_", None  # the parameters alone
                if n.slice.lower is None:
                    n.slice.lower = placed(ast.Constant(0), n)
            if isinstance(n, ast.Call) and ast.unparse(n.func) == "len" and len(n.args) == 1 and isinstance(x := n.args[0], ast.BoolOp) and isinstance(x.op, ast.Or) and len(x.values) == 2 and isinstance(x.values[0], ast.Attribute) and x.values[0].attr == "__defaults__" and ast.unparse(x.values[1]) in ("()", "[]"):
                a = ast.copy_location(ast.Attribute(x.values[0].value, "__defaults_count_", ast.Load()), n)
                n.__class__, n._fields, n.value, n.attr, n.ctx = ast.Attribute, ast.Attribute._fields, a.value, a.attr, a.ctx

    def written_tables(self):
        """{n: getattr(Class, n) for n in ("a", "b")} is written out, since each attribute has a type of its own."""
        for n in ast.walk(self.module):
            for name, x in list(ast.iter_fields(n)):
                for i, d in enumerate(x) if isinstance(x, list) else [(None, x)]:
                    if not isinstance(d, ast.DictComp) or len(d.generators) != 1 or d.generators[0].ifs:
                        continue
                    c = d.generators[0]
                    if not (isinstance(c.target, ast.Name) and isinstance(c.iter, (ast.Tuple, ast.List)) and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in c.iter.elts)):
                        continue
                    if not any(isinstance(y, ast.Call) and isinstance(y.func, ast.Name) and y.func.id == "getattr" and len(y.args) == 2 and ast.unparse(y.args[1]) == c.target.id for y in ast.walk(d.value)):
                        continue

                    class Put(ast.NodeTransformer):
                        def visit_Name(self, m):
                            return ast.copy_location(ast.Constant(self.v), m) if m.id == c.target.id else m

                        def visit_Call(self, m):
                            self.generic_visit(m)
                            if isinstance(m.func, ast.Name) and m.func.id == "getattr" and len(m.args) == 2 and isinstance(k := m.args[1], ast.Constant) and str(k.value).isidentifier():
                                return ast.copy_location(ast.Attribute(m.args[0], k.value, ast.Load()), m)
                            return m
                    put, keys, values = Put(), [], []
                    for e in c.iter.elts:
                        put.v = e.value
                        keys.append(put.visit(copy.deepcopy(d.key)))
                        values.append(put.visit(copy.deepcopy(d.value)))
                    new = ast.copy_location(ast.Dict(keys, values), d)
                    if i is None:
                        setattr(n, name, new)
                    else:
                        x[i] = new

    def group_heads(self):
        """for key, group in groupby(...): next(group). The groups are lists here, so give the loop an iterator."""
        def loops(target, it):
            if isinstance(it, ast.Call) and self.full(it.func) == "itertools.groupby" and isinstance(target, ast.Tuple) and len(target.elts) == 2 and isinstance(target.elts[1], ast.Name):
                return target.elts[1].id
        is_next = lambda x, g: isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "next" and x.args and isinstance(x.args[0], ast.Name) and x.args[0].id == g
        for n in ast.walk(self.module):
            if isinstance(n, ast.For) and (g := loops(n.target, n.iter)) and any(is_next(x, g) for s in n.body for x in ast.walk(s)):
                n.body.insert(0, ast.fix_missing_locations(ast.copy_location(ast.parse(f"{g} = iter({g}_)").body[0], n.body[0])))
                n.target.elts[1].id = g + "_"
            elif isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                for i, c in enumerate(n.generators):
                    g = loops(c.target, c.iter)
                    if g and any(is_next(x, g) for x in ast.walk(n)):
                        if sum(isinstance(x, ast.Name) and x.id == g for x in ast.walk(n)) == 2:  # used once
                            for x in ast.walk(n):
                                if is_next(x, g):
                                    x.args[0] = ast.copy_location(ast.Call(ast.copy_location(ast.Name("iter", ast.Load()), x), [x.args[0]], []), x)
                        else:
                            c.target.elts[1].id = g + "_"
                            one = ast.fix_missing_locations(ast.copy_location(ast.parse(f"[iter({g}_)]", mode="eval").body, c.iter))
                            n.generators.insert(i + 1, ast.comprehension(ast.copy_location(ast.Name(g, ast.Store()), c.iter), one, c.ifs, 0))
                            c.ifs = []
                        break

    def field_defaults(self):
        """field(default_factory=lambda: ...) gets a function with a name, unless it makes something simple."""
        body = []
        for s in self.module.body:
            row = isinstance(s, ast.ClassDef) and any(self.full(b) in ("typing.NamedTuple", "NamedTuple") for b in s.bases)
            for f in s.body if isinstance(s, ast.ClassDef) else ():
                if row and isinstance(f, ast.AnnAssign) and f.value is not None and any(isinstance(n, ast.Call) for n in ast.walk(f.value)):
                    # The default value of a named tuple is computed once.
                    name = f"default{len(body)}_{f.target.id}_"
                    body.append(ast.copy_location(ast.Assign([ast.copy_location(ast.Name(name, ast.Store()), f)], f.value), f))
                    f.value = ast.copy_location(ast.Name(name, ast.Load()), f)
                if not (isinstance(f, ast.AnnAssign) and isinstance(f.value, ast.Call) and self.full(f.value.func) in ("dataclasses.field", "field")):
                    continue
                for k in f.value.keywords:
                    if k.arg == "default_factory" and self.full(k.value) in ("bytearray", "bytes"):
                        k.value = placed(ast.parse(f"lambda: {k.value.id}()", mode="eval").body, k.value)
                    if k.arg == "default_factory" and isinstance(k.value, ast.Lambda):
                        simple = (ast.Constant, ast.List, ast.Dict, ast.Set, ast.Tuple, ast.expr_context, ast.UnaryOp, ast.unaryop, ast.BinOp, ast.operator)
                        if not all(isinstance(n, simple) for n in ast.walk(k.value.body)):
                            name = f"factory{len(body)}_{f.target.id}_"
                            body += [placed(x, k.value) for x in ast.parse(f"def {name}(): return 0").body]
                            body[-1].body[0].value = k.value.body
                            k.value = placed(ast.Name(name, ast.Load()), k.value)
            body.append(s)
        self.module.body = body

    def unsent(self):
        """Without send(), the value of a yield is None."""
        if any(isinstance(n, ast.Attribute) and n.attr in ("send", "throw") for n in ast.walk(self.module)):
            return
        for home in ast.walk(self.module):
            for name in ("body", "orelse", "finalbody"):
                body = getattr(home, name, None)
                if isinstance(body, list) and any(isinstance(s, (ast.Assign, ast.AnnAssign)) and isinstance(s.value, ast.Yield) for s in body):
                    new = []
                    for s in body:
                        if isinstance(s, (ast.Assign, ast.AnnAssign)) and isinstance(s.value, ast.Yield):
                            new.append(ast.copy_location(ast.Expr(s.value), s))
                            s.value = ast.copy_location(ast.Constant(None), s)
                        new.append(s)
                    setattr(home, name, new)

    def local_decorators(self):
        """@bus.on("x") above a function inside another function: the call is written out."""
        defs = {}
        for g in ast.walk(self.module):
            if isinstance(g, ast.FunctionDef):
                defs.setdefault(g.name, []).append(g)

        def same(g, call):
            """Whether what decorates with g gives the function back unchanged."""
            if call:
                inner = [s for s in g.body if isinstance(s, ast.FunctionDef)]
                if len(inner) != 1 or not isinstance(g.body[-1], ast.Return) or ast.unparse(g.body[-1].value or g) != inner[0].name:
                    return False
                g, skip = inner[0], 0
            else:
                skip = 1
            ps, back = g.args.args[skip:], [n for n in ast.walk(g) if isinstance(n, ast.Return)]
            return len(ps) == 1 and back and all(isinstance(r.value, ast.Name) and r.value.id == ps[0].arg for r in back) and not any(isinstance(n, ast.Name) and n.id == ps[0].arg and not isinstance(n.ctx, ast.Load) for n in ast.walk(g))
        for home in [n for n in ast.walk(self.module) if isinstance(n, ast.FunctionDef)] + [self.module]:
            for at_ in [n for n in ast.walk(home) if isinstance(getattr(n, "body", None), list) and not isinstance(n, ast.ClassDef)]:
                for f in list(at_.body):
                    if not isinstance(f, ast.FunctionDef) or len(f.decorator_list) != 1:
                        continue
                    d = f.decorator_list[0]
                    m, call = (d.func, True) if isinstance(d, ast.Call) else (d, False)
                    if not isinstance(m, ast.Attribute) or self.full(m) or m.attr not in defs:
                        continue
                    used = any(isinstance(n, ast.Name) and n.id == f.name for n in ast.walk(home))
                    f.decorator_list = []
                    i = at_.body.index(f) + 1
                    if not used or all(same(g, call) for g in defs[m.attr]):
                        at_.body.insert(i, ast.copy_location(ast.Expr(expr("D(F)", f, D=d, F=ast.copy_location(ast.Name(f.name, ast.Load()), f))), f))
                    else:
                        new, f.name = f.name, f.name + "_plain_"
                        at_.body.insert(i, ast.copy_location(ast.Assign([ast.copy_location(ast.Name(new, ast.Store()), f)], expr("D(F)", f, D=d, F=ast.copy_location(ast.Name(f.name, ast.Load()), f))), f))

    def init_vars(self):
        """A dataclass field of type InitVar is kept as a field that nothing shows, and __post_init__ reads it."""
        for c in ast.walk(self.module):
            if isinstance(c, ast.ClassDef) and any("InitVar" in ast.unparse(s.annotation) for s in c.body if isinstance(s, ast.AnnAssign)):
                mine = [s for s in c.body if isinstance(s, ast.AnnAssign) and "InitVar" in ast.unparse(s.annotation)]
                c.init_vars = [s.target.id for s in mine]
                for s in mine:
                    if isinstance(s.annotation, ast.Subscript):
                        s.annotation = s.annotation.slice
                    old = {"default": s.value} if s.value is not None else {}
                    if isinstance(s.value, ast.Call):
                        raise Refused(s.lineno, "this InitVar is not supported yet")
                    self.mods["dataclasses_init_"] = "dataclasses"
                    s.value = expr("dataclasses_init_.field(repr=False, compare=False)", s)
                    s.value.keywords += [ast.keyword(k, v) for k, v in old.items()]
                for f in c.body:
                    if isinstance(f, ast.FunctionDef) and f.name == "__post_init__":
                        me = f.args.args[0].arg
                        ps, f.args.args, f.args.defaults = f.args.args[1:], f.args.args[:1], []
                        if len(ps) != len(mine):
                            raise Refused(f.lineno, "this __post_init__ is not supported yet")
                        f.body[:0] = [placed(ast.parse(f"{p.arg} = {me}.{v}").body[0], f) for p, v in zip(ps, c.init_vars)]
                self.module.body.insert(0, placed(ast.parse("import dataclasses as dataclasses_init_").body[0], c))
                if any(isinstance(n, (ast.Name, ast.Attribute)) and self.full(n) in ("dataclasses.replace", "dataclasses.fields") for n in ast.walk(self.module)):
                    raise Refused(c.lineno, "replace() and fields() with InitVar are not supported yet")

    def tees(self):
        """a, b = tee(xs): each name is a generator that takes from what the other has already read."""
        found = 0
        for home in list(ast.walk(self.module)):
            for part in ("body", "orelse", "finalbody"):
                body = getattr(home, part, None)
                for s in list(body) if isinstance(body, list) else ():
                    if not (isinstance(s, ast.Assign) and isinstance(s.value, ast.Call) and self.full(s.value.func) == "itertools.tee" and isinstance(s.targets[0], ast.Tuple) and len(s.targets) == 1):
                        continue
                    names, call = s.targets[0].elts, s.value
                    if not all(isinstance(n, ast.Name) for n in names) or len(names) != 2 or len(call.args) > 1 and ast.unparse(call.args[1]) != "2":
                        continue
                    found += 1
                    k, i = f"tee{found}_", body.index(s)
                    text = f"{k} = iter(X)\n{k}p = deque_()\n{k}q = deque_()\nA = tee_({k}, {k}p, {k}q)\nB = tee_({k}, {k}q, {k}p)"
                    new = [placed(x, s) for x in ast.parse(text).body]
                    new[0].value.args[0] = call.args[0]
                    for x, n in zip(new[3:], names):
                        x.targets[0].id = n.id
                    body[i:i + 1] = new
        if found:
            at = next((i for i, s in enumerate(self.module.body) if not isinstance(s, ast.Expr) and not (isinstance(s, ast.ImportFrom) and s.module == "__future__")), 0)
            self.module.body[at:at] = [placed(s, self.module.body[at]) for s in ast.parse(TEE).body]

    def guarded(self):
        """A class whose __setattr__ only refuses: assignments to its attributes call it, and object.__setattr__ sets them."""
        classes = [c for c in ast.walk(self.module) if isinstance(c, ast.ClassDef)]
        for c in classes:
            for n in ast.walk(c):
                if isinstance(n, ast.Call) and ast.unparse(n.func) == "super().__setattr__" and len(n.args) == 2 and not any(ast.unparse(b) != "object" for b in c.bases):
                    n.func = expr("object.__setattr__", n)
                    n.args.insert(0, ast.copy_location(ast.Name("self", ast.Load()), n))
        own = {}
        for c in classes:
            names = {s.target.id for s in c.body if isinstance(s, ast.AnnAssign)}
            for f in c.body:
                if isinstance(f, ast.FunctionDef) and f.args.args:
                    me = f.args.args[0].arg
                    for n in ast.walk(f):
                        if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and isinstance(n.value, ast.Name) and n.value.id == me:
                            names.add(n.attr)
                        if isinstance(n, ast.Call) and ast.unparse(n.func) in ("object.__setattr__", "super().__setattr__") and len(n.args) in (2, 3) and isinstance(n.args[-2], ast.Constant):
                            names.add(n.args[-2].value)
            own[c.name] = names
        for c in classes:
            f = next((s for s in c.body if isinstance(s, ast.FunctionDef) and s.name == "__setattr__"), None)
            if f and f.args.vararg and len(f.args.args) == 1:  # def __setattr__(self, *a)
                rest, f.args.vararg = f.args.vararg.arg, None
                f.args.args += [ast.copy_location(ast.arg(x), f) for x in ("name_", "value_")]
                if any(isinstance(n, ast.Name) and n.id == rest for n in ast.walk(f)):
                    f.body.insert(0, ast.copy_location(ast.Assign([ast.copy_location(ast.Name(rest, ast.Store()), f)], expr("(name_, value_)", f)), f))
                f.args.kwarg = None
            if f is None or any(isinstance(n, ast.Attribute) and n.attr in ("__setattr__", "__dict__") for n in ast.walk(f)) or len(f.args.args) != 3 or c.bases and any(ast.unparse(b) != "object" for b in c.bases):
                continue
            mine = {id(n) for n in ast.walk(c)}
            others = set().union(*(own[d.name] for d in classes if d is not c))
            f.name = "setattr_"

            class Do(ast.NodeTransformer):
                def visit_Assign(self, s):
                    t = s.targets[0]
                    if len(s.targets) == 1 and isinstance(t, ast.Attribute):
                        inside = isinstance(t.value, ast.Name) and t.value.id == "self" and id(s) in mine
                        if t.attr in own[c.name] and (inside or id(s) not in mine):
                            if not inside and t.attr in others:
                                raise Refused(s.lineno, "setting an attribute of one of several classes, one with __setattr__, is not supported yet")
                            return ast.copy_location(ast.Expr(expr(f"X.setattr_({t.attr!r}, V)", s, X=t.value, V=s.value)), s)
                    return s

                def visit_AugAssign(self, s):
                    t = s.target
                    if isinstance(t, ast.Attribute) and t.attr in own[c.name] and (id(s) in mine or t.attr not in others):
                        raise Refused(s.lineno, "changing an attribute of a class with __setattr__ is not supported yet")
                    return s
            Do().visit(self.module)

    def star_texts(self):
        """f(*"ab") is f("a", "b")."""
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "fromkeys" and self.full(n.func.value) == "collections.OrderedDict" and n.args:
                n.args, n.func = [ast.copy_location(ast.Call(expr("dict.fromkeys", n), n.args, n.keywords), n)], n.func.value
                n.keywords = []
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and self.full(n.func) == "print" and any(isinstance(a, ast.Starred) for a in n.args) and any(k.arg == "file" and self.full(k.value) != "sys.stdout" for k in n.keywords):
                # print(*x, file=f) as one text.
                sep = next((k.value for k in n.keywords if k.arg == "sep"), ast.copy_location(ast.Constant(" "), n))
                n.args = [expr("S.join([str(x_) for x_ in L])", n, S=sep, L=ast.copy_location(ast.List(n.args, ast.Load()), n))]
                n.keywords = [k for k in n.keywords if k.arg != "sep"]
        text = lambda x: isinstance(x, ast.Starred) and isinstance(x.value, ast.Constant) and isinstance(x.value.value, str) and len(x.value.value) < 200
        for n in ast.walk(self.module):
            for name in ("args", "elts"):
                xs = getattr(n, name, None)
                if isinstance(xs, list) and any(text(x) for x in xs):
                    setattr(n, name, [y for x in xs for y in ([ast.copy_location(ast.Constant(c), x) for c in x.value.value] if text(x) else [x])])

    def held_functions(self):
        """json.dumps, statistics.median and other library functions that are kept or passed on become lambdas."""
        this = self
        mods = {"json", "textwrap", "statistics", "html", "shlex", "unicodedata", "os.path", "keyword", "copy", "posixpath"}
        busy = {id(n.func) for n in ast.walk(self.module) if isinstance(n, ast.Call)}

        def lam(n):
            whole = this.full(n) or ""
            mod, _, name = whole.rpartition(".")
            f = getattr(importlib.import_module(mod), name, None) if mod in mods else None
            if id(n) in busy or not isinstance(n.ctx, ast.Load) or not callable(f) or isinstance(f, type) or whole in ("copy.copy", "copy.deepcopy"):
                return n
            need = sum(p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) for p in inspect.signature(f).parameters.values()) if f.__name__ != "join" else 0
            if not 1 <= need <= 2:
                return n
            ps = ["a_", "b_"][:need]
            return expr(f"lambda {', '.join(ps)}: F({', '.join(ps)})", n, F=n)

        class Do(ast.NodeTransformer):
            def visit_Attribute(self, n):
                self.generic_visit(n)
                return lam(n)

            def visit_Name(self, n):
                return lam(n)
        for s in self.module.body:
            Do().visit(s)

    def held_slices(self):
        """slice(1, 3) that is kept in a variable is an object; x[it] looks into it."""
        if "slice" in self.stored or any(isinstance(n, ast.Name) and n.id == "slice" and id(n) not in {id(c.func) for c in ast.walk(self.module) if isinstance(c, ast.Call)} for n in ast.walk(self.module)):
            return
        this = self
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "slice" and len(n.args) == 1 and isinstance(n.args[0], ast.Starred) and not n.keywords:
                n.func, n.args = placed(ast.Name("span_slice_", ast.Load()), n), [n.args[0].value]
                this.add("def span_slice_(p):\n if len(p) != 2: native_stop('slice(*x) with other than two values is not supported by the experiment')\n return slice_(p[0], p[1], None)\n", n)

        class Do(ast.NodeTransformer):
            def visit_Subscript(self, n):
                self.generic_visit(n)
                s = n.slice
                if isinstance(s, ast.Call) and isinstance(s.func, ast.Name) and s.func.id == "span_slice_" and isinstance(n.ctx, ast.Load):
                    this.add("def span_of_(x, p):\n if len(p) != 2: native_stop('slice(*x) with other than two values is not supported by the experiment')\n return x[p[0]:p[1]]\n", n)
                    return placed(ast.Call(ast.Name("span_of_", ast.Load()), [n.value, s.args[0]], []), n)
                if isinstance(s, ast.Call) and isinstance(s.func, ast.Name) and s.func.id == "slice_":
                    n.slice = placed(ast.Slice(*(None if isinstance(a, ast.Constant) and a.value is None else a for a in s.args)), s)
                return n

            def visit_Call(self, n):
                self.generic_visit(n)
                if not (isinstance(n.func, ast.Name) and n.func.id == "slice" and 1 <= len(n.args) <= 3) or n.keywords or any(isinstance(a, ast.Starred) for a in n.args):
                    return n
                none = lambda: placed(ast.Constant(None), n)
                a = [none(), *n.args, none()] if len(n.args) == 1 else [*n.args, none()][:3]
                return placed(ast.Call(ast.Name("slice_", ast.Load()), a, []), n)
        Do().visit(self.module)
        first = next((n for n in ast.walk(self.module) if isinstance(n, ast.Name) and n.id in ("slice_", "span_slice_")), None)
        if first is not None:
            this.add(SLICE, first)

    def def_or_value(self):
        """if c: f = g, else: def f(x): …; the function gets a name of its own, which f is bound to."""
        count = 0
        for g in ast.walk(self.module):
            if not isinstance(g, (ast.Module, ast.FunctionDef)):
                continue
            own, todo = [], list(g.body)
            while todo:
                s = todo.pop()
                own.append(s)
                if not isinstance(s, (ast.FunctionDef, ast.ClassDef, ast.Lambda)):
                    todo += ast.iter_child_nodes(s)
            bound = {n.id for n in own if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
            if not any(isinstance(d, ast.FunctionDef) and d.name in bound for d in own):
                continue
            for h in [g, *own]:
                for part in ("body", "orelse", "finalbody"):
                    b = getattr(h, part, None)
                    if isinstance(b, list) and (h is g or not isinstance(h, (ast.FunctionDef, ast.ClassDef, ast.Lambda))):
                        for i in range(len(b) - 1, -1, -1):
                            d = b[i]
                            if isinstance(d, ast.FunctionDef) and d.name in bound and not d.decorator_list:
                                count += 1
                                old, d.name = d.name, f"{d.name}_def{count}_"
                                b.insert(i + 1, placed(ast.parse(f"{old} = {d.name}").body[0], d))

    def flag_choices(self):
        """re.match(p, s, re.S | (re.I if c else 0)), also with a name for the flags, is one call or the other."""
        flagged = {"compile": 1, "match": 2, "search": 2, "fullmatch": 2, "findall": 2, "finditer": 2, "split": 3, "sub": 4, "subn": 4}
        is_re = lambda n: isinstance(n, ast.Call) and (self.full(n.func) or "").startswith("re.") and self.full(n.func)[3:] in flagged

        def where(n):
            """The place of the flags of a call: a keyword, or a position in its arguments."""
            k, i = next((k for k in n.keywords if k.arg == "flags"), None), flagged[self.full(n.func)[3:]]
            return (k, "value") if k else (n.args, i) if len(n.args) > i else None
        get = lambda w: getattr(*w) if isinstance(w[1], str) else w[0][w[1]]
        put = lambda w, v: setattr(*w, v) if isinstance(w[1], str) else w[0].__setitem__(w[1], v)
        for g in [g for g in ast.walk(self.module) if isinstance(g, ast.FunctionDef)]:
            uses = [w for n in ast.walk(g) if is_re(n) and (w := where(n)) and isinstance(get(w), ast.Name)]
            for v in {get(w).id for w in uses}:
                names = [n for n in ast.walk(g) if isinstance(n, ast.Name) and n.id == v]
                for i, s in enumerate(g.body):
                    if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and s.targets[0].id == v:
                        value, k = s.value, i + 1
                        while k < len(g.body) and isinstance(x := g.body[k], ast.If) and not x.orelse and len(x.body) == 1 and isinstance(a := x.body[0], ast.AugAssign) and isinstance(a.op, ast.BitOr) and isinstance(a.target, ast.Name) and a.target.id == v:
                            value, k = expr("V | (F if C else 0)", s, V=value, F=a.value, C=x.test), k + 1  # if c: flags |= re.I
                        mine = [n for n in ast.walk(value) if isinstance(n, ast.Name)]
                        if len(names) != sum(get(w).id == v for w in uses) + k - i or not any(isinstance(n, ast.IfExp) for n in ast.walk(value)) or not all(isinstance(n, (ast.Name, ast.Attribute, ast.BinOp, ast.BitOr, ast.IfExp, ast.Constant, ast.Load, ast.UnaryOp, ast.Not, ast.Compare, ast.cmpop)) for n in ast.walk(value)) \
                                or any(isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) and n.id in {m.id for m in mine} for n in ast.walk(g)):
                            break
                        g.body[i:k] = [placed(ast.Pass(), s)]
                        for w in uses:
                            if get(w).id == v:
                                put(w, copy.deepcopy(value))
                        break
        me = self

        class Split(ast.NodeTransformer):
            def visit_Call(this, n):
                this.generic_visit(n)
                w = where(n) if is_re(n) else None
                if w is None or not any(isinstance(x, ast.IfExp) for x in ast.walk(get(w))):
                    return n

                def picked(yes):
                    new, done = copy.deepcopy(n), []

                    class One(ast.NodeTransformer):
                        def visit_IfExp(self, x):
                            if done:
                                return self.generic_visit(x)
                            done.append(x.test)
                            return x.body if yes else x.orelse
                    v = where(new)
                    put(v, One().visit(get(v)))
                    return done[0], this.visit(new)
                (test, yes), (_, no) = picked(True), picked(False)
                return ast.copy_location(ast.IfExp(test, yes, no), n)
        if any(is_re(n) for n in ast.walk(self.module)):
            Split().visit(self.module)

    def streams(self):
        """for s in (sys.stdin, sys.stdout): s.reconfigure(…) is written out for each of them."""
        this = self

        class Put(ast.NodeTransformer):
            def __init__(self, name, value):
                self.name, self.value = name, value

            def visit_Name(self, n):
                return placed(copy.deepcopy(self.value), n) if n.id == self.name else n

        class Do(ast.NodeTransformer):
            def scope(self, f):
                self.generic_visit(f)
                # r = getattr(sys.stdin, "reconfigure", None), where r is only called or compared later in the same block
                for b in [x for s in ast.walk(f) for x in (getattr(s, "body", None), getattr(s, "orelse", None), getattr(s, "finalbody", None)) if isinstance(x, list)]:
                    for i, s in enumerate(b):
                        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Call) and isinstance(s.value.func, ast.Name) and s.value.func.id == "getattr" and "getattr" not in this.stored and len(s.value.args) > 1 and isinstance(s.value.args[1], ast.Constant) and s.value.args[1].value == "reconfigure" and isinstance(s.value.args[0], (ast.Name, ast.Attribute)):
                            v, rest = s.targets[0].id, [n for x in b[i + 1:] for n in ast.walk(x)]
                            uses = lambda ns: sum(isinstance(n, ast.Name) and n.id == v for n in ns)
                            if uses(ast.walk(f)) == uses(rest) + 1 and not any(isinstance(n, ast.Name) and n.id == v and not isinstance(n.ctx, ast.Load) for n in rest):
                                b[i:] = [placed(ast.Pass(), s), *(Put(v, s.value).visit(x) for x in b[i + 1:])]
                                break
                named = lambda s: all(isinstance(x, ast.Constant) and x.value in ("stdin", "stdout", "stderr") for x in s.iter.elts) and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "getattr" and len(n.args) > 1 and isinstance(n.args[1], ast.Name) and n.args[1].id == s.target.id for b in s.body for n in ast.walk(b))
                loops = [s for s in ast.walk(f) if isinstance(s, ast.For) and isinstance(s.target, ast.Name) and isinstance(s.iter, (ast.Tuple, ast.List)) and s.iter.elts and (all(this.full(x) in ("sys.stdin", "sys.stdout", "sys.stderr") for x in s.iter.elts) or named(s)) and not s.orelse]
                for s in loops:
                    v, inner = s.target.id, [n for b in s.body for n in ast.walk(b)]
                    uses = lambda ns: sum(isinstance(n, ast.Name) and n.id == v for n in ns)
                    if any(isinstance(n, (ast.Break, ast.Continue, ast.Global, ast.Nonlocal)) for n in inner) or any(isinstance(n, ast.Name) and n.id == v and not isinstance(n.ctx, ast.Load) for n in inner) or uses(ast.walk(f)) != uses(inner) + 1:
                        continue
                    body = [Put(v, x).visit(copy.deepcopy(b)) for x in s.iter.elts for b in s.body]
                    s.__class__, s._fields, s.test, s.body, s.orelse = ast.If, ast.If._fields, placed(ast.Constant(True), s), body, []
                return f
            visit_FunctionDef = visit_Module = scope

        class Known(ast.NodeTransformer):
            """hasattr and getattr on the three streams, whose attributes are known."""
            def visit_Call(self, n):
                self.generic_visit(n)
                f = n.func.id if isinstance(n.func, ast.Name) and n.func.id not in this.stored else ""
                if f in ("hasattr", "getattr") and len(n.args) > 1 and isinstance(n.args[1], ast.Constant) and isinstance(k := n.args[1].value, str):
                    if f == "getattr" and isinstance(n.args[0], ast.Name) and this.mods.get(n.args[0].id) == "sys" and k in ("stdin", "stdout", "stderr"):
                        return placed(ast.Attribute(n.args[0], k, ast.Load()), n)
                    if this.full(n.args[0]) in ("sys.stdin", "sys.stdout", "sys.stderr") and k in ("reconfigure", "buffer", "read", "write", "flush"):
                        return placed(ast.Constant(True) if f == "hasattr" else ast.Attribute(n.args[0], k, ast.Load()), n)
                return placed(ast.Constant(True), n) if f == "callable" and len(n.args) == 1 and self.method(n.args[0]) else n

            def method(self, n):
                return isinstance(n, ast.Attribute) and n.attr == "reconfigure" and this.full(n.value) in ("sys.stdin", "sys.stdout", "sys.stderr")

            def visit_Compare(self, n):
                self.generic_visit(n)
                if self.method(n.left) and len(n.ops) == 1 and isinstance(n.ops[0], (ast.Is, ast.IsNot)) and isinstance(n.comparators[0], ast.Constant) and n.comparators[0].value is None:
                    return placed(ast.Constant(isinstance(n.ops[0], ast.IsNot)), n)
                return n

            def visit_If(self, n):
                self.generic_visit(n)
                if self.method(n.test):
                    n.test = placed(ast.Constant(True), n)
                return n
        Do().visit(self.module)
        Known().visit(self.module)

    # ----- classes inside classes -----
    def nested(self):
        """A class written inside a class moves in front of it."""
        body, names = [], [c.name for c in ast.walk(self.module) if isinstance(c, ast.ClassDef)]
        for s in self.module.body:
            inner = [c for c in s.body if isinstance(c, ast.ClassDef)] if isinstance(s, ast.ClassDef) else []
            for c in inner:
                other = [n for n in ast.walk(self.module) if isinstance(n, (ast.Name, ast.arg, ast.FunctionDef)) and c.name in (getattr(n, "id", None), getattr(n, "arg", None), getattr(n, "name", None))]
                inside = {id(n) for x in s.body if not isinstance(x, ast.FunctionDef) for n in ast.walk(x)}
                if names.count(c.name) > 1 or any(id(n) not in inside for n in other) or any(isinstance(n, ast.Attribute) and n.attr == c.name and not isinstance(n.ctx, ast.Load) for n in ast.walk(self.module)):
                    raise Refused(c.lineno, "a class inside a class with a name that is used elsewhere is not supported yet")
                if c.decorator_list and "__repr__" not in {f.name for f in c.body if isinstance(f, ast.FunctionDef)}:
                    c.shown = f"{s.name}.{c.name}"
                s.body.remove(c)
                body.append(c)
            if inner:
                s.body = s.body or [placed(ast.Pass(), s)]
                those = {c.name for c in inner}

                class Do(ast.NodeTransformer):
                    def visit_Attribute(self, n):
                        self.generic_visit(n)
                        return ast.copy_location(ast.Name(n.attr, ast.Load()), n) if n.attr in those else n
                Do().visit(self.module)
            body.append(s)
        self.module.body = body

    def unused_types(self):
        """Value = date | int, where the name is only used in annotations."""
        notes = {id(n) for x in ast.walk(self.module) for a in (getattr(x, "annotation", None), getattr(x, "returns", None)) if isinstance(a, ast.AST) for n in ast.walk(a)}
        while True:
            uses = {n.id for n in ast.walk(self.module) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and id(n) not in notes}
            gone = [s for s in self.module.body if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and s.targets[0].id not in uses and isinstance(s.value, (ast.BinOp, ast.Subscript))
                    and all(isinstance(n, (ast.Name, ast.Attribute, ast.Subscript, ast.Constant, ast.Tuple, ast.List, ast.expr_context, ast.BitOr)) or isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr) for n in ast.walk(s.value))
                    and all(n.id in self.froms or n.id in self.mods or n.id in dir(builtins) or n.id[0].isupper() for n in ast.walk(s.value) if isinstance(n, ast.Name))]
            if not gone:
                return
            self.module.body = [s for s in self.module.body if s not in gone]

    def class_keywords(self):
        """class Fifo(Pool, method="fifo"), where __init_subclass__ says cls.method = method: Fifo gets method = "fifo" in its body."""
        classes = {c.name: c for c in self.module.body if isinstance(c, ast.ClassDef)}
        for c in classes.values():
            f = next((f for f in c.body if isinstance(f, ast.FunctionDef) and f.name == "__init_subclass__"), None)
            if f is None or not f.args.args:
                continue
            below, more = [], [c.name]
            while more:
                name = more.pop()
                new = [d for d in classes.values() if any(ast.unparse(b) == name for b in d.bases) and d not in below]
                below += new
                more += [d.name for d in new]
            ps = f.args.args[1:]
            low = {**dict(zip([p.arg for p in ps[len(ps) - len(f.args.defaults):]], f.args.defaults)), **{p.arg: d for p, d in zip(f.args.kwonlyargs, f.args.kw_defaults) if d is not None}}
            if any(any(isinstance(m, ast.FunctionDef) and m.name == "__init_subclass__" for m in d.body) for d in below):
                continue
            for s in f.body[:]:
                t = s.targets[0] if isinstance(s, ast.Assign) and len(s.targets) == 1 else None
                if not (isinstance(t, ast.Attribute) and ast.unparse(t.value) == f.args.args[0].arg and isinstance(s.value, ast.Name) and s.value.id in {p.arg for p in [*ps, *f.args.kwonlyargs]}):
                    continue
                if any(isinstance(n, ast.Name) and n.id == s.value.id and not isinstance(n.ctx, ast.Load) for n in ast.walk(f)):
                    continue
                values = [next((k.value for k in d.keywords if k.arg == s.value.id), low.get(s.value.id)) for d in below]
                if not below or not all(isinstance(v, ast.Constant) for v in values) or any(isinstance(x, (ast.Assign, ast.AnnAssign)) and t.attr in ast.unparse(x).split("=")[0].split(":")[0] for d in below for x in d.body):
                    continue
                for d, v in zip(below, values):
                    d.body.insert(0, ast.copy_location(ast.Assign([ast.copy_location(ast.Name(t.attr, ast.Store()), d)], copy.deepcopy(v)), d))
                f.body.remove(s)
            f.body = f.body or [ast.copy_location(ast.Pass(), f)]

    def by_class(self):
        """For cls.size and cls.make(x), where cls is a variable that holds a class: a function that asks which class it is."""
        classes = {c.name: c for c in self.module.body if isinstance(c, ast.ClassDef)}
        notes = {id(n) for x in ast.walk(self.module) for a in (getattr(x, "annotation", None), getattr(x, "returns", None), *getattr(x, "bases", ())) if isinstance(a, ast.AST) for n in ast.walk(a)}
        taken = {id(n.func) for n in ast.walk(self.module) if isinstance(n, ast.Call)} | {id(n.value) for n in ast.walk(self.module) if isinstance(n, ast.Attribute)} | {id(x) for n in ast.walk(self.module) if isinstance(n, ast.Call) and self.full(n.func) in ("isinstance", "issubclass") for a in n.args[1:] for x in ast.walk(a)} | {id(h.type) for h in ast.walk(self.module) if isinstance(h, ast.ExceptHandler)} | {id(x) for n in ast.walk(self.module) if isinstance(n, ast.MatchClass) for x in ast.walk(n.cls)}
        hooks = [c for c in classes.values() if any(isinstance(f, ast.FunctionDef) and f.name == "__init_subclass__" for f in c.body)]
        if not hooks and not any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in classes and id(n) not in notes | taken for n in ast.walk(self.module)) and not any(c.decorator_list and ast.unparse(c.decorator_list[0]).split("(")[0].split(".")[-1] != "dataclass" for c in classes.values()):
            return
        fields, methods = {}, {}

        def look(c, name, deep=0):
            """Whether class c has a plain attribute or a static or class method of this name, its own or inherited."""
            for s in c.body:
                if isinstance(s, ast.FunctionDef) and s.name == name:
                    if [ast.unparse(d) for d in s.decorator_list] not in (["staticmethod"], ["classmethod"]) or s.args.vararg or s.args.kwonlyargs or s.args.kwarg:
                        return None
                    return s
                if isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in s.targets) or isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name) and s.target.id == name and s.value is not None:
                    return s
            for b in c.bases:
                if ast.unparse(b) in classes and deep < 9 and (r := look(classes[ast.unparse(b)], name, deep + 1)):
                    return r
            return None
        for n in ast.walk(self.module):
            if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load) and not n.attr.startswith("__") and not (isinstance(n.value, ast.Name) and (n.value.id in classes or n.value.id == "self" or n.value.id in self.mods)):
                own = [c for c in classes if look(classes[c], n.attr)]
                if own and not any(ast.unparse(b).split(".")[-1] in ("Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "NamedTuple") for c in own for b in classes[c].bases):
                    s = look(classes[own[0]], n.attr)
                    kinds = {type(look(classes[c], n.attr)).__name__ == "FunctionDef" for c in own}
                    if len(kinds) == 1:
                        (methods if isinstance(s, ast.FunctionDef) else fields).setdefault(n.attr, (n, own))
        for (n, own), a in zip(fields.values(), fields):
            self.after.append(placed(ast.parse(f"def class_attr_{a}_(c_):\n" + "".join(f" if c_ == {c}: return {c}.{a}\n" for c in own) + f" raise AttributeError(\"type object has no attribute {a!r}\")").body[0], n))
        for (n, own), a in zip(methods.values(), methods):
            sizes = {len(f.args.args) - (ast.unparse(f.decorator_list[0]) == "classmethod") for c in own for f in [look(classes[c], a)]}
            if len(sizes) == 1:
                ps = ", ".join(f"p{i}_" for i in range(sizes.pop()))
                self.after.append(placed(ast.parse(f"def class_call_{a}_(c_{', ' * bool(ps)}{ps}):\n" + "".join(f" if c_ == {c}: return {c}.{a}({ps})\n" for c in own) + f" raise AttributeError(\"type object has no attribute {a!r}\")").body[0], n))

    # ----- caches -----
    def is_cache(self, d):
        return self.full(d.func if isinstance(d, ast.Call) else d) in ("functools.cache", "functools.lru_cache")

    def caches(self):
        """@staticmethod @cache: a function of the module. cache(f) as a value: a function that keeps its results."""
        body = []
        for s in self.module.body:
            for f in [f for f in s.body if isinstance(f, ast.FunctionDef)] if isinstance(s, ast.ClassDef) else []:
                if len(f.decorator_list) == 2 and ast.unparse(f.decorator_list[0]) == "staticmethod" and self.is_cache(f.decorator_list[1]):
                    new = f"{f.name}_of_{s.name}"
                    old = f.name
                    if sum(isinstance(g, ast.FunctionDef) and g.name == old for g in ast.walk(self.module)) > 1:
                        continue
                    s.body[s.body.index(f)] = placed(ast.Pass(), f)
                    f.name, f.decorator_list = new, f.decorator_list[1:]
                    body.append(f)

                    class Do(ast.NodeTransformer):
                        def visit_Attribute(self, n):
                            self.generic_visit(n)
                            return ast.copy_location(ast.Name(new, ast.Load()), n) if n.attr == old else n
                    Do().visit(self.module)
            body.append(s)
        self.module.body = body

    def encoders(self):
        """class Encoder(json.JSONEncoder) with a method default, used as json.dumps(x, cls=Encoder)."""
        for i, c in enumerate(self.module.body):
            if not isinstance(c, ast.ClassDef) or [self.full(b) for b in c.bases] != ["json.JSONEncoder"]:
                continue
            body = [s for s in c.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
            f = body[0]
            if len(body) != 1 or not isinstance(f, ast.FunctionDef) or f.name != "default" or len(f.args.args) != 2 or f.decorator_list:
                raise Refused(c.lineno, "this JSONEncoder is not supported yet")
            this = f.args.args.pop(0).arg

            class Base(ast.NodeTransformer):
                def visit_Call(self, n):
                    self.generic_visit(n)
                    text = ast.unparse(n.func)
                    if text == "super().default" or text.endswith("JSONEncoder.default"):
                        return expr("json_refuses_(V)", n, V=n.args[-1])
                    return n
            Base().visit(f)
            if any(isinstance(n, ast.Name) and n.id == this for n in ast.walk(f)):
                raise Refused(c.lineno, "this JSONEncoder is not supported yet")
            f.name = c.name + "_default_"
            self.add("def json_refuses_(x_):\n raise TypeError(f'Object of type {type(x_).__name__} is not JSON serializable')", c)
            self.module.body[i] = f
            for n in ast.walk(self.module):
                if isinstance(n, ast.keyword) and n.arg == "cls" and isinstance(n.value, ast.Name) and n.value.id == c.name:
                    n.arg, n.value.id = "default", f.name

    def spelled_out(self):
        """d.__setitem__(k, v) and key=d.__getitem__ for containers: the statement or operator that they stand for."""
        special = {"__getitem__": "o[a]", "__contains__": "a in o", "__len__": "len(o)"}
        me = self
        called = {id(n.func) for n in ast.walk(self.module) if isinstance(n, ast.Call)}
        mine = {f.name for c in ast.walk(self.module) if isinstance(c, ast.ClassDef) for f in c.body if isinstance(f, ast.FunctionDef)}
        plain = lambda f: isinstance(f, ast.Attribute) and f.attr not in mine and not (isinstance(f.value, ast.Call) and ast.unparse(f.value.func) == "super") and not (isinstance(f.value, ast.Name) and f.value.id in ("dict", "list", "set", "str", "tuple", "int", "float", "self"))

        class Do(ast.NodeTransformer):
            def visit_Call(self, n):
                self.generic_visit(n)
                f = n.func
                if not plain(f) or n.keywords or any(isinstance(a, ast.Starred) for a in n.args):
                    return n
                if f.attr in special and len(n.args) == (f.attr != "__len__"):
                    return expr(special[f.attr], n, o=f.value, **({"a": n.args[0]} if n.args else {}))
                if (f.attr, len(n.args)) in (("__setitem__", 2), ("__delitem__", 1)):
                    name = f.attr.strip("_") + "_"
                    me.add("def setitem_(o_, k_, v_):\n o_[k_] = v_" if len(n.args) == 2 else "def delitem_(o_, k_):\n del o_[k_]", n)
                    return ast.copy_location(ast.Call(ast.copy_location(ast.Name(name, ast.Load()), n), [f.value, *n.args], []), n)
                return n

            def visit_Attribute(self, n):
                self.generic_visit(n)
                if id(n) not in called and n.attr in ("__getitem__", "__contains__") and plain(n) and isinstance(n.ctx, ast.Load):
                    return expr("lambda a_: " + special[n.attr].replace("a", "a_", 1).replace("o", "O_") if n.attr == "__contains__" else "lambda a_: O_[a_]", n, O_=n.value)
                return n
        Do().visit(self.module)

    def delegates(self):
        """x = yield from g(), and csv.writer(f).writerow(row) without a name for the writer."""
        count = 0
        me = self

        defs = {}
        for h in ast.walk(self.module):
            if isinstance(h, (ast.Module, ast.ClassDef)):
                for f in h.body:
                    if isinstance(f, ast.FunctionDef):
                        defs.setdefault(f.name, []).append((h, f))

        def own(body):
            for x in body:
                yield x
                if not isinstance(x, (ast.FunctionDef, ast.Lambda, ast.ClassDef)):
                    yield from own(ast.iter_child_nodes(x))
        copies = {}
        named = {n.id for n in ast.walk(self.module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.arg for n in ast.walk(self.module) if isinstance(n, ast.arg)}

        def into(e):
            """The generator called by e, as one that also puts its result in a list. None when it has no result."""
            f = e.func if isinstance(e, ast.Call) else None
            k = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            found = defs.get(k, [])
            if len(found) != 1 or k in named or found[0][1].decorator_list or isinstance(found[0][0], ast.ClassDef) != isinstance(f, ast.Attribute):
                raise Refused(e.lineno, "using the result of yield from is not supported here yet")
            home, g = found[0]
            if not any(isinstance(x, ast.Return) and x.value is not None for x in own(g.body)):
                return None
            if k not in copies:
                copies[k] = home, g
            args = f"{'X.' if isinstance(f, ast.Attribute) else ''}{k}_into_"
            return expr(args, e, X=f.value) if isinstance(f, ast.Attribute) else expr(args, e)

        def always(g):
            last = g.body[-1]
            return all(x.value is not None for x in own(g.body) if isinstance(x, ast.Return)) and (isinstance(last, (ast.Return, ast.Raise)) or isinstance(last, ast.While) and isinstance(last.test, ast.Constant) and last.test.value and not any(isinstance(x, ast.Break) for x in own(last.body)))

        class Do(ast.NodeTransformer):
            def visit_Return(self, s):
                if not isinstance(s.value, ast.YieldFrom):
                    return s
                nonlocal count
                count += 1
                t = ast.copy_location(ast.Name(f"result_{count}_", ast.Store()), s)
                first = self.visit_Assign(ast.copy_location(ast.Assign([t], s.value), s))
                return [*first, ast.copy_location(ast.Return(ast.copy_location(ast.Name(t.id, ast.Load()), s)), s)]

            def visit_Assign(self, s):
                nonlocal count
                if not isinstance(s.value, ast.YieldFrom):
                    return s
                e = s.value.value
                new = into(e)
                if new is None:
                    return [ast.copy_location(ast.Expr(s.value), s), ast.copy_location(ast.Assign(s.targets, ast.copy_location(ast.Constant(None), s)), s)]
                count += 1
                box = f"box_{count}_"
                k = e.func.id if isinstance(e.func, ast.Name) else e.func.attr
                e.func = new
                e.keywords.append(ast.copy_location(ast.keyword("box_", ast.copy_location(ast.Name(box, ast.Load()), s)), s))
                out = [placed(x, s) for x in ast.parse(f"{box} = []\nX\nT = {box}[0]" + ("" if always(defs[k][0][1]) else f" if {box} else None")).body]
                out[1].value, out[2].targets = s.value, s.targets
                return out

            def visit_Expr(self, s):
                nonlocal count
                f = s.value.func if isinstance(s.value, ast.Call) else None
                if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Call) and me.full(f.value.func) in ("csv.writer", "csv.DictWriter"):
                    count += 1
                    w = f"writer_{count}_"
                    first = ast.copy_location(ast.Assign([ast.copy_location(ast.Name(w, ast.Store()), s)], f.value), s)
                    f.value = ast.copy_location(ast.Name(w, ast.Load()), s)
                    return [first, s]
                return s
        Do().visit(self.module)
        for k, (home, g) in copies.items():
            new = copy.deepcopy(g)
            new.name = k + "_into_"
            new.args.kwonlyargs.append(ast.copy_location(ast.arg("box_"), g))
            new.args.kw_defaults.append(None)
            mine = {id(x) for x in own(new.body)}

            class Keep(ast.NodeTransformer):
                def visit_Return(self, s):
                    if id(s) not in mine or s.value is None:
                        return s
                    first = placed(ast.parse("box_.append(V)").body[0], s)
                    first.value.args, s.value = [s.value], None
                    return [first, s]
            home.body.insert(home.body.index(g) + 1, Keep().visit(new))
        for g in [g for g in ast.walk(self.module) if isinstance(g, ast.FunctionDef)]:
            mine = {id(x) for x in own(g.body)}
            if any(isinstance(x, (ast.Yield, ast.YieldFrom)) for x in own(g.body)):
                # What is left of a result that nothing asks for.
                class Drop(ast.NodeTransformer):
                    def visit_Return(self, s):
                        if id(s) not in mine or s.value is None or any(isinstance(x, (ast.Yield, ast.YieldFrom)) for x in ast.walk(s.value)):
                            return s
                        v, s.value = s.value, None
                        return s if isinstance(v, (ast.Constant, ast.Name)) else [ast.copy_location(ast.Expr(v), s), s]
                Drop().visit(g)

    def not_implemented(self):
        """return x if test else NotImplemented, as an if statement."""
        class Do(ast.NodeTransformer):
            def visit_Return(self, s):
                v = s.value
                if isinstance(v, ast.IfExp) and any(isinstance(b, ast.Name) and b.id == "NotImplemented" for b in (v.body, v.orelse)):
                    return ast.copy_location(ast.If(v.test, [ast.copy_location(ast.Return(v.body), s)], [ast.copy_location(ast.Return(v.orelse), s)]), s)
                return s
        Do().visit(self.module)

    def unusual_caches(self):
        """@cache on a method, with *args or keyword-only parameters, or with cache_info and cache_clear: the table is written out."""
        asked = {}
        for n in ast.walk(self.module):
            if isinstance(n, ast.Attribute) and n.attr in ("cache_info", "cache_clear") and isinstance(n.value, (ast.Name, ast.Attribute)):
                asked.setdefault(n.value.id if isinstance(n.value, ast.Name) else n.value.attr, set()).add(n.attr)
        tables = {}
        for home in list(ast.walk(self.module)):
            if not isinstance(home, (ast.Module, ast.ClassDef, ast.FunctionDef)):
                continue
            for f in [f for f in home.body if isinstance(f, ast.FunctionDef) and len(f.decorator_list) == 1 and self.is_cache(f.decorator_list[0])]:
                a, d, method = f.args, f.decorator_list[0], isinstance(home, ast.ClassDef)
                asks = asked.get(f.name, set())
                if a.kwarg or not (asks or method or a.vararg or a.kwonlyargs or not a.args or any(not isinstance(x, ast.Constant) for x in a.defaults)):
                    continue
                if f.name in tables or method and sum(isinstance(g, ast.FunctionDef) and g.name == f.name for g in ast.walk(self.module)) > 1:
                    raise Refused(f.lineno, "this cached function is not supported yet")
                size = [*d.args, *(k.value for k in d.keywords)][0] if isinstance(d, ast.Call) and (d.args or d.keywords) else ast.Constant(None if not isinstance(d, ast.Call) and self.full(d) == "functools.cache" else 128)
                if not isinstance(size, ast.Constant):
                    raise Refused(f.lineno, "this cached function is not supported yet")
                counted = bool("cache_info" in asks and (a.defaults or a.kwonlyargs))
                if counted:
                    # Python counts f(1) and f(1, 2) apart, also where 2 is the default value.
                    same = lambda n: isinstance(n, ast.Name) and n.id == f.name or isinstance(n, ast.Attribute) and n.attr == f.name
                    calls = [n for n in ast.walk(self.module) if isinstance(n, ast.Call) and same(n.func)]
                    asked_of = [n.value for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and n.attr in ("cache_info", "cache_clear")]
                    held = [n for n in ast.walk(self.module) if same(n) and not any(n is c.func for c in calls) and not any(n is x for x in asked_of)]
                    if a.kwonlyargs or a.vararg or held or any(c.keywords or any(isinstance(x, ast.Starred) for x in c.args) for c in calls):
                        raise Refused(f.lineno, "cache_info of a function with default values is not supported yet")
                    for c in calls:
                        c.keywords.append(ast.keyword("given_", ast.copy_location(ast.Constant(len(c.args)), c)))
                memo, raw = f"{f.name}_memo_", f"{f.name}_raw_"
                ps = [p.arg for p in a.posonlyargs + a.args]
                every = ps + ([a.vararg.arg] if a.vararg else []) + [p.arg for p in a.kwonlyargs]
                every += ["given_"] * counted
                key = every[0] if len(every) == 1 else f"({', '.join(every)})"
                given = ps[method:] + (["*" + a.vararg.arg] if a.vararg else []) + [f"{p.arg}={p.arg}" for p in a.kwonlyargs]
                call = f"{ps[0] + '.' if method else ''}{raw}({', '.join(given)})"
                info, count = "cache_info" in asks, f"{f.name}_count_"
                text = f"def F():\n key_ = {key}\n if key_ in {memo}:\n" + (f"  {count}[0] += 1\n" if info else "") + f"  return {memo}[key_]\n" + (f" {count}[1] += 1\n" if info else "") + f" value_ = {call}\n {memo}[key_] = value_\n"
                if info and size.value is not None:
                    text += f" if len({memo}) > {size.value}: native_stop('cache_info of a full cache is not supported by the experiment')\n"
                new = placed(ast.parse(text + " return value_").body[0], f)
                new.name, f.name, new.args, f.decorator_list = f.name, raw, copy.deepcopy(a), []
                if counted:
                    new.args.kwonlyargs, new.args.kw_defaults = [ast.copy_location(ast.arg("given_"), f)], [None]
                start = [placed(s, f) for s in ast.parse(f"{memo} = {{}}\n" + (f"{count} = [0, 0]\ndef {f.name[:-5]}_clear_():\n {memo}.clear()\n {count}[0] = {count}[1] = 0\n" if info else "")).body]
                i = home.body.index(f)
                if method:
                    home.body[i:i + 1] = [f, new]
                    j = next(k for k, s in enumerate(self.module.body) if home is s or any(home is x for x in ast.walk(s)))
                    self.module.body[j:j] = start
                else:
                    home.body[i:i + 1] = [*start, f, new]
                tables[new.name] = (memo, count, size.value)
                if info:
                    self.add("from typing import NamedTuple\nclass CacheInfo(NamedTuple):\n hits: int\n misses: int\n maxsize: int | None\n currsize: int", f)

        class Do(ast.NodeTransformer):
            def visit_Call(self, n):
                self.generic_visit(n)
                f = n.func
                if isinstance(f, ast.Attribute) and f.attr in ("cache_info", "cache_clear") and isinstance(f.value, (ast.Name, ast.Attribute)):
                    k = f.value.id if isinstance(f.value, ast.Name) else f.value.attr
                    if k in tables:
                        memo, count, size = tables[k]
                        if f.attr == "cache_info":
                            return expr(f"CacheInfo({count}[0], {count}[1], {size}, len({memo}))", n)
                        if "cache_info" in asked[k]:
                            return expr(f"{k}_clear_()", n)
                        return expr(f"{memo}.clear()", n)
                return n
        if tables:
            Do().visit(self.module)

    def protocols(self):
        """isinstance(x, P) with a protocol checked at run time asks for the classes that have all methods of P."""
        classes = {c.name: c for c in self.module.body if isinstance(c, ast.ClassDef)}
        mine = {k: c for k, c in classes.items() if any(self.full(b.value if isinstance(b, ast.Subscript) else b) == "typing.Protocol" for b in c.bases)}
        if not mine:
            return

        def names(c, deep=0):
            out = {s.name for s in c.body if isinstance(s, ast.FunctionDef)}
            for b in c.bases:
                if ast.unparse(b) in classes and deep < 9:
                    out |= names(classes[ast.unparse(b)], deep + 1)
            return out
        fits = {}
        for k, c in mine.items():
            need = names(c)
            fits[k] = [x for x in classes if x not in mine and need <= names(classes[x])] + [t for t in ("int", "float", "str", "list", "dict", "set", "tuple") if all(hasattr(getattr(builtins, t), m) for m in need)]
            c.checked = any(self.full(d) == "typing.runtime_checkable" for d in c.decorator_list) and need and not any(isinstance(s, (ast.AnnAssign, ast.Assign)) for s in c.body)
            c.decorator_list = [d for d in c.decorator_list if self.full(d) != "typing.runtime_checkable"]
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("isinstance", "issubclass") and len(n.args) == 2:
                ks = n.args[1].elts if isinstance(n.args[1], ast.Tuple) else [n.args[1]]
                if any(isinstance(k, ast.Name) and k.id in mine for k in ks):
                    if n.func.id == "issubclass" or any(isinstance(k, ast.Name) and k.id in mine and not mine[k.id].checked for k in ks):
                        raise Refused(n.lineno, "this check against a protocol is not supported yet")
                    out = [y for k in ks for y in (fits[k.id] if isinstance(k, ast.Name) and k.id in mine else [ast.unparse(k)])]
                    n.args[1] = expr("(" + "".join(x + ", " for x in dict.fromkeys(out)) + ")", n)

    def parameters(self, f):
        """How many arguments a function given by name or as a method takes, when that is certain."""
        k = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
        if isinstance(f, ast.Lambda):
            return len(f.args.args) if not f.args.defaults and not f.args.vararg else None
        found = {len(g.args.args) - (isinstance(f, ast.Attribute)) for g in ast.walk(self.module) if isinstance(g, ast.FunctionDef) and g.name == k and not g.args.vararg and not g.args.defaults and not g.args.kwonlyargs}
        return found.pop() if len(found) == 1 else None

    # ----- expressions -----
    def shapes(self, n):
        """What inspect says about each function, looked up by the function's name."""
        out = {}
        for c in ast.walk(self.module):
            for f in c.body if isinstance(getattr(c, "body", None), list) else ():
                if isinstance(f, ast.FunctionDef):
                    a = f.args
                    ps = [x.arg for x in a.posonlyargs + a.args]
                    static = any(ast.unparse(d) == "staticmethod" for d in f.decorator_list)
                    skip = isinstance(c, ast.ClassDef) and not static
                    need = len(ps) - len(a.defaults) - skip
                    known = static or all(isinstance(d, (ast.Name, ast.Call)) and self.gives_back(d) for d in f.decorator_list)
                    if any(d is None for d in a.kw_defaults):
                        known = False
                    out.setdefault(f.name, set()).add((need, -1 if a.vararg else len(ps) - skip, tuple(ps[skip:]), len(ps), inspect.cleandoc(ast.get_docstring(f, False) or "") if ast.get_docstring(f) else None) if known else None)
        out = {k: next(iter(v)) for k, v in out.items() if len(v) == 1 and None not in v}
        if not out:
            raise Refused(n.lineno, "this use of inspect is not supported yet")
        return out

    def gives_back(self, d):
        """Is this decorator a function of the program that returns the function it gets?"""
        def same(g):
            back = [x for x in ast.walk(g) if isinstance(x, ast.Return)]
            stored = {x.id for x in ast.walk(g) if isinstance(x, ast.Name) and not isinstance(x.ctx, ast.Load)}
            return g.args.args and back and not stored & {g.args.args[0].arg} and all(isinstance(x.value, ast.Name) and x.value.id == g.args.args[0].arg for x in back)
        f = d.func if isinstance(d, ast.Call) else d
        g = [s for s in self.module.body if isinstance(s, ast.FunctionDef) and isinstance(f, ast.Name) and s.name == f.id]
        if len(g) != 1:
            return False
        if isinstance(d, ast.Name):
            return same(g[0])
        inner = [s for s in g[0].body if isinstance(s, ast.FunctionDef)]
        last = g[0].body[-1]
        return len(inner) == 1 and isinstance(last, ast.Return) and isinstance(last.value, ast.Name) and last.value.id == inner[0].name and same(inner[0])

    def name_of(self, f):
        """The name of the function that f gives."""
        if isinstance(f, ast.Attribute) and any(isinstance(g, ast.FunctionDef) and g.name == f.attr for g in ast.walk(self.module)):
            return placed(ast.Constant(f.attr), f)
        return placed(ast.Attribute(f, "__name__", ast.Load()), f)

    def lookup(self, table, n, f):
        return expr(f"{table}[F]", n, F=self.name_of(f))

    def table(self, n, name, item):
        rows = ", ".join(f"{k!r}: {item(v)!r}" for k, v in self.shapes(n).items())
        self.add(f"{name} = {{{rows}}}", n)

    def by_keyword(self, n):
        """f(a, key=b, **more), where f is a function value: its name says which parameters it has."""
        rows = {}
        for c in ast.walk(self.module):
            for f in c.body if isinstance(getattr(c, "body", None), list) else ():
                if isinstance(f, ast.FunctionDef) and not f.name.startswith("__"):
                    a, deco = f.args, [ast.unparse(d) for d in f.decorator_list]
                    static = deco == ["staticmethod"]
                    skip = isinstance(c, ast.ClassDef) and not static
                    ps = [x.arg for x in a.args][skip:]
                    known = not (a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs) and (static or deco == ["classmethod"] or all(isinstance(d, (ast.Name, ast.Call)) and self.gives_back(d) for d in f.decorator_list))
                    rows.setdefault(f.name, set()).add((len(ps) - len(a.defaults), tuple(ps), c.name + "." + f.name if isinstance(c, ast.ClassDef) else f.name) if known else None)
        rows = {k: next(iter(v)) for k, v in rows.items() if len(v) == 1 and None not in v and next(iter(v))[1]}
        if not rows:
            raise Refused(n.lineno, "keyword arguments for this function value are not supported yet")
        self.add("PARAMS_ = {" + ", ".join(f"{k!r}: ({need}, {list(ps)!r}, {title!r})" for k, (need, ps, title) in rows.items()) + "}", n)
        me = self
        me.count = getattr(me, "count", 0) + 1
        name = f"by_keyword_{me.count}_"
        if len(n.keywords) == 1 and n.keywords[0].arg is None:
            row = n.keywords[0].value
        else:
            row = placed(ast.Dict([k.arg and ast.Constant(k.arg) for k in n.keywords], [k.value for k in n.keywords]), n)
        self.add(DID_YOU_MEAN.replace("did_you_mean_", "do_you_mean_"), n)
        lead = bool(n.args)
        self.add(f"""
def {name}(f_, {'lead_, ' * lead}row_):
    if f_.__name__ not in PARAMS_: native_stop("keyword arguments for this function are not supported by the experiment")
    need_, names_, title_ = PARAMS_[f_.__name__]
    given_ = {'len(lead_)' if lead else '0'}
    if given_ > len(names_): native_stop("this number of arguments is not supported by the experiment")
    for k_ in row_:
        if k_ not in names_: raise TypeError(f"{{title_}}() got an unexpected keyword argument '{{k_}}'" + do_you_mean_(k_, names_))
        if names_.index(k_) < given_: raise TypeError(f"{{title_}}() got multiple values for argument '{{k_}}'")
    lost_ = [repr(p_) for p_ in names_[given_:need_] if p_ not in row_]
    if lost_: raise TypeError(title_ + '() missing ' + str(len(lost_)) + ' required positional argument' + ('s' if len(lost_) > 1 else '') + ': ' + (lost_[0] if len(lost_) == 1 else ' and '.join(lost_) if len(lost_) == 2 else ', '.join(lost_[:-1]) + ', and ' + lost_[-1]))
    args_ = [{'*lead_' * lead}]
    for i_, p_ in enumerate(names_[given_:]):
        if p_ in row_: args_.append(row_[p_])
        elif any([q_ in row_ for q_ in names_[given_ + i_ + 1:]]): native_stop("leaving out an argument in the middle is not supported by the experiment here")
        else: break
    return f_(*args_)
""", n)
        return placed(ast.Call(ast.Name(name, ast.Load()), [n.func, *([ast.List(n.args, ast.Load())] if lead else []), row], []), n)

    def names_of(self, n, prefix):
        """Functions and classes of the module whose names start with this text."""
        other = {x.id for x in ast.walk(self.module) if isinstance(x, ast.Name) and not isinstance(x.ctx, ast.Load)} | set(self.mods) | set(self.froms)
        found = [s.name for s in self.module.body if isinstance(s, (ast.FunctionDef, ast.ClassDef)) and s.name.startswith(prefix)]
        if any(x.startswith(prefix) for x in other) or not found or not prefix:
            raise Refused(n.lineno, "this use of globals() is not supported yet")
        return found

    @staticmethod
    def prefix(k):
        """The constant text that an expression certainly starts with."""
        while isinstance(k, ast.BinOp) and isinstance(k.op, ast.Add):
            k = k.left
        if isinstance(k, ast.JoinedStr) and k.values:
            k = k.values[0]
        return k.value if isinstance(k, ast.Constant) and isinstance(k.value, str) else ""

    def is_context(self, n):
        return isinstance(n, ast.Call) and self.full(n.func) == "decimal.getcontext" and not n.args

    def is_globals(self, n):
        return isinstance(n, ast.Call) and self.full(n.func) == "globals" and not n.args

    def walk(self):
        me = self
        me.gone = ["string.capwords", "string.Template"]
        keyed = {id(k.value) for c in ast.walk(self.module) if isinstance(c, ast.Call) and (self.full(c.func) == "sorted" or getattr(c.func, "attr", "") == "sort") for k in c.keywords if k.arg == "key"}
        types = {"int", "float", "str", "bool", "list", "tuple", "set", "frozenset", "dict", "fractions.Fraction", "decimal.Decimal"}
        plain = {id(c.func) for c in ast.walk(self.module) if isinstance(c, ast.Call)}
        kinds = {}
        for c in ast.walk(self.module):
            if isinstance(c, ast.ClassDef):
                for x in ast.walk(c):
                    kinds[id(x)] = c

        rows = {t.id for s in ast.walk(self.module) if isinstance(s, ast.Assign) and isinstance(s.value, (ast.Tuple, ast.List)) for t in s.targets if isinstance(t, ast.Name)}
        called = {id(n.func) for n in ast.walk(self.module) if isinstance(n, ast.Call)}
        tuples = {}
        for s in self.module.body:
            if isinstance(s, ast.ClassDef) and any(self.full(b) == "typing.NamedTuple" for b in s.bases):
                tuples[s.name] = [x.target.id for x in s.body if isinstance(x, ast.AnnAssign)]
            elif isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Call) and self.full(s.value.func) == "collections.namedtuple" and len(s.value.args) == 2 and "rename" not in [k.arg for k in s.value.keywords]:
                try:
                    names = ast.literal_eval(s.value.args[1])
                    tuples[s.targets[0].id] = names.replace(",", " ").split() if isinstance(names, str) else list(names)
                except ValueError:
                    pass
        written = {}
        for n in ast.walk(self.module):
            k = n.id if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) else n.arg if isinstance(n, ast.arg) else None
            written[k] = written.get(k, 0) + 1
        if not any(isinstance(n, ast.Attribute) and n.attr in ("__name__", "__qualname__") for n in ast.walk(self.module)):
            for i, s in enumerate(self.module.body):
                if isinstance(s, ast.Assign) and isinstance(s.value, ast.Lambda) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and written[s.targets[0].id] == 1 and (s.value.args.defaults or s.value.args.kwonlyargs):
                    # f = lambda x, k=1: ... is a function with a name.
                    self.module.body[i] = ast.copy_location(ast.FunctionDef(s.targets[0].id, s.value.args, [ast.copy_location(ast.Return(s.value.body), s)], [], None, None, type_params=[]), s)

        # Names that only ever hold the decimal context.
        given = [(s.targets[0].id, me.is_context(s.value)) for s in ast.walk(self.module) if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name)]
        given += [(x.optional_vars.id, me.full(x.context_expr.func) == "decimal.localcontext") for s in ast.walk(self.module) if isinstance(s, ast.With) for x in s.items if isinstance(x.optional_vars, ast.Name) and isinstance(x.context_expr, ast.Call)]
        # Names in a module or class that hold a struct.Struct.
        texts = {s.targets[0].id: s.value.value for s in self.module.body if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str) and written.get(s.targets[0].id) == 1}
        text_of = lambda x: x.value if isinstance(x, ast.Constant) else texts.get(x.id) if isinstance(x, ast.Name) else None
        made = [(s.targets[0].id, text_of(s.value.args[0])) for b in [self.module, *(c for c in self.module.body if isinstance(c, ast.ClassDef))] for s in b.body if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Call) and self.full(s.value.func) == "struct.Struct" and len(s.value.args) == 1]
        records = {n: f for n, f in made if isinstance(f, str) and written.get(n) == 1}
        record = lambda x: records.get(x.id if isinstance(x, ast.Name) else x.attr if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) else None) or (text_of(x.args[0]) if isinstance(x, ast.Call) and self.full(x.func) == "struct.Struct" and len(x.args) == 1 else None)
        self.text_of = text_of
        contexts = {n for n, _ in given if all(b for m, b in given if m == n)}
        context = lambda n: me.is_context(n) or isinstance(n, ast.Name) and n.id in contexts

        class Do(ast.NodeTransformer):
            def visit_Subscript(self, n):
                self.generic_visit(n)
                if me.is_globals(n.value) and isinstance(n.ctx, ast.Load):
                    n.value = expr("{" + ", ".join(f"{x!r}: {x}" for x in me.names_of(n, me.prefix(n.slice))) + "}", n)
                return n

            def visit_Assign(self, s):
                t = s.targets[0]
                if len(s.targets) == 1 and isinstance(t, ast.Name) and t.id in records and s.value is not None and isinstance(s.value, ast.Call):
                    return ast.copy_location(ast.Pass(), s)
                if len(s.targets) == 1 and isinstance(t, ast.Name) and t.id in contexts and me.is_context(s.value):
                    return ast.copy_location(ast.Pass(), s)
                if len(s.targets) == 1 and isinstance(t, ast.Attribute) and t.attr in ("prec", "rounding") and context(t.value):
                    return ast.copy_location(ast.Expr(expr("native_set" + t.attr.removesuffix("ing") + "(V)", s, V=self.visit(s.value))), s)
                self.generic_visit(s)
                return s

            def visit_AugAssign(self, s):
                t = s.target
                if isinstance(t, ast.Attribute) and t.attr == "prec" and context(t.value):
                    return self.visit(ast.copy_location(ast.Assign([t], ast.copy_location(ast.BinOp(ast.copy_location(ast.Attribute(t.value, t.attr, ast.Load()), t), s.op, s.value), s)), s))
                self.generic_visit(s)
                return s

            def visit_With(self, s):
                x = s.items[0]
                if isinstance(x.context_expr, ast.Call) and me.full(x.context_expr.func) == "decimal.localcontext" and len(s.items) == 1 and not x.context_expr.args and all(k.arg in ("prec", "rounding") for k in x.context_expr.keywords):
                    me.count = getattr(me, "count", 0) + 1
                    p, r = f"prec_{me.count}_", f"round_{me.count}_"
                    sets = "".join(f" native_set{k.arg.removesuffix('ing')}(V{i})\n" for i, k in enumerate(x.context_expr.keywords))
                    new = placed(ast.parse(f"{p} = native_getprec()\n{r} = native_getround()\ntry:\n{sets} pass\nfinally:\n native_setprec({p})\n native_setround({r})"), s).body
                    for n in ast.walk(new[2]):
                        for f, v in ast.iter_fields(n):
                            if isinstance(v, list):
                                v[:] = [x.context_expr.keywords[int(y.id[1:])].value if isinstance(y, ast.Name) and y.id[0] == "V" and y.id[1:].isdigit() else y for y in v]
                    new[2].body += s.body
                    new[2] = self.visit(new[2])
                    return new
                self.generic_visit(s)
                return s

            def visit_Compare(self, n):
                self.generic_visit(n)
                if len(n.ops) == 1 and isinstance(n.ops[0], (ast.In, ast.NotIn)) and me.is_globals(n.comparators[0]):
                    n.comparators = [expr(repr(set(me.names_of(n, me.prefix(n.left)))), n)]
                return n

            def visit_comprehension(self, g):
                it = g.iter
                many = isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id in ("sorted", "list") and len(it.args) == 1 and not it.keywords and it.args[0]
                of = many or it
                if isinstance(of, ast.Call) and isinstance(of.func, ast.Attribute) and of.func.attr == "items" and me.is_globals(of.func.value) and isinstance(g.target, ast.Tuple) and isinstance(g.target.elts[0], ast.Name):
                    starts = [t for t in g.ifs if isinstance(t, ast.Call) and isinstance(t.func, ast.Attribute) and t.func.attr == "startswith" and ast.unparse(t.func.value) == g.target.elts[0].id and len(t.args) == 1 and isinstance(t.args[0], ast.Constant)]
                    if starts:
                        names = me.names_of(it, starts[0].args[0].value)
                        g.iter = expr("[" + ", ".join(f"({x!r}, {x})" for x in (sorted(names) if many and it.func.id == "sorted" else names)) + "]", it)
                        g.ifs.remove(starts[0])
                if isinstance(it, ast.Call) and me.full(it.func) == "dir" and len(it.args) == 1 and isinstance(it.args[0], ast.Name) and isinstance(g.target, ast.Name):
                    starts = [t for t in g.ifs if isinstance(t, ast.Call) and isinstance(t.func, ast.Attribute) and t.func.attr == "startswith" and ast.unparse(t.func.value) == g.target.id and len(t.args) == 1 and isinstance(t.args[0], ast.Constant) and isinstance(t.args[0].value, str)]
                    who = it.args[0].id
                    if written.get(who) == 1:  # a variable that holds a new object
                        who = next((s.value.func.id for s in ast.walk(me.module) if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and s.targets[0].id == who and isinstance(s.value, ast.Call) and isinstance(s.value.func, ast.Name)), who)
                    c = next((c for c in me.module.body if isinstance(c, ast.ClassDef) and c.name == who), None) or (kinds.get(id(it)) if who in ("self", "cls") else None)
                    if starts and c is not None:
                        p, names, todo = starts[0].args[0].value, set(), [c]
                        while todo:
                            k = todo.pop()
                            names |= {s.name for s in k.body if isinstance(s, ast.FunctionDef)} | {t.id for s in k.body if isinstance(s, (ast.Assign, ast.AnnAssign)) for t in ast.walk(s) if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store)}
                            for b in k.bases:
                                b = next((x for x in me.module.body if isinstance(x, ast.ClassDef) and x.name == ast.unparse(b)), None)
                                if b is None:
                                    raise Refused(it.lineno, "this use of dir() is not supported yet")
                                todo.append(b)
                        fields = {x.attr for x in ast.walk(me.module) if isinstance(x, ast.Attribute) and not isinstance(x.ctx, ast.Load)}
                        if not p.startswith("__") and not any(x.startswith(p) for x in fields):
                            g.iter = expr(repr(sorted(x for x in names if x.startswith(p))), it)
                            g.ifs.remove(starts[0])
                self.generic_visit(g)
                return g

            def visit_Attribute(self, n):
                if n.attr in ("index", "count") and isinstance(n.value, ast.Name) and isinstance(n.ctx, ast.Load) and id(n) not in called and written.get(n.value.id) == 1 and n.value.id in rows:
                    return expr(f"lambda a_: X.{n.attr}(a_)", n, X=n.value)
                whole = me.full(n)
                if n.attr == "_fields" and isinstance(n.value, ast.Name) and n.value.id in tuples:
                    return expr(repr(tuple(tuples[n.value.id])), n)
                if n.attr == "_make" and isinstance(n.value, ast.Name) and n.value.id in tuples and id(n) not in called:
                    return expr("lambda xs_: C(*xs_)", n, C=n.value)
                if n.attr == "__doc__" and isinstance(n.value, ast.Name) and isinstance(n.ctx, ast.Load) and written.get(n.value.id, 1) == 1:
                    named = [x for x in ast.walk(me.module) if isinstance(x, (ast.FunctionDef, ast.ClassDef)) and x.name == n.value.id]
                    if len(named) == 1 and named[0] in me.module.body and all("functools.wraps" in [me.full(d.func) for g in ast.walk(me.module) if isinstance(g, ast.FunctionDef) for d in g.decorator_list if isinstance(d, ast.Call)] for _ in named[0].decorator_list) and (isinstance(named[0], ast.FunctionDef) or not named[0].decorator_list and ast.get_docstring(named[0])):
                        return ast.copy_location(ast.Constant(shown_doc(named[0])), n)
                if whole == "struct.error":
                    me.add(ERROR, n)
                    return ast.copy_location(ast.Name("struct_error_", ast.Load()), n)
                if n.attr in ("size", "format") and record(n.value):
                    n.value = ast.copy_location(ast.Constant(record(n.value)), n)
                    return me.struct("calcsize", ast.copy_location(ast.Call(n, [n.value], []), n)) if n.attr == "size" else n.value
                if n.attr in ("prec", "rounding") and isinstance(n.ctx, ast.Load) and context(n.value):
                    return expr("native_get" + n.attr.removesuffix("ing") + "()", n)
                self.generic_visit(n)
                if whole in TEXT and whole != "dataclasses.fields":
                    return me.put(whole, n)
                if n.attr == "co_varnames_" and isinstance(n.value, ast.Attribute) and n.value.attr == "__code__":
                    me.table(n, "VARNAMES_", lambda v: ["self"] * (v[3] - len(v[2])) + [*v[2]])
                    return me.lookup("VARNAMES_", n, n.value.value)
                if n.attr == "__defaults_count_":
                    me.table(n, "DEFAULTS_", lambda v: len(v[2]) - v[0])
                    return me.lookup("DEFAULTS_", n, n.value)
                if n.attr == "co_star_" and isinstance(n.value, ast.Attribute) and n.value.attr == "__code__":
                    me.table(n, "STARS_", lambda v: 4 * (v[1] < 0))
                    return me.lookup("STARS_", n, n.value.value)
                if n.attr == "co_argcount" and isinstance(n.value, ast.Attribute) and n.value.attr == "__code__":
                    me.table(n, "COUNTS_", lambda v: v[3])
                    return me.lookup("COUNTS_", n, n.value.value)
                if n.attr == "parameters" and isinstance(n.value, ast.Call) and me.full(n.value.func) == "inspect.signature" and len(n.value.args) == 1:
                    me.table(n, "NAMES_", lambda v: [*v[2]] + ["rest"] * (v[1] < 0))
                    return me.lookup("NAMES_", n, n.value.args[0])
                if n.attr.startswith("__") and n.attr.strip("_") in SIGNS and me.full(n.value) in types:
                    text = SIGNS[n.attr.strip("_")]
                    return expr(f"lambda {'a, b' if 'b' in text.replace('abs', '').replace('bool', '') else 'a'}: {text}", n)
                if n.attr == "format" and id(n) not in plain and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                    fields = [f.split(".")[0].split("[")[0] for _, f, _, _ in string.Formatter().parse(n.value.value) if f is not None]
                    if "{" not in "".join(s or "" for _, _, s, _ in string.Formatter().parse(n.value.value)) and all(f == "" for f in fields):
                        ps = ", ".join(f"p{i}_" for i in range(len(fields)))
                        return expr(f"lambda {ps}: S.format({ps})", n, S=n.value)
                return n

            def visit_Name(self, n):
                if me.full(n) == "struct.error" and isinstance(n.ctx, ast.Load):
                    me.add(ERROR, n)
                    return ast.copy_location(ast.Name("struct_error_", ast.Load()), n)
                if n.id == "__doc__" and isinstance(n.ctx, ast.Load) and "__doc__" not in written:
                    return ast.copy_location(ast.Constant(shown_doc(me.module)), n)
                return me.put(me.full(n), n) if me.full(n) in TEXT and me.full(n) != "dataclasses.fields" and isinstance(n.ctx, ast.Load) else n

            def visit_MatchClass(self, n):
                self.generic_visit(n)
                n.cls = me.kind(n.cls)
                return n

            def visit_Call(self, n):
                if isinstance(n.func, ast.Attribute) and n.func.attr == "__new__" and ast.unparse(n.func.value) == "object" and len(n.args) == 1 and not n.keywords and isinstance(n.args[0], ast.Name):
                    n.func.value = ast.copy_location(ast.Name(n.args[0].id, ast.Load()), n)
                if isinstance(n.func, ast.Attribute) and n.func.attr == "isdisjoint" and isinstance(v := n.func.value, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr in ("keys", "items") and not v.args and not v.keywords:
                    n.func.value = ast.copy_location(ast.Call(ast.copy_location(ast.Name("set", ast.Load()), v), [v], []), v)
                if isinstance(n.func, ast.Attribute) and n.func.attr in me.handed and not n.keywords and not any(isinstance(a, ast.Starred) for a in n.args) and not (isinstance(n.func.value, ast.Name) and n.func.value.id in me.mods):
                    # A property that gives a function, which is called here.
                    self.generic_visit(n)
                    k = len(n.args)
                    me.holders.setdefault(f"called_{k}_", placed(ast.parse(f"def called_{k}_(f, {', '.join(f'a{i}' for i in range(k))}):\n return f({', '.join(f'a{i}' for i in range(k))})").body[0], n))
                    return ast.copy_location(ast.Call(ast.copy_location(ast.Name(f"called_{k}_", ast.Load()), n), [n.func, *n.args], []), n)
                if isinstance(n.func, ast.Subscript) and me.full(n.func.value) in ("collections.defaultdict", "collections.deque", "collections.Counter", "collections.OrderedDict", "collections.ChainMap", "list", "dict", "set", "frozenset", "tuple"):
                    n.func = n.func.value  # dict[str, int]()
                for k in n.keywords:
                    if k.arg == "key" and isinstance(x := k.value, ast.IfExp) and (isinstance(n.func, ast.Name) and n.func.id in ("sorted", "min", "max") or isinstance(n.func, ast.Attribute) and n.func.attr in ("sort", "nlargest", "nsmallest")):
                        for part in ("body", "orelse"):
                            if isinstance(getattr(x, part), ast.Constant) and getattr(x, part).value is None:
                                setattr(x, part, expr("lambda item_: item_", x))
                if ("names of parameters", *place(n)) in getattr(me.module, "hints", ()):
                    self.generic_visit(n)
                    return me.by_keyword(n)
                f = me.full(n.func)
                if isinstance(n.func, ast.Attribute) and n.func.attr == "_make" and isinstance(n.func.value, ast.Name) and n.func.value.id in tuples and len(n.args) == 1 and not n.keywords:
                    n.func, n.args = n.func.value, [ast.copy_location(ast.Starred(n.args[0], ast.Load()), n)]
                if isinstance(n.func, ast.Attribute) and n.func.attr == "limit_denominator" and not any(isinstance(g, ast.FunctionDef) and g.name == "limit_denominator" for g in ast.walk(me.module)) and len(n.args) < 2 and not n.keywords and ("fractions" in me.mods.values() or "fractions.Fraction" in me.froms.values()):
                    self.generic_visit(n)
                    me.add(LIMIT, n)
                    return ast.copy_location(ast.Call(ast.copy_location(ast.Name("limit_denominator_", ast.Load()), n), [n.func.value, *n.args], []), n)
                if f == "isinstance" and len(n.args) == 2:
                    k = n.args[1]
                    ks = [y for x in (k.elts if isinstance(k, ast.Tuple) else [k]) for y in me.enums(x)]
                    n.args[1] = ast.copy_location(ast.Tuple([me.kind(x) for x in ks], ast.Load()), k) if len(ks) != 1 or isinstance(k, ast.Tuple) else me.kind(ks[0])
                if f == "functools.cmp_to_key" and len(n.args) == 1 and id(n) not in keyed and isinstance(n.args[0], ast.Name):
                    k = n.args[0].id
                    if not any(isinstance(s, ast.FunctionDef) and s.name == k for s in me.module.body):
                        # A function inside a function, or one that a variable holds: the key keeps it.
                        c = placed(ast.parse(CMP.replace("Key_", f"Key_{k}").replace("F_(", "self.by(").replace("self, obj): ", "self, by, obj): self.by = by; ")).body[0], n)
                        me.holders.setdefault(c.name, c)
                        return expr(f"lambda x: Key_{k}({k}, x)", n)
                    me.late.append(placed(ast.parse(CMP.replace("Key_", f"Key_{k}").replace("F_(", f"{k}(")).body[0], n))
                    return expr(f"lambda x: Key_{k}(x)", n)
                if f == "functools.cmp_to_key" and len(n.args) == 1 and id(n) not in keyed and isinstance(n.args[0], (ast.Attribute, ast.Lambda)):
                    self.generic_visit(n)
                    me.count = getattr(me, "count", 0) + 1
                    c = placed(ast.parse(CMP.replace("Key_", f"Key_{me.count}_").replace("F_(", "self.by(").replace("self, obj): ", "self, by, obj): self.by = by; ")).body[0], n)
                    me.holders[c.name] = c
                    me.holders[c.name + "of"] = placed(ast.parse(f"def {c.name}of(by):\n return lambda x: {c.name}(by, x)").body[0], n)
                    return ast.copy_location(ast.Call(ast.copy_location(ast.Name(c.name + "of", ast.Load()), n), n.args, []), n)
                if f and f.startswith("struct.") and f[7:] in KINDS:
                    self.generic_visit(n)
                    return me.struct(f[7:], n)
                if isinstance(n.func, ast.Attribute) and n.func.attr in KINDS and record(n.func.value):
                    self.generic_visit(n)
                    n.args.insert(0, ast.copy_location(ast.Constant(record(n.func.value)), n))
                    return me.struct(n.func.attr, n)
                if f in ("functools.cache", "functools.lru_cache") and len(n.args) == 1 and not n.keywords and not isinstance(n.args[0], ast.Constant):
                    self.generic_visit(n)
                    k = me.parameters(n.args[0])
                    if k is None:
                        raise Refused(n.lineno, "this use of cache() is not supported yet")
                    ps = ", ".join(f"p{i}_" for i in range(k))
                    me.count = getattr(me, "count", 0) + 1
                    name = f"cached_{me.count}_"
                    me.add(f"def {name}(f_):\n memo_ = {{}}\n def kept_({ps}):\n  key_ = ({ps}{',' * (k == 1)})\n  if key_ not in memo_: memo_[key_] = f_({ps})\n  return memo_[key_]\n return kept_", n)
                    return ast.copy_location(ast.Call(ast.copy_location(ast.Name(name, ast.Load()), n), n.args, []), n)
                if f == "dataclasses.fields" and len(n.args) == 1 and isinstance(n.args[0], ast.Name):
                    who = n.args[0].id
                    c = next((c for c in me.module.body if isinstance(c, ast.ClassDef) and c.name == who), None) or (kinds.get(id(n)) if who in ("self", "cls") else None)
                    if c is None or c.bases or any(isinstance(k, ast.ClassDef) and c.name in map(ast.unparse, k.bases) for k in ast.walk(me.module)):
                        raise Refused(n.lineno, "this use of dataclasses.fields is not supported yet")
                    if "__future__.annotations" not in me.froms.values() and any(isinstance(x, ast.Attribute) and x.attr == "type" for x in ast.walk(me.module)):
                        raise Refused(n.lineno, "the type of a dataclass field is not supported yet")
                    me.add(TEXT[f], n)
                    return expr("(" + "".join(f"Field_({s.target.id!r}, {ast.unparse(s.annotation)!r}), " for s in c.body if isinstance(s, ast.AnnAssign) and "ClassVar" not in ast.unparse(s.annotation) and "KW_ONLY" not in ast.unparse(s.annotation)) + ")", n)
                if isinstance(n.func, ast.Attribute) and n.func.attr == "fromisocalendar" and me.full(n.func.value) == "datetime.date":
                    self.generic_visit(n)
                    me.add(ISO, n)
                    return ast.copy_location(ast.Call(ast.copy_location(ast.Name("iso_day_", ast.Load()), n), n.args, n.keywords), n)
                if isinstance(n.func, ast.Attribute) and n.func.attr == "fromisoformat" and me.full(n.func.value) == "datetime.datetime" and len(n.args) == 1:
                    self.generic_visit(n)
                    me.add(MOMENT, n)
                    return ast.copy_location(ast.Call(ast.copy_location(ast.Name("iso_moment_", ast.Load()), n), n.args, []), n)
                x = n.func
                if isinstance(x, ast.Attribute) and x.attr == "bind" and isinstance(x.value, ast.Call) and me.full(x.value.func) == "inspect.signature" and not n.keywords:
                    self.generic_visit(n)
                    me.table(n, "SHAPES_", lambda v: (v[0], v[1], [*v[2]]))
                    me.add(CHECK, n)
                    count = " + ".join(f"len(A{i})" if isinstance(a, ast.Starred) else "1" for i, a in enumerate(n.args)) or "0"
                    return expr(f"fits_(F, {count})", n, F=me.name_of(x.value.args[0]), **{f"A{i}": a.value for i, a in enumerate(n.args) if isinstance(a, ast.Starred)})
                if f == "inspect.getdoc" and len(n.args) == 1:
                    self.generic_visit(n)
                    me.table(n, "DOCS_", lambda v: v[4])
                    return me.lookup("DOCS_", n, n.args[0])
                if isinstance(x, ast.Attribute) and x.attr in ("substitute", "safe_substitute") and "string.Template" in {*me.froms.values(), *(f"{m}.Template" for m in me.mods.values())}:
                    self.generic_visit(n)
                    if n.args and n.keywords or len(n.args) > 1 or any(k.arg is None for k in n.keywords):
                        raise Refused(n.lineno, "this use of string.Template is not supported yet")
                    given = expr("{k_: str(v_) for k_, v_ in D.items()}", n, D=n.args[0]) if n.args else expr("{" + ", ".join(f"{k.arg!r}: str(V{i})" for i, k in enumerate(n.keywords)) + "}", n, **{f"V{i}": k.value for i, k in enumerate(n.keywords)})
                    return expr(f"T.fill_(D, {x.attr[0:4] == 'safe'})", n, T=x.value, D=given)
                if isinstance(x, ast.Attribute) and x.attr == "get" and me.is_globals(x.value) and n.args:
                    x.value = expr("{" + ", ".join(f"{y!r}: {y}" for y in me.names_of(n, me.prefix(n.args[0]))) + "}", n)
                self.generic_visit(n)
                return n
        self.late, self.holders = [], {}
        funs = [(f.name, {ast.unparse(d).split(".")[-1] for d in f.decorator_list}) for c in ast.walk(self.module) if isinstance(c, ast.ClassDef) for f in c.body if isinstance(f, ast.FunctionDef)]
        given = {"property", "cached_property"}
        others = {name for name, how in funs if not how & given and not how & {"setter", "deleter"}} | {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)} | {n.target.id for n in ast.walk(self.module) if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)}
        self.handed = {name for name, how in funs if how & given} - others - {x for k in (str, list, dict, set, tuple, int, float) for x in dir(k)}
        Do().visit(self.module)
        i = next((i for i, s in enumerate(self.module.body) if isinstance(s, (ast.FunctionDef, ast.ClassDef))), 0)
        self.module.body[i:i] = self.holders.values()
        for c in self.late:
            f = c.name[4:]
            at = next((i for i, s in enumerate(self.module.body) if isinstance(s, ast.FunctionDef) and s.name == f), None)
            if at is None:
                raise Refused(c.lineno, "this use of cmp_to_key is not supported yet")
            if not any(isinstance(s, ast.ClassDef) and s.name == c.name for s in self.module.body):
                self.module.body.insert(at + 1, c)

    def enums(self, k):
        """The enumerations of the program that isinstance(x, Enum) asks for."""
        f = self.full(k) or ""
        if f not in ("enum.Enum", "enum.IntEnum", "enum.StrEnum", "enum.Flag", "enum.IntFlag"):
            return [k]
        asks = getattr(enum, f[5:])
        own = [c.name for c in self.module.body if isinstance(c, ast.ClassDef) and any(issubclass(b, asks) for b in (getattr(enum, (self.full(x) or "").removeprefix("enum."), None) for x in c.bases) if isinstance(b, type))]
        if not own:
            raise Refused(k.lineno, f"asking for {f[5:]} without such a class is not supported yet")
        return [ast.copy_location(ast.Name(c, ast.Load()), k) for c in own]

    def kind(self, k):
        """The compiler's own name of a library class that isinstance() or a pattern asks for."""
        f = self.full(k) or ""
        own = LIBRARY.get(f)
        return ast.copy_location(ast.Name(own, ast.Load()), k) if own else k

    def put(self, what, n):
        self.add(TEXT[what], n)
        return ast.copy_location(ast.Name({"Template": "Template_"}.get(what.split(".")[-1], what.split(".")[-1] + "_"), ast.Load()), n)

    def struct(self, f, n):
        """struct with a constant format of whole numbers and byte strings of known length."""
        import re
        form = self.text_of(n.args[0]) if n.args else ""
        form = form.replace(" ", "") if isinstance(form, str) else form
        if not isinstance(form, str) or not re.fullmatch(r"[<>!=](\d*[bBhHiIlLqQsx])+|(\d*[bBsx])+", form):
            raise Refused(n.lineno, "this struct format is not supported yet")
        native = form[0] not in "<>!="
        form = "=" + form if native else form
        order = "'little'" if form[0] in "<=" else "'big'"
        items = [(c, int(k or 1)) for k, c in re.findall(r"(\d*)([bBhHiIlLqQsx])", form[1:])]
        items = [x for c, k in items for x in ([(c, k)] if c in "sx" else [(c, SIZES[c])] * k)]
        total = sum(k for _, k in items)
        if f == "calcsize":
            return expr(str(total), n)
        self.add(ERROR, n)
        if f == "pack":
            if any(isinstance(a, ast.Starred) for a in n.args) or len(n.args) - 1 != sum(c != "x" for c, _ in items):
                raise Refused(n.lineno, "these arguments of struct.pack are not supported yet")
            self.add("def packed_(x, n, order, low, high, c):\n if not low <= x <= high: raise struct_error_({'b': 'byte', 'B': 'ubyte'}.get(c, c) + ' format requires ' + str(low) + ' <= number <= ' + str(high))\n return (x % 256 ** n).to_bytes(n, order)", n)
            out, i = [], 0
            for c, k in items:
                if c == "x":
                    out.append(repr(bytes(k)))
                    continue
                i += 1
                low, high = (0, 256 ** k - 1) if c.isupper() else (-(256 ** k // 2), 256 ** k // 2 - 1)
                out.append(f"A{i}[:{k}].ljust({k}, b'\\0')" if c == "s" else f"packed_(A{i}, {k}, {order}, {low}, {high}, {(c if native else repr(c))!r})")
            return expr(f"b''.join([{', '.join(out)}])" if len(out) != 1 else out[0], n, **{f"A{i}": a for i, a in enumerate(n.args)})
        out, at = [], 0
        for c, k in items:
            if c == "s":
                out.append(f"d_[{at}:{at + k}]")
            elif c != "x":
                out.append(f"int.from_bytes(d_[{at}:{at + k}], {order}, signed={c.islower()})")
            at += k
        name = "unpacked_" + "".join(str(ord(c)) for c in form) + "_"
        self.add(f"def {name}(d_):\n if len(d_) != {total}: raise struct_error_('unpack requires a buffer of {total} bytes')\n return ({', '.join(out)},)", n)
        call = lambda g, xs: ast.copy_location(ast.Call(ast.copy_location(ast.Name(g, ast.Load()), n), xs, []), n)
        given = [*n.args[1:], *(k.value for k in sorted(n.keywords, key=lambda k: k.arg or ""))]
        if any(isinstance(a, ast.Starred) for a in given) or any(k.arg not in ("buffer", "offset") for k in n.keywords) or len(given) not in (1, 2) or len(given) == 2 and f != "unpack_from":
            raise Refused(n.lineno, f"these arguments of struct.{f} are not supported yet")
        if f == "unpack_from":
            self.add(FROM, n)
            return call(name, [call("record_at_", [given[0], given[1] if len(given) > 1 else ast.copy_location(ast.Constant(0), n), ast.copy_location(ast.Constant(total), n)])])
        if f == "iter_unpack":
            self.add(f"def each_{name}(d_):\n if len(d_) % {total}: raise struct_error_('iterative unpacking requires a buffer of a multiple of {total} bytes')\n for i_ in range(0, len(d_), {total}): yield {name}(d_[i_:i_ + {total}])", n)
            return call("each_" + name, given)
        return call(name, given)
