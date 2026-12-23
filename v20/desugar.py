"""Rewrite Python features into simpler Python before type inference.

This covers match statements, finally, caching decorators, class attributes, static methods, enumerations,
the operator module, and itertools functions, which are copied from the templates below for each use.
"""
import ast
import calendar
import copy
import string

from classes import Classes
from templates import BUFFER, MORE
from types_ import Refused

OPS = {"add": "a + b", "sub": "a - b", "mul": "a * b", "floordiv": "a // b", "truediv": "a / b", "mod": "a % b", "pow": "a ** b", "neg": "-a", "pos": "+a", "abs": "abs(a)",
       "and_": "a & b", "or_": "a | b", "xor": "a ^ b", "lshift": "a << b", "rshift": "a >> b", "invert": "~a", "not_": "not a", "truth": "bool(a)", "lt": "a < b", "le": "a <= b",
       "gt": "a > b", "ge": "a >= b", "eq": "a == b", "ne": "a != b", "contains": "b in a", "getitem": "a[b]", "concat": "a + b"}
TEMPLATES = """
def accumulate(xs):
    first = True
    for x in xs:
        if first:
            total = x
            first = False
        else:
            total = total + x
        yield total

def accumulate_2(xs, f):
    first = True
    for x in xs:
        if first:
            total = x
            first = False
        else:
            total = f(total, x)
        yield total

def accumulate_initial(xs, f, initial):
    total = initial
    yield total
    for x in xs:
        total = f(total, x)
        yield total

def from_iterable(xss):
    for xs in xss:
        for x in xs:
            yield x

def pairwise(xs):
    first = True
    for x in xs:
        if not first:
            yield (last, x)
        last = x
        first = False

def islice(xs, stop):
    n = 0
    if stop > 0:
        for x in xs:
            yield x
            n += 1
            if n >= stop:
                break

def islice_3(xs, start, stop):
    n = 0
    if stop is None or stop > 0:
        for x in xs:
            if n >= start and (stop is None or n < stop):
                yield x
            n += 1
            if stop is not None and n >= stop:
                break

def islice_4(xs, start, stop, step):
    n = 0
    if stop is None or stop > 0:
        for x in xs:
            if n >= start and (stop is None or n < stop) and (n - start) % step == 0:
                yield x
            n += 1
            if stop is not None and n >= stop:
                break

def count(n=0):
    while True:
        yield n
        n += 1

def count_2(n, step):
    while True:
        yield n
        n += step

def repeat(x):
    while True:
        yield x

def repeat_2(x, n):
    for _ in range(n):
        yield x

def cycle(xs):
    saved = []
    for x in xs:
        yield x
        saved.append(x)
    while saved:
        for x in saved:
            yield x

def takewhile(f, xs):
    for x in xs:
        if not f(x):
            break
        yield x

def dropwhile(f, xs):
    dropping = True
    for x in xs:
        if dropping and f(x):
            continue
        dropping = False
        yield x

def filterfalse(f, xs):
    for x in xs:
        if not f(x):
            yield x

def batched(xs, n):
    if n < 1:
        raise ValueError('n must be at least one')
    batch = []
    for x in xs:
        batch.append(x)
        if len(batch) == n:
            yield tuple(batch)
            batch = []
    if batch:
        yield tuple(batch)

def groupby(xs, f):
    group = []
    key = None
    for x in xs:
        new = f(x)
        if group and new != key:
            yield (key, group)
            group = []
        key = new
        group.append(x)
    if group:
        yield (key, group)

def zip_longest_2(xs, ys, fill):
    a, b = list(xs), list(ys)
    for i in range(max(len(a), len(b))):
        yield (a[i] if i < len(a) else fill, b[i] if i < len(b) else fill)

def permutations(xs):
    pool = tuple(xs)
    n = len(pool)
    order = list(range(n))
    left = list(range(n, 0, -1))
    yield tuple([pool[i] for i in order])
    while n:
        for i in reversed(range(n)):
            left[i] -= 1
            if left[i] == 0:
                order[i:] = order[i + 1:] + order[i:i + 1]
                left[i] = n - i
            else:
                j = left[i]
                order[i], order[n - j] = order[n - j], order[i]
                yield tuple([pool[i] for i in order])
                break
        else:
            return

def commonprefix(xs):
    if not xs:
        return ''
    low, high = min(xs), max(xs)
    for i, c in enumerate(low):
        if c != high[i]:
            return low[:i]
    return low

def reduce(f, xs):
    first = True
    for x in xs:
        if first:
            total = x
            first = False
        else:
            total = f(total, x)
    if first:
        raise TypeError('reduce() of empty iterable with no initial value')
    return total

def reduce_3(f, xs, total):
    for x in xs:
        total = f(total, x)
    return total
"""
TEMPLATES = {f.name: f for f in ast.parse(TEMPLATES + MORE).body}
BUILTINS = {"max": "max(a, b)", "min": "min(a, b)"} | {f: "{}(a)" for f in ("int", "str", "float", "bool", "len", "abs", "sum", "sorted", "list", "tuple", "set", "ord", "chr", "round", "repr")}
CALENDAR = {"day_name": list(calendar.day_name), "day_abbr": list(calendar.day_abbr), "month_name": list(calendar.month_name), "month_abbr": list(calendar.month_abbr)}
ERRORS = {"decimal": {"InvalidOperation", "DivisionByZero", "DecimalException"}, "statistics": {"StatisticsError"}}


def name(n, at, ctx=None):
    return ast.copy_location(ast.Name(n, ctx or ast.Load()), at)


def expr(text, at, **parts):
    """Parse an expression and replace some of its names by syntax trees."""
    class Fill(ast.NodeTransformer):
        def visit_Name(self, n):
            return copy.deepcopy(parts[n.id]) if n.id in parts else n
    e = Fill().visit(ast.parse(text, mode="eval").body)
    for n in ast.walk(e):
        n.lineno, n.col_offset = at.lineno, at.col_offset
    return e


def own(body):
    """Nodes of a function body, without nested functions."""
    todo = list(body)
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.Lambda, ast.ClassDef)):
            todo += ast.iter_child_nodes(n)


