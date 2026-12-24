"""Library features that can be written as ordinary Python before anything else looks at the program."""
import ast
import builtins
import inspect
import string

from library import placed
from idioms import LIBRARY
from types_ import Refused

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
        if s[-1] == "Z" or "+" in s[11:] or "-" in s[11:]:
            native_stop("time zones are not supported by the experiment")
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
TEXT |= {"difflib." + k: DIFF for k in ("SequenceMatcher", "get_close_matches", "unified_diff")}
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


def expr(text, at, **parts):
    e = placed(ast.parse(text, mode="eval").body, at)

    class Put(ast.NodeTransformer):
        def visit_Name(self, n):
            return parts.get(n.id, n)
    return Put().visit(e)


class Shims:
    def __init__(self, module):
        self.module, self.mods, self.froms = module, {}, {}
        for s in ast.walk(module):
            if isinstance(s, ast.Import):
                self.mods.update({a.asname or a.name: a.name for a in s.names})
            elif isinstance(s, ast.ImportFrom):
                self.froms.update({a.asname or a.name: f"{s.module}.{a.name}" for a in s.names})
        self.used, self.after = {}, []
        self.stored = {n.id for n in ast.walk(module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.arg for n in ast.walk(module) if isinstance(n, ast.arg)} | {n.name for n in ast.walk(module) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}

    def full(self, n):
        if isinstance(n, ast.Name):
            return None if n.id in self.stored else self.froms.get(n.id, n.id)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in self.mods and n.value.id not in self.stored:
            return f"{self.mods[n.value.id]}.{n.attr}"
        return None

    def run(self):
        self.nested()
        self.caches()
        self.unused_types()
        self.by_class()
        self.walk()
        done = {"inspect", "struct"} | ({"zlib"} if not any(isinstance(n, (ast.Name, ast.Attribute)) and (self.full(n) or "").startswith("zlib.") for n in ast.walk(self.module)) else set())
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
                s.body = [x for x in s.body if not (isinstance(x, (ast.Import, ast.ImportFrom)) and not x.names)] or [placed(ast.Pass(), s)] * (not isinstance(s, ast.Module))
        at = next((i for i, s in enumerate(self.module.body) if not (isinstance(s, (ast.Import, ast.ImportFrom)) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))), len(self.module.body))
        last = max((i for i, s in enumerate(self.module.body) if isinstance(s, ast.ClassDef)), default=-1) + 1
        self.module.body[last:last] = self.after
        self.module.body[at:at] = [placed(s, n) for text, n in self.used.items() for s in ast.parse(text).body]

    def add(self, text, n):
        self.used.setdefault(text, n)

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
        written = {}
        for n in ast.walk(self.module):
            k = n.id if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) else n.arg if isinstance(n, ast.arg) else None
            written[k] = written.get(k, 0) + 1
        if not any(isinstance(n, ast.Attribute) and n.attr in ("__name__", "__qualname__") for n in ast.walk(self.module)):
            for i, s in enumerate(self.module.body):
                if isinstance(s, ast.Assign) and isinstance(s.value, ast.Lambda) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and written[s.targets[0].id] == 1 and (s.value.args.defaults or s.value.args.kwonlyargs):
                    # f = lambda x, k=1: ... is a function with a name.
                    self.module.body[i] = ast.copy_location(ast.FunctionDef(s.targets[0].id, s.value.args, [ast.copy_location(ast.Return(s.value.body), s)], [], None, None, type_params=[]), s)

        class Do(ast.NodeTransformer):
            def visit_Subscript(self, n):
                self.generic_visit(n)
                if me.is_globals(n.value) and isinstance(n.ctx, ast.Load):
                    n.value = expr("{" + ", ".join(f"{x!r}: {x}" for x in me.names_of(n, me.prefix(n.slice))) + "}", n)
                return n

            def visit_Compare(self, n):
                self.generic_visit(n)
                if len(n.ops) == 1 and isinstance(n.ops[0], (ast.In, ast.NotIn)) and me.is_globals(n.comparators[0]):
                    n.comparators = [expr(repr(set(me.names_of(n, me.prefix(n.left)))), n)]
                return n

            def visit_comprehension(self, g):
                it = g.iter
                if isinstance(it, ast.Call) and me.full(it.func) == "dir" and len(it.args) == 1 and isinstance(it.args[0], ast.Name) and isinstance(g.target, ast.Name):
                    starts = [t for t in g.ifs if isinstance(t, ast.Call) and isinstance(t.func, ast.Attribute) and t.func.attr == "startswith" and ast.unparse(t.func.value) == g.target.id and len(t.args) == 1 and isinstance(t.args[0], ast.Constant) and isinstance(t.args[0].value, str)]
                    who = it.args[0].id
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
                self.generic_visit(n)
                if whole in TEXT and whole != "dataclasses.fields":
                    return me.put(whole, n)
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
                return me.put(me.full(n), n) if me.full(n) in TEXT and me.full(n) != "dataclasses.fields" and isinstance(n.ctx, ast.Load) else n

            def visit_MatchClass(self, n):
                self.generic_visit(n)
                n.cls = me.kind(n.cls)
                return n

            def visit_Call(self, n):
                f = me.full(n.func)
                if f == "isinstance" and len(n.args) == 2:
                    k = n.args[1]
                    n.args[1] = ast.copy_location(ast.Tuple([me.kind(x) for x in k.elts], ast.Load()), k) if isinstance(k, ast.Tuple) else me.kind(k)
                if f == "functools.cmp_to_key" and len(n.args) == 1 and id(n) not in keyed and isinstance(n.args[0], ast.Name):
                    k = n.args[0].id
                    me.late.append(placed(ast.parse(CMP.replace("Key_", f"Key_{k}").replace("F_(", f"{k}(")).body[0], n))
                    return expr(f"lambda x: Key_{k}(x)", n)
                if f in ("struct.pack", "struct.unpack", "struct.calcsize"):
                    self.generic_visit(n)
                    return me.struct(f[7:], n)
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
                    return expr("(" + "".join(f"Field_({s.target.id!r}, {ast.unparse(s.annotation)!r}), " for s in c.body if isinstance(s, ast.AnnAssign) and "ClassVar" not in ast.unparse(s.annotation)) + ")", n)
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
        self.late = []
        Do().visit(self.module)
        for c in self.late:
            f = c.name[4:]
            at = next((i for i, s in enumerate(self.module.body) if isinstance(s, ast.FunctionDef) and s.name == f), None)
            if at is None:
                raise Refused(c.lineno, "this use of cmp_to_key is not supported yet")
            if not any(isinstance(s, ast.ClassDef) and s.name == c.name for s in self.module.body):
                self.module.body.insert(at + 1, c)

    def kind(self, k):
        """The compiler's own name of a library class that isinstance() or a pattern asks for."""
        f = self.full(k) or ""
        own = LIBRARY.get(f)
        return ast.copy_location(ast.Name(own, ast.Load()), k) if own else k

    def put(self, what, n):
        self.add(TEXT[what], n)
        return ast.copy_location(ast.Name({"Template": "Template_"}.get(what.split(".")[1], what.split(".")[1] + "_"), ast.Load()), n)

    def struct(self, f, n):
        """struct with a constant format of whole numbers and byte strings of known length."""
        import re
        form = n.args[0].value if n.args and isinstance(n.args[0], ast.Constant) else ""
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
        self.add("class struct_error_(Exception): pass", n)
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
        return ast.copy_location(ast.Call(ast.copy_location(ast.Name(name, ast.Load()), n), n.args[1:], []), n)