class Desugar(ast.NodeTransformer):
    def __init__(self, module):
        self.module, self.n, self.extra = module, 0, []
        self.mods, self.froms = {}, {}
        for s in ast.walk(module):
            if isinstance(s, ast.Import):
                for a in s.names:
                    name = a.name if a.asname else a.name.split(".")[0]
                    self.mods[a.asname or name] = name
            elif isinstance(s, ast.ImportFrom):
                for a in s.names:
                    self.froms[a.asname or a.name] = f"{s.module}.{a.name}"
        # A name that is also assigned somewhere may not mean the import.
        for n in ast.walk(module):
            taken = n.id if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) else n.arg if isinstance(n, ast.arg) else n.name if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else None
            self.mods.pop(taken, None), self.froms.pop(taken, None)
        self.n = 0
        self.tree = Classes(self)
        self.tree.run()
        module.subs = self.tree.subs
        self.classes = {c.name: c for c in module.body if isinstance(c, ast.ClassDef)}
        self.functions = {f.name for f in ast.walk(module) if isinstance(f, ast.FunctionDef)}
        methods = {id(f) for c in self.classes.values() for f in c.body}
        self.bound = {f.name for f in ast.walk(module) if isinstance(f, ast.FunctionDef) and id(f) not in methods} | {n.id for n in ast.walk(module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.arg for n in ast.walk(module) if isinstance(n, ast.arg)}
        self.shared, self.static, self.cls = {}, {}, None
        self.enums = {}
        # Whether type(x) is compared with classes held in variables. Then int in a table or argument means the class.
        kind = lambda x: isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "type"
        fixed = lambda x: kind(x) or isinstance(x, ast.Name) and (x.id in self.classes or x.id in dir(__import__("builtins"))) or isinstance(x, (ast.Tuple, ast.List, ast.Set)) and all(fixed(y) for y in x.elts)
        self.class_values = any(isinstance(n, ast.Compare) and any(kind(x) for x in [n.left, *n.comparators]) and not all(fixed(x) for x in [n.left, *n.comparators]) for n in ast.walk(module))
        self.caught = {h.name for h in ast.walk(module) if isinstance(h, ast.ExceptHandler) and h.name}
        self.find_writers()

    def run(self):
        # Point = namedtuple("Point", "x y") becomes a class.
        for i, s in enumerate(self.module.body):
            if isinstance(s, ast.Assign) and isinstance(s.value, ast.Call) and self.full(s.value.func) == "collections.namedtuple" and isinstance(s.targets[0], ast.Name):
                a = s.value.args
                if len(a) != 2 or s.value.keywords:
                    raise Refused(s.lineno, "this use of namedtuple is not supported yet")
                fields = a[1].value.replace(",", " ").split() if isinstance(a[1], ast.Constant) else [x.value for x in a[1].elts]
                c = ast.ClassDef(s.targets[0].id, [ast.Name("$namedtuple", ast.Load())], [], [ast.AnnAssign(name(f, s, ast.Store()), name("str", s), None, 1) for f in fields], [], type_params=[])
                for n in ast.walk(c):
                    n.lineno, n.col_offset = s.lineno, 0
                self.module.body[i] = self.classes[c.name] = c
        for c in list(self.classes.values()):
            self.members(c)
        body = []
        for s in self.module.body:
            out = self.visit(s)
            out = out if isinstance(out, list) else [out] if out is not None else []
            after = [x for a in getattr(s, "after", []) for x in (lambda r: r if isinstance(r, list) else [r])(self.visit(a))]
            body += getattr(s, "before", []) + out + after
        at = next((i for i, s in enumerate(body) if not (isinstance(s, ast.ImportFrom) and s.module == "__future__" or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))), 0)
        self.module.body = body[:at] + self.extra + body[at:]
        return self.module

    def fresh(self, base):
        self.n += 1
        return f"{base}${self.n}"

    def full(self, n):
        """The library name that an expression refers to."""
        if isinstance(n, ast.Name):
            return self.froms.get(n.id)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in self.mods:
            return f"{self.mods[n.value.id]}.{n.attr}"
        if isinstance(n, ast.Attribute):
            m = self.full(n.value)
            return m and f"{m}.{n.attr}"
        return None

    def only_fields(self, reader):
        """Do all uses of this DictReader's rows just read named fields? Then extra fields in a row can't be seen."""
        up = {id(c): n for n in ast.walk(self.module) for c in ast.iter_child_nodes(n)}
        uses = lambda name: [n for n in ast.walk(self.module) if isinstance(n, ast.Name) and n.id == name]
        sources, p = [reader], up.get(id(reader))
        if isinstance(p, ast.Assign) and len(p.targets) == 1 and isinstance(p.targets[0], ast.Name):
            sources = [n for n in uses(p.targets[0].id) if n is not p.targets[0]]
        rows = set()
        for x in sources:
            p = up.get(id(x))
            if not isinstance(p, (ast.For, ast.comprehension)) or p.iter is not x or not isinstance(p.target, ast.Name):
                return False
            rows.add(p.target.id)
        text = lambda x: isinstance(x, ast.Constant) and isinstance(x.value, str)

        def named(n):
            p = up[id(n)]
            if isinstance(p, ast.Attribute) and p.attr == "get":
                call = up[id(p)]
                return isinstance(call, ast.Call) and call.func is p and text(call.args[0])
            return isinstance(n.ctx, ast.Store) or isinstance(p, ast.Subscript) and p.value is n and text(p.slice)
        return all(named(n) for r in rows for n in uses(r))

    # ----- classes -----
    def members(self, c):
        """Move class attributes, static and class methods out of the class body."""
        bases = [self.full(b) or ast.unparse(b) for b in c.bases]
        deco = {(self.full(d.func if isinstance(d, ast.Call) else d) or ast.unparse(d)).split(".")[-1] for d in c.decorator_list}
        if bases in (["enum.Enum"], ["enum.IntEnum"], ["enum.StrEnum"], ["str", "enum.Enum"], ["int", "enum.Enum"]):
            return self.enum(c, "+".join(bases))
        data = "dataclass" in deco or bases in (["typing.NamedTuple"], ["$namedtuple"])
        c.before, c.after, body = [], [], []
        written = {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load)}
        for s in c.body:
            target = s.targets[0] if isinstance(s, ast.Assign) and len(s.targets) == 1 else s.target if isinstance(s, ast.AnnAssign) and s.value is not None else None
            constant = isinstance(target, ast.Name) and target.id != "__slots__" and (not data or isinstance(s, ast.Assign) or "ClassVar" in ast.unparse(s.annotation))
            if constant:
                if target.id in written and self.assigns(c, target.id):
                    raise Refused(s.lineno, "assigning to a class attribute through an object is not supported yet")
                if any(isinstance(n, ast.Attribute) and n.attr == target.id and isinstance(n.ctx, ast.Load) and not (isinstance(n.value, ast.Name) and n.value.id in ("self", "cls", *self.classes)) for n in ast.walk(self.module)):
                    # Read through an object whose class is not known here.
                    get = ast.parse(f"@property\ndef {target.id}(self): return C").body[0]
                    get.body[0].value = name(f"{c.name}${target.id}", s)
                    for x in ast.walk(get):
                        if "lineno" in x._attributes:
                            x.lineno, x.col_offset = s.lineno, 0
                    body.append(get)
                g = f"{c.name}${target.id}"
                self.shared[c.name, target.id] = g
                self.cls, self.selfname = c, None
                c.before.append(ast.copy_location(ast.Assign([name(g, s, ast.Store())], Local(self, c).visit(self.visit(s.value))), s))
                self.cls = None
                continue
            kinds = {ast.unparse(d) for d in getattr(s, "decorator_list", [])}
            if isinstance(s, ast.FunctionDef) and kinds & {"staticmethod", "classmethod"} and len(kinds) == 1:
                g = f"{c.name}${s.name}"
                self.static[c.name, s.name] = g
                s.name, s.decorator_list, s.cls_name = g, [], c.name
                if "classmethod" in kinds:
                    first = s.args.args.pop(0).arg
                    for n in ast.walk(s):
                        if isinstance(n, ast.Name) and n.id == first:
                            n.id = c.name
                c.after.append(s)
                continue
            body.append(s)
        c.body = body or [ast.copy_location(ast.Pass(), c)]

    def assigns(self, c, attr):
        """Whether attr may be assigned on an object of class c."""
        for k in self.classes.values():
            for n in ast.walk(k):
                if isinstance(n, ast.Attribute) and n.attr == attr and not isinstance(n.ctx, ast.Load):
                    if not (isinstance(n.value, ast.Name) and n.value.id == "self") or k is c:
                        return True
        inside = {id(n) for k in self.classes.values() for n in ast.walk(k)}
        return any(isinstance(n, ast.Attribute) and n.attr == attr and not isinstance(n.ctx, ast.Load) and id(n) not in inside for n in ast.walk(self.module))

    def enum(self, c, base):
        names, count, c.after, methods = [], 0, [], []
        for s in c.body:
            if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name):
                v = s.value
                if isinstance(v, ast.Call) and (self.full(v.func) == "enum.auto"):
                    v = ast.copy_location(ast.Constant(s.targets[0].id.lower() if base == "enum.StrEnum" else count + 1), v)
                count = v.value if isinstance(v, ast.Constant) and type(v.value) is int else count
                names.append(s.targets[0].id)
                g = f"{c.name}${names[-1]}"
                self.shared[c.name, names[-1]] = g
                c.after.append(ast.copy_location(ast.Assign([name(g, s, ast.Store())], ast.copy_location(ast.Call(name(c.name, s), [ast.copy_location(ast.Constant(names[-1]), s), v], []), s)), s))
            elif isinstance(s, ast.FunctionDef):
                methods.append(s)
            elif not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) or isinstance(s, ast.Pass)):
                raise Refused(s.lineno, "this enumeration body is not supported yet")
        given = {m.name for m in methods}
        values = [s.value for s in c.body if isinstance(s, ast.Assign)]
        if not names or given & {"__init__", "__new__", "_missing_", "_generate_next_value_"} or any(ast.unparse(x) == "staticmethod" or ast.unparse(x) == "classmethod" for m in methods for x in m.decorator_list):
            raise Refused(c.lineno, "this kind of enumeration is not supported yet")
        if len({ast.dump(v) for v in values}) < len(values) - sum(isinstance(v, ast.Call) for v in values):
            raise Refused(c.lineno, "two names for one enumeration value are not supported yet")
        find = {}
        for key, var, err in (("name", "x", "KeyError(x)"), ("value", "x", f"ValueError(f'{{x!r}} is not a valid {c.name}')")):
            find[key] = f"{c.name}$by_{key}"
            f = ast.parse(f"def f(x):\n for m in M:\n  if m.{key} == x: return m\n raise {err}").body[0]
            f.name, f.body[0].iter = find[key], ast.List([ast.Name(f"{c.name}${n}", ast.Load()) for n in names], ast.Load())
            for x in ast.walk(f):
                if "lineno" in x._attributes:
                    x.lineno, x.col_offset = c.lineno, 0
            self.extra.append(f)
        self.enums[c.name] = names
        c.bases = []
        new = ast.parse(f"class C:\n def __init__(self, name, value):\n  self.name = name\n  self.value = value\n def __str__(self):\n  return '{c.name}.' + self.name\n def __repr__(self):\n  return f'<{c.name}.{{self.name}}: {{self.value!r}}>'").body[0].body
        for n in new:
            for x in ast.walk(n):
                x.lineno, x.col_offset = c.lineno, 0
        text = ""
        if base != "enum.Enum":
            text = "def __str__(self):\n return str(self.value)\n"
            other = f"(o.value if isinstance(o, {c.name}) else o)"
            both = {"__eq__": "==", "__lt__": "<", "__le__": "<=", "__gt__": ">", "__ge__": ">="}
            kind = "int" if "int" in base.lower() else "str"
            text += "def __hash__(self):\n return self.value\n"
            if kind == "int":
                both.update({"__add__": "+", "__sub__": "-", "__mul__": "*", "__floordiv__": "//", "__mod__": "%", "__truediv__": "/", "__radd__": "+", "__rmul__": "*", "__rsub__": "-"})
            for m, op in both.items():
                a, b = ("o", "self.value") if m[2] == "r" else ("self.value", "o" if m in ("__rsub__",) else other)
                text += f"def {m}(self, o):\n return {a} {op} {b}\n"
            if base in ("str+enum.Enum", "int+enum.Enum"):
                text = text.replace("return str(self.value)", f"return '{c.name}.' + self.name")
        extra = ast.parse(text).body
        for n in extra:
            for x in ast.walk(n):
                x.lineno, x.col_offset = c.lineno, 0
        new = [n for n in new if n.name not in {x.name for x in extra}] + extra
        c.body = [n for n in new if n.name not in given] + methods

    def visit_ClassDef(self, c):
        self.cls = c
        c.body = [x for s in c.body for x in (lambda r: r if isinstance(r, list) else [r])(self.visit(s))]
        self.cls = None
        return c

    # ----- names and calls -----
    def value(self, x):
        """A builtin stored or passed as a value becomes a lambda."""
        if isinstance(x, ast.Name) and x.id in ("int", "str", "float", "bool", "list", "tuple", "dict", "set") and x.id not in self.bound and self.class_values:
            return ast.copy_location(ast.Call(name("native_cls", x), [ast.copy_location(ast.Constant(x.id), x)], []), x)
        if isinstance(x, ast.Name) and x.id in BUILTINS and x.id not in self.bound:
            return self.lam(BUILTINS[x.id].format(x.id), x)
        return x

    def visit_Dict(self, d):
        self.generic_visit(d)
        d.values = [self.value(v) for v in d.values]
        return d

    visit_Tuple = visit_List = lambda self, t: (self.generic_visit(t), setattr(t, "elts", [self.value(v) for v in t.elts] if isinstance(t.ctx, ast.Load) else t.elts), t)[2]

    def lam(self, text, at):
        used = {n.id for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Name)}
        return expr(f"lambda {', '.join(x for x in 'ab' if x in used)}: {text}", at)

    def library(self, n):
        m = self.full(n)
        if not m or not isinstance(n.ctx, ast.Load):
            return None
        mod, _, f = m.partition(".")
        if mod == "operator" and f in OPS:
            return self.lam(OPS[f], n)
        if mod == "string" and isinstance(getattr(string, f, None), str):
            return ast.copy_location(ast.Constant(getattr(string, f)), n)
        if mod == "decimal" and f.startswith("ROUND_"):
            return ast.copy_location(ast.Constant(f), n)
        if f in ERRORS.get(mod, ()):
            return name(f, n)
        if mod == "calendar" and f in CALENDAR:
            return ast.copy_location(ast.List([ast.copy_location(ast.Constant(x), n) for x in CALENDAR[f]], ast.Load()), n)
        if mod == "calendar" and f in ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"):
            return ast.copy_location(ast.Constant(int(getattr(calendar, f))), n)
        if m in ("json.JSONDecodeError", "json.decoder.JSONDecodeError"):
            return name("json.JSONDecodeError", n)
        if mod == "csv" and f == "Error":
            return name("csv.Error", n)
        return None

    def visit_Name(self, n):
        return self.library(n) or n

    def visit_Attribute(self, n):
        new = self.library(n)
        if new:
            return new
        if isinstance(n.value, ast.Name):
            c = n.value.id
            mine = self.cls is not None and c in ("self", "cls") and self.cls.name
            for k in (c, mine):
                g = self.shared.get((k, n.attr)) or self.static.get((k, n.attr))
                if g:
                    return name(g, n)
        self.generic_visit(n)
        return n

    def visit_arguments(self, a):
        # Annotations are not needed, and may name things this compiler does not know.
        for x in a.posonlyargs + a.args + a.kwonlyargs + [y for y in (a.vararg, a.kwarg) if y]:
            x.annotation = None
        a.defaults = [self.visit(d) for d in a.defaults]
        if self.cls is not None:
            a.defaults = [Local(self, self.cls).visit(d) for d in a.defaults]
        a.kw_defaults = [d and self.visit(d) for d in a.kw_defaults]
        return a

    def template(self, key, e, args, keywords=()):
        """Call a private copy of a library function written in Python."""
        f = copy.deepcopy(TEMPLATES[key]) if isinstance(key, str) else key
        f.name = self.fresh(f.name)
        for x in ast.walk(f):
            if hasattr(x, "lineno"):
                x.lineno, x.col_offset = e.lineno, e.col_offset
        self.extra.append(f)
        return ast.copy_location(ast.Call(name(f.name, e), [self.value(a) for a in args], list(keywords)), e)

    def pool(self, e, kind, n, outer):
        """itertools.product, combinations and permutations with a constant length, as nested loops."""
        idx = [f"i{i}" for i in range(n)]
        lines = [f"def {kind}({', '.join(outer)}):"]
        if kind == "product":
            lines += [f" p{i} = list({outer[i % len(outer)]})" for i in range(n)]
            for i in range(n):
                lines.append(" " * (i + 1) + f"for {idx[i]} in p{i}:")
            item = lambda i: idx[i]
        else:
            lines.append(" p = list(xs)")
            for i in range(n):
                start = "" if kind == "permutations" or i == 0 else idx[i - 1] + (" + 1, " if kind == "combinations" else ", ")
                lines.append(" " * (i + 1) + f"for {idx[i]} in range({start}len(p)):")
                if kind == "permutations" and i:
                    lines.append(" " * (i + 2) + f"if {' or '.join(f'{idx[i]} == {x}' for x in idx[:i])}: continue")
            item = lambda i: f"p[{idx[i]}]"
        lines.append(" " * (n + 1) + f"yield ({' '.join(item(i) + ',' for i in range(n))})")
        return ast.parse("\n".join(lines)).body[0]

    def visit_Call(self, e):
        m = self.full(e.func) or (e.func.id if isinstance(e.func, ast.Name) else "")
        if isinstance(e.func, ast.Name) and e.func.id in self.enums and len(e.args) == 1 and not e.keywords:
            return ast.copy_location(ast.Call(name(f"{e.func.id}$by_value", e), [self.visit(e.args[0])], []), e)
        if m != "isinstance":
            e.args = [self.members_of(x) for x in e.args]
        if m in ("sys.set_int_max_str_digits",):
            return ast.copy_location(ast.Constant(None), e)
        if m == "hasattr" and len(e.args) == 2 and isinstance(e.args[0], ast.Name) and self.mods.get(e.args[0].id) == "sys" and isinstance(e.args[1], ast.Constant):
            import sys
            return ast.copy_location(ast.Constant(hasattr(sys, e.args[1].value)), e)
        # Whole-input reads that go around the text layer.
        if isinstance(e.func, ast.Attribute) and e.func.attr == "decode" and isinstance(e.func.value, ast.Call) and ast.unparse(e.func.value.func) == "sys.stdin.buffer.read" and not e.func.value.args:
            opts = dict(zip(["encoding", "errors"], e.args)) | {k.arg: k.value for k in e.keywords}
            if all(isinstance(v, ast.Constant) for v in opts.values()) and set(opts) <= {"encoding", "errors"}:
                if "encoding" in opts and str(opts["encoding"].value).lower() == "utf-8-sig":
                    opts["encoding"] = ast.copy_location(ast.Constant("utf-8"), e)
                    return expr("x.removeprefix('\ufeff')", e, x=self.stdin(e, "$read", opts))
                return self.stdin(e, "$read", opts)
        if ast.unparse(e.func) in ("sys.stdin.reconfigure", "sys.stdout.reconfigure") and not e.args and all(isinstance(k.value, ast.Constant) for k in e.keywords):
            opts = {k.arg: k.value for k in e.keywords}
            if set(opts) <= {"encoding", "errors", "line_buffering", "newline"} and "newline" not in opts:
                return self.stdin(e, "$reconfigure", opts) if ".stdin." in ast.unparse(e.func) else ast.copy_location(ast.Constant(None), e)
        if m == "typing.cast" and len(e.args) == 2:
            return self.visit(e.args[1])
        fixed = m == "isinstance" and len(e.args) == 2 and isinstance(e.args[1], ast.Tuple) and list(e.args[1].elts)
        self.generic_visit(e)
        if fixed:
            # Here the names of builtin types are types, not functions.
            e.args[1].elts = [x if isinstance(x, ast.Name) else y for x, y in zip(fixed, e.args[1].elts)]
        if isinstance(e.func, ast.Name) and e.func.id in self.functions:
            e.args = [self.value(x) for x in e.args]
            for k in e.keywords:
                k.value = self.value(k.value)
        kw = {k.arg: k.value for k in e.keywords}
        a = e.args
        if m.startswith("operator."):
            f = m.split(".")[1]
            if f == "itemgetter" and a:
                get = [expr("x[i]", e, i=i) for i in a]
            elif f == "attrgetter" and a and all(isinstance(i, ast.Constant) for i in a):
                get = [expr("x." + i.value, e) for i in a]
            else:
                return e
            lam = expr("lambda x: 0", e)
            lam.body = get[0] if len(get) == 1 else ast.copy_location(ast.Tuple(get, ast.Load()), e)
            return lam
        if m == "isinstance" and len(a) == 2 and m not in self.bound:
            ks = a[1].elts if isinstance(a[1], ast.Tuple) else [a[1]]
            names = [None] if getattr(e, "exact", False) else [n for k in ks for n in (self.tree.subs.get(k.id, [k.id]) if isinstance(k, ast.Name) else [None])]
            if None not in names and len(names) > len(ks):
                a[1] = ast.copy_location(ast.Tuple([name(n, e) for n in dict.fromkeys(names)], ast.Load()), e)
            return e
        new = self.more(e, m, a, kw)
        if new is not None:
            return new
        if m == "csv.DictReader":
            e.fixed = self.only_fields(e)
            return e
        if m == "os.path.commonprefix":
            return self.template("commonprefix", e, a)
        if m == "functools.reduce" and not kw:
            return self.template("reduce" if len(a) == 2 else "reduce_3", e, a)
        if not m.startswith("itertools."):
            return e
        if m == "itertools.chain.from_iterable":
            return self.template("from_iterable", e, a)
        f = m.split(".")[1]
        if f == "chain":
            if any(isinstance(x, ast.Starred) for x in a):
                if len(a) == 1:
                    return self.template("from_iterable", e, [a[0].value])
                raise Refused(e.lineno, "this use of chain is not supported yet")
            ps = [f"xs{i}" for i in range(len(a))]
            text = f"def chain({', '.join(ps)}):\n" + "".join(f" for x in {p}:\n  yield x\n" for p in ps)
            return self.template(ast.parse(text).body[0], e, a) if a else e
        if f == "product":
            rep = kw.get("repeat")
            if set(kw) - {"repeat"} or rep and not isinstance(rep, ast.Constant) or not a or any(isinstance(x, ast.Starred) for x in a):
                raise Refused(e.lineno, "this use of product is not supported yet")
            ps = [f"xs{i}" for i in range(len(a))]
            return self.template(self.pool(e, f, len(a) * (rep.value if rep else 1), ps), e, a)
        if f in ("combinations", "permutations", "combinations_with_replacement"):
            r = a[1] if len(a) > 1 else kw.get("r")
            if r is None and f == "permutations":
                return self.template(f, e, a)
            if not isinstance(r, ast.Constant) or not 0 < r.value < 9:
                raise Refused(e.lineno, f"{f} needs a constant length for now")
            return self.template(self.pool(e, f, r.value, ["xs"]), e, a[:1])
        if f == "accumulate":
            func = a[1] if len(a) > 1 else kw.get("func")
            if "initial" in kw:
                return self.template("accumulate_initial", e, [a[0], func or self.lam("a + b", e), kw["initial"]])
            return self.template("accumulate_2", e, [a[0], func]) if func is not None else self.template(f, e, a)
        if f == "groupby":
            return self.template(f, e, [a[0], a[1] if len(a) > 1 else kw.get("key") or expr("lambda x: x", e)])
        if f == "starmap" and len(a) == 2:
            n = self.arity(a[0])
            if n and isinstance(a[0], ast.Name) and a[0].id in self.functions:
                return self.template(ast.parse(f"def starmap(xs):\n for t in xs:\n  yield {a[0].id}(" + ", ".join(f"t[{i}]" for i in range(n)) + ")").body[0], e, a[1:])
            if n:
                return self.template(ast.parse("def starmap(f, xs):\n for " + ", ".join("abcdefgh"[:n]) + ("," if n == 1 else "") + " in xs:\n  yield f(" + ", ".join("abcdefgh"[:n]) + ")").body[0], e, a)
        if f == "zip_longest" and len(a) in (3, 4) and not any(isinstance(x, ast.Starred) for x in a):
            q = range(len(a))
            text = f"def zip_longest({', '.join(f'x{i}' for i in q)}, fill):\n" + "".join(f" l{i} = list(x{i})\n" for i in q) + f" for i in range(max({', '.join(f'len(l{i})' for i in q)})):\n  yield ({', '.join(f'l{i}[i] if i < len(l{i}) else fill' for i in q)})"
            return self.template(ast.parse(text).body[0], e, [*a, kw.get("fillvalue") or ast.copy_location(ast.Constant(None), e)])
        if f == "compress" and len(a) == 2 and not kw:
            return self.template(f, e, a)
        if f == "zip_longest" and len(a) == 2:
            return self.template("zip_longest_2", e, [*a, kw.get("fillvalue") or ast.copy_location(ast.Constant(None), e)])
        key = f if len(a) < 2 or f in ("takewhile", "dropwhile", "filterfalse", "batched") or (f == "islice" and len(a) == 2) else f"{f}_{len(a)}"
        if key in TEMPLATES and not kw:
            return self.template(key, e, a)
        raise Refused(e.lineno, f"{m} is not supported yet")

    def arity(self, f):
        if isinstance(f, ast.Lambda):
            return len(f.args.args)
        if isinstance(f, ast.Name) and f.id in self.functions:
            return next((len(g.args.args) - len(g.args.defaults) for g in ast.walk(self.module) if isinstance(g, ast.FunctionDef) and g.name == f.id), None)
        return 2 if isinstance(f, ast.Name) and f.id in ("max", "min", "pow", "divmod") else None

    def more(self, e, m, a, kw):
        """Library functions that are written in Python, in templates.py, or that reduce to simpler calls."""
        const = lambda x: ast.copy_location(ast.Constant(x), e)
        opts = lambda names, *defaults: [kw.get(n) or const(d) for n, d in zip(names.split(), defaults)] if not set(kw) - set(names.split()) else None
        native = lambda f, *xs: ast.copy_location(ast.Call(name(f, e), list(xs), []), e)
        if any(isinstance(x, ast.Starred) for x in a) and m not in ("heapq.merge",) and not (isinstance(e.func, ast.Attribute) and e.func.attr in ("union", "intersection")):
            return None
        if m in ("math.gcd", "math.lcm") and len(a) > 2 and not kw:
            out = a[0]
            for x in a[1:]:
                out = ast.copy_location(ast.Call(e.func, [out, x], []), e)
            return out
        if m == "math.isclose" and len(a) == 2:
            o = opts("rel_tol abs_tol", 1e-9, 0.0)
            return self.template("isclose", e, [*a, *o])
        if m == "heapq.merge" and a and not set(kw) - {"key"}:
            xs = a[0].value if len(a) == 1 and isinstance(a[0], ast.Starred) else ast.copy_location(ast.List(a, ast.Load()), e)
            return self.template("heap_merge", e, [xs, kw.get("key") or expr("lambda x: x", e)]) if not any(isinstance(x, ast.Starred) for x in a) or len(a) == 1 else None
        if m in ("bisect.bisect_left", "bisect.bisect_right", "bisect.bisect", "bisect.insort", "bisect.insort_right") and set(kw) == {"key"} and len(a) == 2:
            return self.template({"bisect_left": "bisect_left_key", "insort": "insort_key", "insort_right": "insort_key"}.get(m[7:], "bisect_right_key"), e, [*a, kw["key"]])
        if (m == "sorted" and m not in self.bound and len(a) == 1) and isinstance(kw.get("key"), ast.Call) and self.full(kw["key"].func) == "functools.cmp_to_key":
            out = self.template("sorted_cmp", e, [a[0], kw["key"].args[0]])
            if "reverse" in kw:
                raise Refused(e.lineno, "reverse with cmp_to_key is not supported yet")
            return out
        if m == "functools.partial" and a:
            f, given = a[0], a[1:]
            if isinstance(f, ast.Name) and f.id in self.functions and all(isinstance(x, (ast.Constant, ast.Name)) for x in [*given, *kw.values()]):
                g = next(g for g in ast.walk(self.module) if isinstance(g, ast.FunctionDef) and g.name == f.id)
                rest = [x.arg for x in g.args.args[len(given):] if x.arg not in kw]
                last = len(rest) - max(0, len(g.args.defaults) - sum(1 for k in kw if k in [x.arg for x in g.args.args[len(g.args.args) - len(g.args.defaults):]]))
                lam = expr(f"lambda {', '.join('p_' + r for r in rest[:last])}: 0", e)
                lam.body = ast.copy_location(ast.Call(f, [*given], [*e.keywords, *(ast.copy_location(ast.keyword(r, name("p_" + r, e)), e) for r in rest[:last])]), e)
                return lam
            if isinstance(f, ast.Name) and f.id == "int" and f.id not in self.bound and set(kw) == {"base"}:
                return expr("lambda a: int(a, b)", e, b=kw["base"])
            if isinstance(f, ast.Name) and f.id in ("pow", "max", "min") and f.id not in self.bound and len(given) == 1 and isinstance(given[0], (ast.Constant, ast.Name)) and not kw:
                return expr("lambda a: f(b, a)", e, f=f, b=given[0])
        if m == "copy.copy" and len(a) == 1:
            return native("native_copy", a[0])
        if m == "copy.deepcopy" and len(a) == 1:
            return native("native_deepcopy", a[0])
        if m in ("textwrap.wrap", "textwrap.fill") and 1 <= len(a) <= 2:
            o = opts("width initial_indent subsequent_indent break_long_words break_on_hyphens", 70, "", "", True, True)
            if o is None or not isinstance(o[4], ast.Constant):
                raise Refused(e.lineno, "these textwrap options are not supported yet")
            if len(a) > 1:
                o[0] = a[1]
            out = self.template("wrap", e, [a[0], *o])
            return out if m.endswith("wrap") else ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(const("\n"), "join", ast.Load()), e), [out], []), e)
        if m == "textwrap.shorten" and 1 <= len(a) <= 2 and not set(kw) - {"width", "placeholder"}:
            return self.template("shorten", e, [a[0], a[1] if len(a) > 1 else kw["width"], kw.get("placeholder") or const(" [...]")])
        if m in ("textwrap.dedent", "textwrap.indent") and not kw and len(a) == (1 if m.endswith("dedent") else 2):
            return self.template(m[9:], e, a)
        if m == "shlex.split" and len(a) == 1 and not set(kw) - {"comments"}:
            return self.template("shell_split", e, [a[0], kw.get("comments") or const(False)])
        if m == "shlex.quote":
            return self.template("shell_quote", e, a)
        if m == "shlex.join" and len(a) == 1:
            f = copy.deepcopy(TEMPLATES["shell_quote"])
            q = self.template(f, e, [name("w_", e)])
            return expr("' '.join([Q for w_ in X])", e, Q=q, X=a[0])
        if m in ("calendar.isleap", "calendar.monthrange") and not kw:
            return self.template(m[9:], e, a)
        if m in ("json.loads", "json.load") and len(a) == 1 and not kw:
            x = a[0]
            if m == "json.load":
                if ast.unparse(x) != "sys.stdin":
                    raise Refused(e.lineno, "json.load is only supported on sys.stdin")
                x = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(x, "read", ast.Load()), e), [], []), e)
            return native("native_loads", x)
        if m in ("json.dumps", "json.dump") and not set(kw) - {"sort_keys", "indent", "separators", "ensure_ascii"} and len(a) == (1 if m == "json.dumps" else 2):
            sep = kw.get("separators")
            if sep is not None and not (isinstance(sep, ast.Tuple) and all(isinstance(x, ast.Constant) for x in sep.elts)) or any(not isinstance(v, ast.Constant) for k, v in kw.items() if k != "separators"):
                raise Refused(e.lineno, "json options need constant values")
            ind = kw["indent"].value if "indent" in kw else None
            item, key = [x.value for x in sep.elts] if sep is not None else (", " if ind is None else ",", ": ")
            pad = " " * ind if isinstance(ind, int) else ind
            out = native("native_dumps", a[0], const(item), const(key), const(pad), const(bool("sort_keys" in kw and kw["sort_keys"].value)), const("ensure_ascii" not in kw or bool(kw["ensure_ascii"].value)))
            return out if m == "json.dumps" else ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(a[1], "write", ast.Load()), e), [out], []), e)
        if m in ("time.time", "time.perf_counter", "time.monotonic", "time.process_time") and not a:
            return native("native_now" if m == "time.time" else "native_clock")
        if m == "io.StringIO" and not a and not kw:
            c = "$Buffer"
            if c not in self.classes:
                b = ast.parse(BUFFER).body[0]
                b.name = c
                for x in ast.walk(b):
                    if hasattr(x, "lineno"):
                        x.lineno, x.col_offset = e.lineno, 0
                self.classes[c] = b
                self.extra.append(b)
            return ast.copy_location(ast.Call(name(c, e), [], []), e)
        f = e.func
        if isinstance(f, ast.Name) and f.id == "len" and f.id not in self.bound and len(a) == 1 and isinstance(a[0], ast.Call) and isinstance(a[0].func, ast.Attribute) and a[0].func.attr == "encode" and (not a[0].args or isinstance(a[0].args[0], ast.Constant) and str(a[0].args[0].value).lower() in ("utf-8", "utf8")) and not a[0].keywords:
            return native("native_bytelen", a[0].func.value)
        if isinstance(f, ast.Name) and f.id == "print" and f.id not in self.bound and "file" in kw and ast.unparse(kw["file"]) not in ("sys.stdout", "sys.stderr"):
            # Printing to an object with a write method.
            if not set(kw) - {"file", "sep", "end"}:
                parts = [expr("str(x)", e, x=x) for x in a]
                text = expr("s.join(xs) + t", e, s=kw.get("sep") or const(" "), xs=ast.copy_location(ast.List(parts, ast.Load()), e), t=kw.get("end") or const("\n"))
                return ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(kw["file"], "write", ast.Load()), e), [text], []), e)
        if not isinstance(f, ast.Attribute):
            return None
        if ast.unparse(f.value) == "str" and f.attr == "maketrans":
            return native("native_maketrans", *a, *([const("")] if len(a) == 2 else [])) if len(a) in (2, 3) else self.template("maketrans_dict", e, a)
        if ast.unparse(f) == "sys.stdout.writelines" and len(a) == 1:
            return expr("sys_write(''.join(x))", e, sys_write=ast.copy_location(ast.Attribute(f.value, "write", ast.Load()), e), x=a[0])
        if f.attr in ("union", "intersection") and not kw:
            if isinstance(f.value, ast.Name) and f.value.id == "set" and "set" not in self.bound:
                xs = a[0].value if len(a) == 1 and isinstance(a[0], ast.Starred) else ast.copy_location(ast.List(a, ast.Load()), e) if not any(isinstance(x, ast.Starred) for x in a) else None
                if xs is not None:
                    return self.template("intersection", e, [xs]) if f.attr == "intersection" else self.template("union", e, [ast.copy_location(ast.List([], ast.Load()), e), xs])
            elif f.attr == "union" and (len(a) > 1 or a and isinstance(a[0], ast.Starred)):
                xs = a[0].value if len(a) == 1 else ast.copy_location(ast.List(a, ast.Load()), e) if not any(isinstance(x, ast.Starred) for x in a) else None
                if xs is not None:
                    return self.template("union", e, [f.value, xs])
        if (f.attr, len(a)) in (("elements", 0), ("subtract", 1)) and not kw and not any(f.attr in [x.name for x in c.body if isinstance(x, ast.FunctionDef)] for c in self.classes.values()):
            return self.template(f.attr, e, [f.value, *a])
        w = self.writers.get(f.value.id) if isinstance(f.value, ast.Name) else None
        if w and len(a) == 1 or w and f.attr == "writeheader":
            out, delim, end, fields, fill = w
            row = a[0] if a else fields
            put = lambda r: ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(copy.deepcopy(out), "write", ast.Load()), e), [native("native_csvrow", r, const(delim), const(end))], []), e)
            if fields is not None and f.attr != "writeheader":
                one = lambda r: self.template("dict_row", e, [r, copy.deepcopy(fields), const(fill)])
            else:
                one = lambda r: r
            if f.attr in ("writerow", "writeheader"):
                return put(one(row))
            if f.attr == "writerows":
                return expr("[P for r_ in X]", e, P=put(one(name("r_", e))), X=row)
        return None

    def find_writers(self):
        """Names bound once to a csv writer; their methods become plain writes."""
        self.writers = {}
        stores = [n.id for n in ast.walk(self.module) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]

        class Drop(ast.NodeTransformer):
            def visit_Assign(this, s):
                v, t = s.value, s.targets[0]
                m = self.full(v.func) if isinstance(v, ast.Call) else None
                if m not in ("csv.writer", "csv.DictWriter") or not isinstance(t, ast.Name) or stores.count(t.id) != 1 or not v.args:
                    return s
                kw = {k.arg: k.value for k in v.keywords}
                fields = (v.args[1] if len(v.args) > 1 else kw.pop("fieldnames", None)) if m == "csv.DictWriter" else None
                if set(kw) - {"delimiter", "lineterminator", "restval"} or any(not isinstance(x, ast.Constant) for x in kw.values()) or m == "csv.DictWriter" and fields is None or not isinstance(v.args[0], (ast.Name, ast.Attribute)):
                    raise Refused(s.lineno, "this csv writer is not supported yet")
                val = lambda k, d: kw[k].value if k in kw else d
                self.writers[t.id] = v.args[0], val("delimiter", ","), val("lineterminator", "\r\n"), None, val("restval", "")
                if fields is None:
                    return ast.copy_location(ast.Pass(), s)
                f = t.id + "$fields"
                self.writers[t.id] = *self.writers[t.id][:3], name(f, s), val("restval", "")
                return ast.copy_location(ast.Assign([name(f, s, ast.Store())], ast.copy_location(ast.Call(name("list", s), [fields], []), s)), s)
        Drop().visit(self.module)

    def stdin(self, e, f, opts):
        enc, bad = (opts[k].value if k in opts else None for k in ("encoding", "errors"))
        if bad == "surrogateescape":
            bad = None  # input that is not UTF-8 stops the program
        if (enc or "utf-8").lower().replace("_", "-") not in ("utf-8", "utf8") or bad not in (None, "strict", "replace", "ignore"):
            raise Refused(e.lineno, "this input encoding is not supported yet")
        return ast.copy_location(ast.Call(
            ast.copy_location(ast.Attribute(expr("sys.stdin", e, sys=e.func.value.value if f == "$reconfigure" else e.func.value.func.value.value.value), f, ast.Load()), e), [ast.copy_location(ast.Constant({"replace": 1, "ignore": 2}.get(bad, 0)), e)], []), e)

    # ----- statements -----
    def visit_Import(self, s):
        return s

    def visit_AnnAssign(self, s):
        if s.value is not None:
            s.value = self.visit(s.value)
        s.target = self.visit(s.target)
        return s

    def members_of(self, x):
        """An enumeration used as a collection."""
        if isinstance(x, ast.Name) and x.id in self.enums:
            return ast.copy_location(ast.List([name(f"{x.id}${n}", x) for n in self.enums[x.id]], ast.Load()), x)
        return x

    def visit_For(self, s):
        s.iter = self.members_of(s.iter)
        self.generic_visit(s)
        return s

    def visit_comprehension(self, s):
        s.iter = self.members_of(s.iter)
        self.generic_visit(s)
        return s

    def visit_Subscript(self, n):
        if isinstance(n.value, ast.Name) and n.value.id in self.enums and isinstance(n.ctx, ast.Load):
            return ast.copy_location(ast.Call(name(f"{n.value.id}$by_name", n), [self.visit(n.slice)], []), n)
        # The value an exception was made with: e.args[0].
        self.generic_visit(n)
        if isinstance(n.value, ast.Attribute) and n.value.attr == "args" and isinstance(n.slice, ast.Constant) and n.slice.value == 0 and isinstance(n.value.value, ast.Name) and n.value.value.id in self.caught:
            return ast.copy_location(ast.Call(name("native_excarg", n), [n.value.value], []), n)
        return n

    def visit_Compare(self, n):
        """type(x) is C compares the names of the types."""
        kind = lambda x: isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "type" and "type" not in self.bound and len(x.args) == 1
        xs = [n.left, *n.comparators]
        if len(xs) == 2 and any(kind(x) for x in xs) and isinstance(n.ops[0], (ast.Is, ast.IsNot, ast.Eq, ast.NotEq, ast.In, ast.NotIn)):
            known = {"int", "str", "float", "bool", "list", "dict", "set", "tuple", "frozenset"} - self.bound | set(self.classes)
            t, k, op = n.left, n.comparators[0], type(n.ops[0])
            ks = k.elts if isinstance(k, (ast.Tuple, ast.Set, ast.List)) and op in (ast.In, ast.NotIn) else [k] if op not in (ast.In, ast.NotIn) else []
            if kind(t) and ks and all(isinstance(x, ast.Name) and x.id in known - {"frozenset"} for x in ks):
                # Exactly these classes, which also says what the value is afterwards.
                self.generic_visit(t)
                test = ast.copy_location(ast.Call(name("isinstance", n), [t.args[0], ast.copy_location(ast.Tuple(ks, ast.Load()), n)], []), n)
                test.exact = True
                return ast.copy_location(ast.UnaryOp(ast.Not(), test), n) if op in (ast.IsNot, ast.NotEq, ast.NotIn) else test
            if len([x for x in xs if kind(x)]) == 1 and not any(isinstance(x, ast.Tuple) and all(isinstance(y, ast.Name) and y.id in known for y in x.elts) for x in xs):
                # A class held in a variable.
                self.generic_visit(n)
                n.ops = [{ast.Is: ast.Eq, ast.IsNot: ast.NotEq}.get(op, op)()]
                return n
            text = lambda x: ast.copy_location(ast.Constant(x.id), x) if isinstance(x, ast.Name) and x.id in known else ast.copy_location(ast.Attribute(x, "__name__", ast.Load()), x) if kind(x) else ast.copy_location(ast.Tuple([text(y) for y in x.elts], ast.Load()), x) if isinstance(x, ast.Tuple) else x
            n.left, n.comparators = text(n.left), [text(n.comparators[0])]
            n.ops = [{ast.Is: ast.Eq, ast.IsNot: ast.NotEq}.get(type(n.ops[0]), type(n.ops[0]))()]
        self.generic_visit(n)
        if self.class_values:
            n.left, n.comparators = self.value(n.left), [self.value(x) for x in n.comparators]
        return n

    def visit_Expr(self, s):
        c = s.value
        if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "sort" and not c.args and len(c.keywords) == 1 and c.keywords[0].arg == "key" and isinstance(c.keywords[0].value, ast.Call) and self.full(c.keywords[0].value.func) == "functools.cmp_to_key":
            new = expr("sorted(x, key=k)", s, x=c.func.value, k=c.keywords[0].value)
            t = ast.copy_location(ast.Subscript(c.func.value, ast.copy_location(ast.Slice(), s), ast.Store()), s)
            return self.visit(ast.copy_location(ast.Assign([t], new), s))
        if isinstance(s.value, ast.YieldFrom):
            x = self.fresh("item")
            out = ast.For(name(x, s, ast.Store()), s.value.value, [ast.copy_location(ast.Expr(ast.copy_location(ast.Yield(name(x, s)), s)), s)], [], None)
            return self.visit(ast.copy_location(out, s))
        self.generic_visit(s)
        return s

    def visit_FunctionDef(self, f):
        f.returns = None
        keep, self.cls = self.cls, self.classes.get(getattr(f, "cls_name", None)) or self.cls
        cache = [d for d in f.decorator_list if (self.full(d.func if isinstance(d, ast.Call) else d) or "") in ("functools.cache", "functools.lru_cache")]
        f.args = self.visit(f.args)
        f.body = [x for s in f.body for x in (lambda r: r if isinstance(r, list) else [r])(self.visit(s))]
        self.cls = keep
        if not cache:
            return f
        d = cache[0]
        size = (d.args + [k.value for k in d.keywords]) if isinstance(d, ast.Call) else []
        ps = [a.arg for a in f.args.args]
        if len(f.decorator_list) != 1 or len(ps) != len(f.args.args + f.args.kwonlyargs + f.args.posonlyargs) or f.args.defaults or keep is not None or not ps or any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == f.name for n in ast.walk(self.module)):
            raise Refused(f.lineno, "this cached function is not supported yet")
        # A bounded cache only changes how often the function runs, unless running it has effects.
        memo, raw = f.name + "$memo", f.name + "$raw"
        key = ps[0] if len(ps) == 1 else f"({', '.join(ps)})"
        new = ast.parse(f"M = {{}}\ndef F({', '.join(ps)}):\n key = {key}\n if key in M: return M[key]\n result = R({', '.join(ps)})\n M[key] = result\n return result").body
        for s in new:
            for x in ast.walk(s):
                if isinstance(x, ast.Name):
                    x.id = {"M": memo, "R": raw}.get(x.id, x.id)
                if hasattr(x, "lineno"):
                    x.lineno, x.col_offset = f.lineno, f.col_offset
        new[1].name, f.name, f.decorator_list = f.name, raw, []
        return [new[0], f, new[1]]

    def visit_Try(self, s):
        self.generic_visit(s)
        if not s.finalbody:
            return s
        last, s.finalbody = s.finalbody, []
        from rewrites import contain, leaves
        if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in own(s.body + s.orelse + [x for h in s.handlers for x in h.body])):
            raise Refused(s.lineno, "yield inside a try block that has finally is not supported yet")
        if leaves(last):
            raise Refused(s.lineno, "leaving a finally block is not supported yet")
        inner, after = contain([s] if s.handlers else s.body, self.fresh, s)
        again = ast.copy_location(ast.Raise(), s)
        h = ast.copy_location(ast.ExceptHandler(None, None, copy.deepcopy(last) + [again]), s)
        return [ast.copy_location(ast.Try(inner, [h], [], []), s), *last, *after]

    visit_TryStar = None

    def visit_Match(self, m):
        captured = {n.name for c in m.cases for n in ast.walk(c.pattern) if isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name} | {n.rest for c in m.cases for n in ast.walk(c.pattern) if isinstance(n, ast.MatchMapping) and n.rest}
        out, subject = [], self.visit(m.subject)
        if not isinstance(subject, ast.Name) or subject.id in captured:
            t = self.fresh("match")
            out.append(ast.copy_location(ast.Assign([name(t, m, ast.Store())], subject), m))
            subject = name(t, m)
        first = last = None
        cases = []
        for c in m.cases:
            if isinstance(c.pattern, ast.MatchOr) and any(isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name for n in ast.walk(c.pattern)):
                cases += [ast.match_case(p, copy.deepcopy(c.guard), copy.deepcopy(c.body)) for p in c.pattern.patterns]
            else:
                cases.append(c)
        m.cases = cases
        for c in cases:
            tests, binds = [], []
            self.pattern(c.pattern, subject, tests, binds)
            at = c.pattern
            if c.guard:
                if binds:
                    self.guarded(m, c, {n for n, _ in binds})

                class Put(ast.NodeTransformer):
                    def visit_Name(self, n):
                        return copy.deepcopy(dict(binds)[n.id]) if n.id in dict(binds) and isinstance(n.ctx, ast.Load) else n
                tests.append(Put().visit(self.visit(c.guard)))
            body = [ast.copy_location(ast.Assign([name(n, at, ast.Store())], v), at) for n, v in binds]
            for s in c.body:
                r = self.visit(s)
                body += r if isinstance(r, list) else [r]
            if not tests:
                if last is None:
                    return out + body
                last.orelse = body
                return [*out, first]
            test = tests[0] if len(tests) == 1 else ast.copy_location(ast.BoolOp(ast.And(), tests), at)
            new = ast.copy_location(ast.If(test, body, []), at)
            if last is None:
                first = new
            else:
                last.orelse = [new]
            last = new
        return [*out, first]

    def guarded(self, m, c, names):
        """Names bound by a pattern whose guard fails keep their value in Python; here they do not."""
        inside = {id(n) for x in [c.guard, *c.body] for n in ast.walk(x)}
        rebound = {id(n) for d in m.cases if d is not c for b in [{x.name for x in ast.walk(d.pattern) if isinstance(x, (ast.MatchAs, ast.MatchStar))}] for x in [d.guard, *d.body] if x for n in ast.walk(x) if isinstance(n, ast.Name) and n.id in b}
        f = next((f for f in ast.walk(self.module) if isinstance(f, ast.FunctionDef) and any(x is m for x in ast.walk(f))), self.module)
        if any(isinstance(n, ast.Name) and n.id in names and isinstance(n.ctx, ast.Load) and id(n) not in inside | rebound for n in ast.walk(f)):
            raise Refused(c.pattern.lineno, "a name from a guarded pattern is also used elsewhere; this is not supported yet")

    def pattern(self, p, x, tests, binds):
        """Add the tests that p makes on expression x, and the names it binds."""
        T = ast
        if isinstance(p, T.MatchValue):
            tests.append(expr("x == y", p, x=x, y=self.visit(p.value)))
        elif isinstance(p, T.MatchSingleton):
            tests.append(expr("x is y", p, x=x, y=ast.Constant(p.value)))
        elif isinstance(p, T.MatchAs):
            if p.pattern:
                self.pattern(p.pattern, x, tests, binds)
            if p.name:
                binds.append((p.name, expr("x", p, x=x)))
        elif isinstance(p, T.MatchOr):
            alts = []
            for q in p.patterns:
                t, b = [], []
                self.pattern(q, x, t, b)
                if b or not t:
                    raise Refused(p.lineno, "names inside | patterns are not supported yet")
                alts.append(t[0] if len(t) == 1 else ast.copy_location(ast.BoolOp(ast.And(), t), q))
            tests.append(ast.copy_location(ast.BoolOp(ast.Or(), alts), p))
        elif isinstance(p, T.MatchSequence):
            star = next((i for i, q in enumerate(p.patterns) if isinstance(q, T.MatchStar)), None)
            n = len(p.patterns)
            tests.append(expr("isinstance(x, (list, tuple))", p, x=x))
            tests.append(expr(f"len(x) == {n}" if star is None else f"len(x) >= {n - 1}", p, x=x))
            for i, q in enumerate(p.patterns):
                if i == star:
                    if q.name:
                        binds.append((q.name, expr(f"list(x[{i}:{'' if i == n - 1 else i + 1 - n}])", p, x=x)))
                else:
                    self.pattern(q, expr(f"x[{i if star is None or i < star else i - n}]", p, x=x), tests, binds)
        elif isinstance(p, T.MatchClass):
            c = ast.unparse(p.cls)
            tests.append(self.visit(expr("isinstance(x, y)", p, x=x, y=p.cls)))
            if c in ("int", "str", "float", "bool", "list", "tuple", "dict", "set"):
                if len(p.patterns) == 1:
                    self.pattern(p.patterns[0], x, tests, binds)
                elif p.patterns:
                    raise Refused(p.lineno, "this class pattern is not supported yet")
            else:
                if c not in self.classes:
                    raise Refused(p.lineno, "this class pattern is not supported yet")
                fields = [s.target.id for s in self.classes[c].body if isinstance(s, ast.AnnAssign)]
                for f, q in [*zip(fields, p.patterns), *zip(p.kwd_attrs, p.kwd_patterns)]:
                    self.pattern(q, expr("x." + f, p, x=x), tests, binds)
        else:
            raise Refused(p.lineno, "this pattern is not supported yet")


class Local(ast.NodeTransformer):
    """Inside a class body, a bare name may refer to an earlier class attribute."""

    def __init__(self, d, c):
        self.d, self.c = d, c

    def visit_Name(self, n):
        g = self.d.shared.get((self.c.name, n.id))
        return name(g, n) if g else n
