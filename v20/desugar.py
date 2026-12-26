"""Rewrite Python features into simpler Python before type inference.

This covers match statements, finally, caching decorators, class attributes, static methods, enumerations,
the operator module, and itertools functions, which are copied from the templates below for each use.
"""
import math
import ast
import builtins
import calendar
import collections
import copy
import re
import string

import chance
from fast import statements
from classes import Classes
from templates import BUFFER, MORE
from types_ import Refused, place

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

def product_of(xs, total):
    for x in xs:
        total = total * x
    return total

def dict_of_pairs(xs):
    out = {}
    i = 0
    for x in xs:
        if len(x) != 2:
            raise ValueError(f'dictionary update sequence element #{i} has length {len(x)}; 2 is required')
        out[x[0]] = x[1]
        i += 1
    return out

def sum_from(xs, total):
    for x in xs:
        total = total + x
    return total

def sum_mix(xs, start):
    ys, n, i, total = list(xs), 0, 0, start
    if isinstance(total, int):
        while i < len(ys) and isinstance(ys[i], int): i += 1
        n = total + sum([y for y in ys[:i] if isinstance(y, int)])
        if i == len(ys): return n
        total = n + ys[i]
        i += 1
    if isinstance(total, float):
        run = [total]
        while i < len(ys) and isinstance(ys[i], (int, float)):
            y = ys[i]
            if isinstance(y, (int, float)): run.append(float(y))
            i += 1
        total = sum(run)
    while i < len(ys):
        total = total + ys[i]
        i += 1
    return total
def sum_objects(xs):
    first = True
    for x in xs:
        if first:
            total = 0 + x
            first = False
        else:
            total = total + x
    if first:
        return 0
    return total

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
    if stop is not None and stop < 0:
        raise ValueError('Stop argument for islice() must be None or an integer: 0 <= x <= sys.maxsize.')
    n = 0
    if stop is None or stop > 0:
        for x in xs:
            yield x
            n += 1
            if stop is not None and n >= stop:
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

def itemgetter_n(ks):
    ks = tuple(ks)
    if not ks:
        raise TypeError('itemgetter expected 1 argument, got 0')
    def get(x):
        return x[ks[0]] if len(ks) == 1 else tuple([x[k] for k in ks])
    return get

def product_pools(xss, n):
    ps = [list(xs) for xs in xss] * n
    at = [0] * len(ps)
    if any([not p for p in ps]):
        return
    while True:
        yield tuple([p[i] for p, i in zip(ps, at)])
        k = len(ps) - 1
        while k >= 0 and at[k] == len(ps[k]) - 1:
            at[k] = 0
            k -= 1
        if k < 0:
            return
        at[k] += 1

def zip_longest_n(xss, fill):
    ls = [list(xs) for xs in xss]
    for i in range(max([len(l) for l in ls], default=0)):
        yield tuple([l[i] if i < len(l) else fill for l in ls])

def product_n(xs, n):
    if n < 0:
        raise ValueError('repeat argument cannot be negative')
    p = list(xs)
    if n and not p:
        return
    at = [0] * n
    while True:
        yield tuple([p[i] for i in at])
        k = n - 1
        while k >= 0 and at[k] == len(p) - 1:
            at[k] = 0
            k -= 1
        if k < 0:
            return
        at[k] += 1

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
BUILTINS = {"max": "max(a, b)", "min": "min(a, b)", "pow": "pow(a, b)", "divmod": "divmod(a, b)"} | {f: "{}(a)" for f in ("int", "str", "float", "bool", "len", "abs", "sum", "any", "all", "print", "hash", "bin", "hex", "sorted", "iter", "list", "tuple", "set", "ord", "chr", "round", "repr")}
CALENDAR = {"day_name": list(calendar.day_name), "day_abbr": list(calendar.day_abbr), "month_name": list(calendar.month_name), "month_abbr": list(calendar.month_abbr)}
ERRORS = {"decimal": {"InvalidOperation", "DivisionByZero", "DecimalException"}, "statistics": {"StatisticsError"}, "dataclasses": {"FrozenInstanceError"}}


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


def expr_stmt(text, at):
    """Parse one statement and place it at another one."""
    s = ast.parse(text).body[0]
    for n in ast.walk(s):
        if "lineno" in n._attributes:
            n.lineno, n.col_offset = at.lineno, 0
    return s


def own(body):
    """Nodes of a function body, without nested functions."""
    todo = list(body)
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.Lambda, ast.ClassDef)):
            todo += ast.iter_child_nodes(n)


def dollar(text):
    """Parse text in which names may contain a dollar sign."""
    t = ast.parse(text.replace("$", "ˑ"))
    for n in ast.walk(t):
        if isinstance(n, ast.Name):
            n.id = n.id.replace("ˑ", "$")
    return t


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
        # Methods and fields only have their names inside the class.
        own = {id(x) for c in ast.walk(module) if isinstance(c, ast.ClassDef) for s in c.body for x in [s, *(s.targets if isinstance(s, ast.Assign) else [s.target] if isinstance(s, ast.AnnAssign) else [])]}
        for n in ast.walk(module):
            if id(n) in own:
                continue
            taken = n.id if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) else n.arg if isinstance(n, ast.arg) else n.name if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else None
            self.mods.pop(taken, None), self.froms.pop(taken, None)
        self.taken = {n.id if isinstance(n, ast.Name) else n.arg if isinstance(n, ast.arg) else n.name for n in ast.walk(module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) or isinstance(n, (ast.arg, ast.FunctionDef, ast.ClassDef))}
        self.n = 0
        self.tree = Classes(self)
        self.tree.run()
        module.subs = self.tree.subs
        self.classes = {c.name: c for c in module.body if isinstance(c, ast.ClassDef)}
        self.functions = {f.name for f in ast.walk(module) if isinstance(f, ast.FunctionDef)}
        methods = {id(f) for c in self.classes.values() for f in c.body}
        fields = {id(t) for c in ast.walk(module) if isinstance(c, ast.ClassDef) for s in c.body if isinstance(s, (ast.Assign, ast.AnnAssign)) for t in (s.targets if isinstance(s, ast.Assign) else [s.target])}
        self.bound = {f.name for f in ast.walk(module) if isinstance(f, ast.FunctionDef) and id(f) not in methods} | {n.id for n in ast.walk(module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) and id(n) not in fields} | {n.arg for n in ast.walk(module) if isinstance(n, ast.arg)}
        self.shared, self.static, self.cls = {}, {}, None
        self.own_value = set()
        self.enums = {}
        # Whether type(x) is compared with classes held in variables. Then int in a table or argument means the class.
        kind = lambda x: isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "type"
        fixed = lambda x: kind(x) or isinstance(x, ast.Name) and (x.id in self.classes or x.id in dir(__import__("builtins"))) or isinstance(x, (ast.Tuple, ast.List, ast.Set)) and all(fixed(y) for y in x.elts)
        self.class_values = any(isinstance(n, ast.Compare) and any(kind(x) for x in [n.left, *n.comparators]) and not all(fixed(x) for x in [n.left, *n.comparators]) for n in ast.walk(module))
        self.class_values |= any(isinstance(n, ast.Subscript) and kind(n.slice) and isinstance(n.value, ast.Name) and any(isinstance(t, ast.Assign) and isinstance(t.value, ast.Dict) and isinstance(t.targets[0], ast.Name) and t.targets[0].id == n.value.id for f in ast.walk(module) if isinstance(f, ast.FunctionDef) for t in f.body) for n in ast.walk(module))
        self.class_values |= any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "isinstance" and len(n.args) == 2 and isinstance(n.args[1], (ast.Name, ast.Subscript, ast.Attribute, ast.Call)) and not fixed(n.args[1]) for n in ast.walk(module))
        # How many arguments the functions held in variables, tables and fields are called with.
        held = lambda f: isinstance(f, ast.Name) and f.id not in self.functions and f.id not in self.classes and f.id not in dir(__import__("builtins")) and f.id not in self.froms or isinstance(f, (ast.Subscript, ast.Call)) or isinstance(f, ast.Attribute) and f.attr not in self.functions
        calls = lambda name: [n for n in ast.walk(self.within or module) if isinstance(n, ast.Call) and held(n.func) and (name is None or isinstance(n.func, ast.Name) and n.func.id == name or isinstance(n.func, ast.Attribute) and n.func.attr == name)]
        self.library_call = False
        self.words = lambda name: [{k.arg for k in n.keywords} for n in calls(name)]
        # A call with *arguments counts as None.
        self.arities = lambda name: {None if any(isinstance(a, ast.Starred) for a in n.args) else len(n.args) for n in calls(name)}
        self.function = None
        self.imported = {a.asname or a.name for n in ast.walk(module) if isinstance(n, ast.ImportFrom) for a in n.names}
        self.named = lambda name: {tuple(k.arg for k in n.keywords) if len(n.args) == 1 else None for n in calls(name)}
        self.target = self.within = None
        self.caught = {h.name for h in ast.walk(module) if isinstance(h, ast.ExceptHandler) and h.name}
        handlers = [h for h in ast.walk(module) if isinstance(h, ast.ExceptHandler) and h.name]
        self.json_errors = {h.name for h in handlers if h.type is not None and ast.unparse(h.type).endswith("JSONDecodeError")} - {h.name for h in handlers if h.type is None or not ast.unparse(h.type).endswith("JSONDecodeError") and any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == h.name for n in ast.walk(h))}
        self.decode_errors = {h.name for h in handlers if h.type is not None and ast.unparse(h.type).endswith("UnicodeDecodeError")} - {h.name for h in handlers if h.type is None or not ast.unparse(h.type).endswith("UnicodeDecodeError") and any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == h.name for n in ast.walk(h))}
        self.re_errors = {h.name for h in handlers if h.type is not None and ast.unparse(h.type).split(".")[-1] in ("error", "PatternError")} - {h.name for h in handlers if h.type is None or not ast.unparse(h.type).split(".")[-1] in ("error", "PatternError") and any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == h.name for n in ast.walk(h))}
        self.all_members = {}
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
        for c in self.classes.values():
            # A class method that sets an attribute of its class would set another one when called on a subclass.
            sets = lambda f: isinstance(f, ast.FunctionDef) and getattr(f, "inherited", False) and any(ast.unparse(d) == "classmethod" for d in f.decorator_list) and any(isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load) and isinstance(n.value, ast.Name) and n.value.id == f.args.args[0].arg for n in ast.walk(f))
            c.body = [s for s in c.body if not sets(s)] or [ast.copy_location(ast.Pass(), c)]
        for c in list(self.classes.values()):
            self.members(c)
        body = []
        for s in self.module.body:
            out = self.visit(s)
            out = out if isinstance(out, list) else [out] if out is not None else []
            after = [x for a in getattr(s, "after", []) for x in (lambda r: r if isinstance(r, list) else [r])(self.visit(a))]
            body += getattr(s, "before", []) + out + after
        shared = set(self.shared.values())
        for f in [n for s in body + self.extra for n in ast.walk(s) if isinstance(n, ast.FunctionDef)]:
            changed = sorted({n.id for n in own(f.body) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id in shared})
            if changed:
                f.body.insert(0, ast.copy_location(ast.Global(changed), f))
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
        deco = {(self.full(d.func if isinstance(d, ast.Call) else d) or ast.unparse(d.func if isinstance(d, ast.Call) else d)).split(".")[-1] for d in c.decorator_list}
        if bases in (["enum.Enum"], ["enum.IntEnum"], ["enum.StrEnum"], ["str", "enum.Enum"], ["int", "enum.Enum"], ["enum.Flag"], ["enum.IntFlag"]):
            return self.enum(c, "+".join(bases))
        data = "dataclass" in deco or bases in (["typing.NamedTuple"], ["$namedtuple"])
        c.before, c.after, body, self.stored = [], [], [], {}
        written = any(isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value is not None for s in c.body) and {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load)}
        for s in c.body:
            target = s.targets[0] if isinstance(s, ast.Assign) and len(s.targets) == 1 else s.target if isinstance(s, ast.AnnAssign) and s.value is not None else None
            constant = isinstance(target, ast.Name) and target.id != "__slots__" and (not data or isinstance(s, ast.Assign) or "ClassVar" in ast.unparse(s.annotation))
            if constant:
                through = self.set_on_class(target.id) if target.id in written else set()
                own_value = target.id in written and self.assigns(c, target.id)
                if not own_value and any(isinstance(n, ast.Attribute) and n.attr == target.id and isinstance(n.ctx, ast.Load) and not (isinstance(n.value, ast.Name) and n.value.id in ("self", "cls", *self.classes)) for n in ast.walk(self.module)):
                    # Read through an object whose class is not known here.
                    get = ast.parse(f"@property\ndef {target.id}(self): return C").body[0]
                    get.body[0].value = name(self.shared[s.inherited, target.id] if through and getattr(s, "inherited", None) else f"{c.name}${target.id}", s)
                    for x in ast.walk(get):
                        if "lineno" in x._attributes:
                            x.lineno, x.col_offset = s.lineno, 0
                    body.append(get)
                if through and getattr(s, "inherited", None):
                    if c.name in through:
                        raise Refused(s.lineno, "assigning to an inherited class attribute is not supported yet")
                    # The value stays with the base class, where it can change.
                    self.shared[c.name, target.id] = self.shared[s.inherited, target.id]
                    continue
                if own_value:
                    if through or data:
                        raise Refused(s.lineno, "assigning to a class attribute through an object is not supported yet")
                    # The class gives the first value, and each object has its own from then on.
                    init = next((m for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"), None)
                    if init is None:
                        init = expr_stmt("def __init__(self): pass", s)
                        c.body.append(init)
                    first = expr_stmt(f"{init.args.args[0].arg}.{target.id} = CLASS.{target.id}", s)
                    first.value.value.id = c.name
                    init.body.insert(0, first)
                    self.stored.clear()
                g = f"{c.name}${target.id}"
                self.shared[c.name, target.id] = g
                if own_value:
                    self.own_value.add((c.name, target.id))
                self.cls, self.selfname = c, None
                c.before.append(ast.copy_location(ast.Assign([name(g, s, ast.Store())], Local(self, c).visit(self.visit(s.value))), s))
                self.cls = None
                continue
            kinds = {ast.unparse(d) for d in getattr(s, "decorator_list", [])}
            if isinstance(s, ast.FunctionDef) and kinds & {"staticmethod", "classmethod"} and len(kinds) == 1:
                m, a = s.name, copy.deepcopy(s.args)
                c.after.append(self.unbind(c, s, "classmethod" in kinds))
                if m in self.through_objects() and not a.kwarg:
                    # Also called through an object, as in fs.contains(a, b).
                    a.args = a.posonlyargs + a.args
                    a.posonlyargs = []
                    if "classmethod" in kinds:
                        a.args.pop(0)
                    for p in [*a.args, *a.kwonlyargs, *([a.vararg] if a.vararg else [])]:
                        p.annotation = None
                    given = [p.arg for p in a.args] + (["*" + a.vararg.arg] if a.vararg else []) + [f"{p.arg}={p.arg}" for p in a.kwonlyargs]
                    a.args.insert(0, ast.arg("self_"))
                    f = ast.parse(f"def {m}(): return F({', '.join(given)})").body[0]
                    f.body[0].value.func = ast.Name(s.name, ast.Load())
                    f.args = a
                    for n in ast.walk(f):
                        if not hasattr(n, "lineno") and isinstance(n, (ast.stmt, ast.expr, ast.arg, ast.keyword)) or n in f.body or n is f:
                            n.lineno = s.lineno
                        if isinstance(n, (ast.stmt, ast.expr, ast.arg, ast.keyword)):
                            n.lineno, n.col_offset = s.lineno, getattr(n, "col_offset", 0)
                    body.append(f)
                continue
            if not isinstance(s, (ast.FunctionDef, ast.AnnAssign, ast.Assign, ast.Pass)) and not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) or isinstance(target, ast.Subscript):
                # A statement in the class body, such as TABLE["add"] = add.
                bound = {n.id for n in ast.walk(s) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
                if isinstance(s, (ast.Expr, ast.Assign, ast.AugAssign)) and not bound:
                    self.cls, self.selfname = c, None
                    c.before.append(Local(self, c).visit(self.visit(s)))
                    self.cls = None
                    continue
            body.append(s)
        c.body = body or [ast.copy_location(ast.Pass(), c)]

    def through_objects(self):
        """The names asked of something that is not self, cls, a class or a module."""
        if not hasattr(self, "through"):
            known = {"self", "cls", *self.classes, *(a.asname or a.name for s in ast.walk(self.module) if isinstance(s, (ast.Import, ast.ImportFrom)) for a in s.names)}
            self.through = {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load) and not (isinstance(n.value, ast.Name) and n.value.id in known)}
        return self.through

    def unbind(self, c, f, has_class):
        """A static or class method becomes a function of the module."""
        g = f"{c.name}${f.name}"
        self.static[c.name, f.name] = g
        self.freed = {**getattr(self, "freed", {}), g: f}
        f.name, f.decorator_list, f.cls_name, f.has_class = g, [], c.name, has_class
        if has_class:
            first = f.args.args.pop(0).arg
            for n in ast.walk(f):
                if isinstance(n, ast.Name) and n.id == first:
                    n.id = c.name
        return f

    def stores(self, node):
        """The attributes that are assigned or deleted below node, remembered while the members of one class are sorted out."""
        if id(node) not in self.stored:
            self.stored[id(node)] = [n for n in ast.walk(node) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load)]
        return self.stored[id(node)]

    def set_on_class(self, attr):
        """The classes through whose name, or through cls in a class method, attr is assigned."""
        out = set()
        for k in [self.module, *self.classes.values()]:
            for f in k.body:
                if getattr(f, "inherited", False):
                    continue
                first = {f.args.args[0].arg: k.name} if k is not self.module and isinstance(f, ast.FunctionDef) and f.args.args and any(ast.unparse(d) == "classmethod" for d in f.decorator_list) else {}
                for n in self.stores(f):
                    if n.attr == attr and isinstance(n.value, ast.Name):
                        x = first.get(n.value.id, n.value.id)
                        out |= {x} & set(self.classes)
        return out

    def assigns(self, c, attr):
        """Whether attr may be assigned on an object of class c."""
        for k in self.classes.values():
            for n in self.stores(k):
                if n.attr == attr and not (isinstance(n.value, ast.Name) and n.value.id in ("cls", *self.classes)):
                    if not (isinstance(n.value, ast.Name) and n.value.id == "self") or k is c:
                        return True
        inside = {id(n) for k in self.classes.values() for n in self.stores(k)}
        return any(n.attr == attr and id(n) not in inside and not (isinstance(n.value, ast.Name) and n.value.id in self.classes) for n in self.stores(self.module))

    def enum(self, c, base):
        names, count, c.after, methods, known, flag = [], 0, [], [], {}, base in ("enum.Flag", "enum.IntFlag")
        c.decorator_list = []

        class Earlier(ast.NodeTransformer):
            def visit_Name(self, n):
                return copy.deepcopy(known[n.id]) if n.id in known else n
        values, private = [], []
        for s in c.body:
            if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and s.targets[0].id.startswith("_"):
                if s.targets[0].id not in ("_ignore_", "_order_"):
                    raise Refused(s.lineno, "this enumeration body is not supported yet")
            elif isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name):
                v, key = s.value, s.targets[0].id
                if isinstance(v, ast.Call) and (self.full(v.func) == "enum.auto"):
                    v = ast.copy_location(ast.Constant(key.lower() if base == "enum.StrEnum" else 1 << count.bit_length() if flag else count + 1), v)
                else:
                    v = Earlier().visit(v)
                if flag and not isinstance(v, ast.Constant):
                    try:
                        v = ast.copy_location(ast.Constant(eval(compile(ast.Expression(v), "", "eval"), {"__builtins__": {}})), v)
                    except Exception:
                        raise Refused(s.lineno, "this enumeration value is not supported yet") from None
                count = max(count, v.value) if isinstance(v, ast.Constant) and type(v.value) is int else count
                known[key] = v
                same = next((n for n, w in values if ast.dump(w) == ast.dump(v)), None)
                g = f"{c.name}${same or key}"
                self.shared[c.name, key] = g
                if same:  # Another name for the same member.
                    private.append((key, same))
                    continue
                if isinstance(v, ast.Constant) and any(isinstance(w, ast.Constant) and w.value == v.value for _, w in values):
                    raise Refused(s.lineno, "these enumeration values are not supported yet")
                values.append((key, v))
                if not flag or v.value.bit_count() == 1:
                    names.append(key)
                c.after.append(ast.copy_location(ast.Assign([name(g, s, ast.Store())], ast.copy_location(ast.Call(name(c.name, s), [ast.copy_location(ast.Constant(key), s), v], []), s)), s))
            elif isinstance(s, ast.FunctionDef):
                kinds = {ast.unparse(d) for d in s.decorator_list}
                if kinds & {"staticmethod", "classmethod"} and len(kinds) == 1:
                    c.after.append(self.unbind(c, s, "classmethod" in kinds))
                else:
                    methods.append(s)
            elif not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) or isinstance(s, ast.Pass)):
                raise Refused(s.lineno, "this enumeration body is not supported yet")
        given = {m.name for m in methods}
        if not names or given & {"__new__", "_missing_", "_generate_next_value_"}:
            raise Refused(c.lineno, "this kind of enumeration is not supported yet")
        self.all_members[c.name] = [(k, same or k) for k, same in [*((k, None) for k, _ in values), *private]]
        init = next((m for m in methods if m.name == "__init__"), None)
        find = {}
        for key, var, err in (("name", "x", "KeyError(x)"), ("value", "x", f"ValueError(f'{{x!r}} is not a valid {c.name}')")):
            find[key] = f"{c.name}$by_{key}"
            f = dollar(f"def f(x):\n for m in M:\n  if m.{key} == x: return m\n raise {err}").body[0]
            f.name, f.body[0].iter = find[key], ast.List([ast.Name(f"{c.name}${n}", ast.Load()) for n, _ in values], ast.Load())
            if flag and key == "value":
                known_bits = 0
                for _, v in values:
                    known_bits |= v.value
                strict = base == "enum.Flag"
                f.body[-1:] = dollar(f"if x & ~{known_bits}: {f"raise ValueError(f'{{x!r}} is not a valid {c.name}')" if strict else "native_stop('a flag with unnamed bits is not supported by the experiment')"}\nreturn {c.name}('|'.join(m.name for m in [{', '.join(f'{c.name}${n}' for n in names)}] if m.value & x), x)").body
            for x in ast.walk(f):
                if "lineno" in x._attributes:
                    x.lineno, x.col_offset = c.lineno, 0
            self.extra.append(f)
        self.enums[c.name] = names
        c.enum = True
        c.bases = []
        new = ast.parse(f"class C:\n def __init__(self, name, value):\n  self.name = name\n  self.value = value\n def __str__(self):\n  return '{c.name}.' + self.name\n def __repr__(self):\n  return f'<{c.name}.{{self.name}}: {{self.value!r}}>'").body[0].body
        if init is not None:
            # def __init__(self, sign, order) takes the parts of the value.
            methods.remove(init)
            given.discard("__init__")
            ps = init.args.args[1:]
            if init.args.vararg or init.args.kwonlyargs or init.args.defaults or any(len(v.elts) != len(ps) if isinstance(v, ast.Tuple) else len(ps) != 1 for _, v in values):
                raise Refused(init.lineno, "this enumeration constructor is not supported yet")
            me = init.args.args[0].arg
            parts = "value" if not isinstance(values[0][1], ast.Tuple) else None
            new[0] = ast.parse(f"def __init__({me}, name, value$):\n {me}.name = name\n {me}.value = value$".replace("$", "_" if any(p.arg == "value" for p in ps) else "")).body[0]
            if any(p.arg == "name" for p in ps):
                new[0].args.args[1].arg = new[0].body[0].value.id = "name_"
            whole = new[0].args.args[2].arg
            new[0].body += [ast.parse(f"{p.arg} = {parts and whole or f'{whole}[{i}]'}").body[0] for i, p in enumerate(ps)] + init.body
        for n in new:
            for x in ast.walk(n):
                x.lineno, x.col_offset = c.lineno, 0
        text = ""
        if flag:
            N = c.name
            text = f"""def __str__(self):
 return {"str(self.value)" if base == "enum.IntFlag" else f"'{N}.' + self.name if self.value else '{N}(0)'"}
def __repr__(self):
 return f'<{N}.{{self.name}}: {{self.value}}>' if self.value else '<{N}: 0>'
def __hash__(self):
 return self.value
def __eq__(self, o):
 return isinstance(o, {N}) and self.value == o.value
def __bool__(self):
 return self.value != 0
def __contains__(self, o):
 return o.value & self.value == o.value
def __iter__(self):
 for m in [{", ".join(f"{N}${n}" for n in names)}]:
  if m.value & self.value: yield m
def __len__(self):
 return self.value.bit_count()
def __or__(self, o):
 return {N}$by_value(self.value | o.value)
def __and__(self, o):
 return {N}$by_value(self.value & o.value)
def __xor__(self, o):
 return {N}$by_value(self.value ^ o.value)
def __invert__(self):
 return {N}$by_value({known_bits} & ~self.value)
"""
            if base == "enum.IntFlag":
                # A member is also a number. With a number on the other side, | & ^ still give a flag.
                c.plain, c.flag = "int", True
                other = f"(o.value if isinstance(o, {N}) else o)"
                text = text.replace(f"isinstance(o, {N}) and self.value == o.value", f"self.value == {other}")
                for m, op in (("or", "|"), ("and", "&"), ("xor", "^")):
                    text = text.replace("return o.value & self.value == o.value", f"v = {other}\n return v & self.value == v").replace(f"(self.value {op} o.value)", f"(self.value {op} {other})")
                    text += f"def __r{m}__(self, o):\n return {N}$by_value(o {op} self.value)\n"
                for m, op in {"lt": "<", "le": "<=", "gt": ">", "ge": ">=", "add": "+", "sub": "-", "mul": "*", "floordiv": "//", "mod": "%", "truediv": "/", "lshift": "<<", "rshift": ">>"}.items():
                    text += f"def __{m}__(self, o):\n return self.value {op} {other}\n"
                for m, op in {"radd": "+", "rsub": "-", "rmul": "*"}.items():
                    text += f"def __{m}__(self, o):\n return o {op} self.value\n"
        elif base != "enum.Enum":
            text = "def __str__(self):\n return str(self.value)\n"
            other = f"(o.value if isinstance(o, {c.name}) else o)"
            both = {"__eq__": "==", "__lt__": "<", "__le__": "<=", "__gt__": ">", "__ge__": ">="}
            kind = "int" if "int" in base.lower() else "str"
            c.plain = kind  # a member is also a number or text
            text += "def __hash__(self):\n return self.value\n"
            if kind == "int":
                both.update({"__add__": "+", "__sub__": "-", "__mul__": "*", "__floordiv__": "//", "__mod__": "%", "__truediv__": "/", "__and__": "&", "__or__": "|", "__xor__": "^", "__lshift__": "<<", "__rshift__": ">>", "__rand__": "&", "__ror__": "|", "__radd__": "+", "__rmul__": "*", "__rsub__": "-"})
            for m, op in both.items():
                a, b = ("o", "self.value") if m[2] == "r" else ("self.value", "o" if m in ("__rsub__",) else other)
                text += f"def {m}(self, o):\n return {a} {op} {b}\n"
            if base in ("str+enum.Enum", "int+enum.Enum"):
                text = text.replace("return str(self.value)", f"return '{c.name}.' + self.name")
        extra = dollar(text).body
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
    def value(self, x, table=False):
        """A builtin stored or passed as a value becomes a lambda."""
        if isinstance(x, ast.Name) and x.id in ("max", "min", "sorted") and x.id not in self.bound and self.target and len(ks := self.named(self.target)) == 1 and (ks := next(iter(ks))) and set(ks) <= {"key", "default", "reverse"}:
            # Every call gives one value and the same named arguments.
            return self.known(expr(f"lambda a, {', '.join(ks)}: {x.id}(a, {', '.join(f'{k}={k}' for k in ks)})", x), x)
        if isinstance(x, ast.Name) and x.id in ("max", "min", "sorted", "round") and x.id not in self.bound:
            words, counts = self.words(self.target) or self.words(None), self.arities(self.target) or self.arities(None)
            known = {"sorted": ["key", "reverse"], "round": []}.get(x.id, ["key", "default"])
            if x.id == "round" and 2 in counts:
                f = expr("lambda a, b: round(a, b) if b is not None else round(a)" if 1 in counts else "lambda a, b: round(a, b)", x)
                f.optional = [ast.copy_location(ast.Constant(None), x)] if 1 in counts else []
                return self.known(f, x)
            ks = [k for k in known if any(k in w for w in words)]
            if ks and not self.library_call and (x.id == "sorted" or counts == {1}):
                always = [k for k in ks if all(k in w for w in words)]
                some = [k for k in ks if k not in always]
                if len(some) < 2:
                    call = lambda ks: f"{x.id}({', '.join(['a', *(f'{k}={k}' for k in ks)])})"
                    text = call(ks) if not some or some == ["reverse"] else f"{call(always)} if {some[0]} is None else {call(ks)}"
                    f = expr(f"lambda {', '.join(['a', *always, *some])}: {text}", x)
                    f.optional = [ast.copy_location(ast.Constant(False if k == "reverse" else None), x) for k in some]
                    return self.known(f, x)
        if not self.class_values and isinstance(x, (ast.Name, ast.Attribute)) and self.full(x) in ("decimal.Decimal", "fractions.Fraction"):
            two = self.full(x)[0] == "f" and (self.arities(self.target) or self.arities(None)) == {2}
            return self.known(self.visit(self.lam(f"{ast.unparse(x)}({'a, b' if two else 'a'})", x)), x)
        if not self.class_values and isinstance(x, ast.Name) and x.id not in self.bound and x.id not in self.classes and isinstance(e := getattr(builtins, x.id, None), type) and issubclass(e, Exception):
            return self.known(self.lam(f"{x.id}(a)", x), x)
        if isinstance(x, ast.Name) and not self.class_values and x.id in self.classes and any(self.full(b) == "typing.NamedTuple" or ast.unparse(b) == "$namedtuple" for b in self.classes[x.id].bases):
            return self.makers([x, self.lam("a", x)])[0]
        if isinstance(x, ast.Name) and x.id in ("max", "min", "print") and x.id not in self.bound:
            # How many arguments it gets depends on the calls of the variable or table that holds it.
            counts = self.arities(self.target) or self.arities(None) - {0}
            few, many = 1 in counts or None in counts, bool(counts - {1, 2} or x.id == "print" and counts - {1} or len(counts) > 1)
            if many:
                out = expr("lambda b: print(*b)" if x.id == "print" else f"lambda a, b: {x.id}(a) if not b else {x.id}((a, *b))" if few else f"lambda a, b: {x.id}((a, *b))", x)
                out.rest = True
                return self.known(out, x)
            if few and x.id != "print":
                return self.known(self.lam(f"{x.id}(a)", x), x)
        if isinstance(x, ast.Name) and x.id in ("int", "str", "float", "bool", "list", "tuple", "dict", "set", "object") and x.id not in self.bound and self.class_values:
            return ast.copy_location(ast.Call(name("native_cls", x), [ast.copy_location(ast.Constant(x.id), x)], []), x)
        if self.class_values and isinstance(x, (ast.Name, ast.Attribute)) and self.full(x) in ("decimal.Decimal", "fractions.Fraction"):
            return ast.copy_location(ast.Call(name("native_cls", x), [ast.copy_location(ast.Constant(self.full(x).split(".")[1]), x)], []), x)
        if isinstance(x, ast.IfExp):
            x.body, x.orelse = self.value(x.body, table), self.value(x.orelse, table)
            return x
        if isinstance(x, ast.Name) and x.id in BUILTINS and x.id not in self.bound:
            return self.known(self.lam(BUILTINS[x.id].format(x.id), x), x)
        if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == "str" and "str" not in self.bound and x.attr in ("ljust", "rjust", "center", "split", "startswith", "endswith", "join", "count", "find"):
            return self.known(self.lam(f"a.{x.attr}(b)", x), x)
        if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == "str" and "str" not in self.bound and x.attr in ("upper", "lower", "strip", "title", "capitalize", "isdigit", "isalpha", "isalnum", "isspace", "isupper", "islower"):
            return self.known(self.lam(f"a.{x.attr}()", x), x)
        m = self.full(x) if isinstance(x, (ast.Attribute, ast.Name)) else None
        if m in ("datetime.date.fromisoformat", "datetime.date.fromordinal", "datetime.date.fromtimestamp"):
            return self.known(self.lam(f"{ast.unparse(x)}(a)", x), x)
        if m and m.startswith("math.") and m[5:] in ("sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "exp", "log", "log2", "log10", "floor", "ceil", "trunc", "fabs", "factorial", "isqrt", "radians", "degrees", "hypot", "gcd", "lcm", "pow", "atan2", "fmod", "comb", "copysign", "isnan", "isinf", "prod", "fsum"):
            two = m[5:] in ("hypot", "gcd", "lcm", "pow", "atan2", "fmod", "comb", "copysign")
            return self.known(self.lam(f"{ast.unparse(x)}({'a, b' if two else 'a'})", x), x)
        return x

    @staticmethod
    def known(f, x):
        f.same = ast.unparse(x)
        return f

    def makers(self, xs):
        """In a table that also holds functions, a class is a function that makes an object."""
        if not any(isinstance(x, ast.Lambda) or isinstance(x, ast.Name) and x.id in self.functions for x in xs):
            return xs
        out = []
        for x in xs:
            c = self.classes.get(x.id) if isinstance(x, ast.Name) else None
            init = next((m for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"), None) if c is not None else None
            a = init.args if init is not None else None
            if a is None and c is not None and all(not isinstance(s, ast.AnnAssign) for s in c.body):
                a = ast.arguments([], [ast.arg("self")], None, [], [], None, [])
            elif a is None and c is not None and all(s.value is None or isinstance(s.value, ast.Constant) for s in c.body if isinstance(s, ast.AnnAssign) and "ClassVar" not in ast.unparse(s.annotation)):
                fs = [s for s in c.body if isinstance(s, ast.AnnAssign) and "ClassVar" not in ast.unparse(s.annotation)]
                a = ast.arguments([], [ast.arg("self"), *(ast.arg(s.target.id) for s in fs)], None, [], [], None, [s.value for s in fs if s.value])
            if a is None or a.kwarg or a.kwonlyargs and any(d is None for d in a.kw_defaults) or x.id in self.enums:
                out.append(x)
                continue
            ps = [p.arg + "_" for p in a.args[1:]] + ([a.vararg.arg + "_"] if a.vararg else [])
            f = expr(f"lambda {', '.join(ps)}: {x.id}({', '.join(ps[:-1] + ['*' + ps[-1]] if a.vararg else ps)})", x)
            f.optional, f.rest, f.called = [copy.deepcopy(d) for d in a.defaults], bool(a.vararg), x.id
            out.append(f)
        return out

    def visit_Dict(self, d):
        d.values = self.makers(d.values)
        self.generic_visit(d)
        d.values = [self.value(v, True) for v in d.values]
        if self.class_values:
            d.keys = [self.value(k) if isinstance(k, ast.Name) and k.id in ("int", "str", "float", "bool", "list", "tuple", "dict", "set") else k for k in d.keys]
        return d

    def visit_Tuple(self, t):
        self.generic_visit(t)
        # (ValueError, KeyError) is for except and isinstance.
        errors = all(isinstance(x, ast.Name) and isinstance(e := getattr(builtins, x.id, None), type) and issubclass(e, BaseException) for x in t.elts)
        if isinstance(t.ctx, ast.Load) and not errors:
            t.elts = [self.value(v, True) for v in t.elts]
        return t

    visit_List = visit_Tuple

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
        if mod == "math" and f in ("inf", "nan", "pi", "e", "tau") and isinstance(n, ast.Name):
            return expr(f"float('{f}')", n) if f in ("inf", "nan") else ast.copy_location(ast.Constant(getattr(math, f)), n)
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
        if mod == "re" and f in ("error", "PatternError"):
            return name("re.error", n)
        if mod == "csv" and f == "Error":
            return name("csv.Error", n)
        return None

    def visit_Name(self, n):
        return self.library(n) or n

    def visit_Attribute(self, n):
        if n.attr == "__class__" and isinstance(n.ctx, ast.Load) and "type" not in self.bound:
            return self.visit(ast.copy_location(ast.Call(name("type", n), [n.value], []), n))
        if n.attr == "__members__" and isinstance(n.value, ast.Name) and n.value.id in self.enums:
            ms = self.all_members[n.value.id]
            return ast.copy_location(ast.Dict([ast.copy_location(ast.Constant(k), n) for k, _ in ms], [name(f"{n.value.id}${g}", n) for _, g in ms]), n)
        new = self.library(n)
        if new:
            return new
        if isinstance(n.value, ast.Name) and isinstance(n.ctx, ast.Load) and n.value.id in self.json_errors and n.attr in ("msg", "pos", "lineno", "colno"):
            text = {"msg": "str(E).rsplit(': line ', 1)[0]", "pos": "int(str(E).rsplit('(char ', 1)[1][:-1])", "lineno": "int(str(E).rsplit(': line ', 1)[1].split(' ')[0])", "colno": "int(str(E).rsplit(' column ', 1)[1].split(' ')[0])"}[n.attr]
            return expr(text, n, E=n.value)
        if isinstance(n.value, ast.Name) and isinstance(n.ctx, ast.Load) and n.value.id in self.decode_errors and n.attr in ("reason", "start", "end", "encoding"):
            return expr({"reason": "str(E).split(': ', 1)[1]", "start": "int(str(E).split(' in position ', 1)[1].split(':')[0].split('-')[0])", "end": "int(str(E).split(' in position ', 1)[1].split(':')[0].split('-')[-1]) + 1", "encoding": "str(E).split(\"'\")[1]"}[n.attr], n, E=n.value)
        if isinstance(n.value, ast.Name) and isinstance(n.ctx, ast.Load) and n.value.id in self.re_errors and n.attr in ("msg", "pos"):
            return expr({"msg": "str(E).rsplit(' at position ', 1)[0]", "pos": "int(str(E).rsplit(' at position ', 1)[1].split(' ')[0])"}[n.attr], n, E=n.value)
        if isinstance(n.value, ast.Name):
            c = n.value.id
            mine = self.cls is not None and c in ("self", "cls") and self.cls.name
            for k in (c, mine):
                if (k, n.attr) in self.own_value and c == "self":
                    continue
                g = self.shared.get((k, n.attr)) or self.static.get((k, n.attr))
                if g:
                    return name(g, n, n.ctx)
        self.generic_visit(n)
        return n

    def visit_arguments(self, a):
        # Annotations are not needed, and may name things this compiler does not know.
        for x in a.posonlyargs + a.args + a.kwonlyargs + [y for y in (a.vararg, a.kwarg) if y]:
            x.annotation = None
        for i, (p, d) in enumerate(zip(a.args[len(a.args) - len(a.defaults):], a.defaults)):
            self.target = p.arg
            a.defaults[i] = self.value(self.visit(d))
        self.target = None
        if self.cls is not None:
            a.defaults = [Local(self, self.cls).visit(d) for d in a.defaults]
        for i, (p, d) in enumerate(zip(a.kwonlyargs, a.kw_defaults)):
            self.target = p.arg
            a.kw_defaults[i] = d and self.value(self.visit(d))
        self.target = None
        return a

    def methods_named(self):
        """The names of all functions and methods of the program."""
        if not hasattr(self, "all_names"):
            self.all_names = {f.name for f in ast.walk(self.module) if isinstance(f, ast.FunctionDef)}
        return self.all_names

    def template(self, key, e, args, keywords=()):
        """Call a private copy of a library function written in Python."""
        f = copy.deepcopy(TEMPLATES[key]) if isinstance(key, str) else key
        f.name = self.fresh(f.name)
        for x in ast.walk(f):
            if hasattr(x, "lineno"):
                x.lineno, x.col_offset = e.lineno, e.col_offset
        self.extra.append(f)
        self.library_call = True
        args = [self.value(a) for a in args]
        self.library_call = False
        return ast.copy_location(ast.Call(name(f.name, e), args, list(keywords)), e)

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

    def shown_args(self, x):
        """e.args where only its text matters."""
        if isinstance(x, ast.Attribute) and x.attr == "args" and isinstance(x.value, ast.Name) and x.value.id in self.caught and not hasattr(x, "own"):
            return ast.copy_location(ast.Call(name("native_excargs", x), [x.value], []), x)
        return x

    def visit_FormattedValue(self, n):
        if n.format_spec is None:
            new = self.shown_args(n.value)
            if new is not n.value:
                n.value, n.conversion = new, -1
        self.generic_visit(n)
        return n

    def visit_Call(self, e):
        if isinstance(e.func, ast.Name) and e.func.id in ("print", "str", "repr") and e.func.id not in self.bound:
            new = [self.shown_args(x) for x in e.args]
            if e.func.id != "print" and new != e.args:
                return new[0]
            e.args = new
        m = self.full(e.func) or (e.func.id if isinstance(e.func, ast.Name) else "")
        if isinstance(e.func, ast.Name) and e.func.id in self.enums and len(e.args) == 1 and not e.keywords:
            return ast.copy_location(ast.Call(name(f"{e.func.id}$by_value", e), [self.visit(e.args[0])], []), e)
        if isinstance(e.func, ast.IfExp):
            # (min if low else max)(x, y)
            old = self.arities, self.named, self.target
            self.arities, self.named = lambda name, k=len(e.args): {k}, lambda name, k=tuple(k.arg for k in e.keywords) if len(e.args) == 1 else None: {k}
            self.target = "this call"
            e.func = self.value(e.func)
            self.arities, self.named, self.target = old
        if m == "isinstance" and len(e.args) == 2 and isinstance(e.args[1], ast.IfExp) and isinstance(e.args[0], ast.Name):
            k = e.args[1]
            one = lambda c: ast.copy_location(ast.Call(e.func, [copy.deepcopy(e.args[0]), c], []), e)
            return self.visit(ast.copy_location(ast.IfExp(k.test, one(k.body), one(k.orelse)), e))
        if m != "isinstance":
            # list(Color) and "".join(…) walk through the members, but a function of the program may do anything with the class.
            if not isinstance(e.func, ast.Name) and self.full(e.func) is None and e.func.__class__ is ast.Attribute and e.func.attr in ("extend", "update", "join", "union", "extendleft", "intersection", "difference", "issubset", "issuperset") or self.full(e.func) or isinstance(e.func, ast.Name) and e.func.id not in self.functions and e.func.id not in self.classes and e.func.id not in self.bound:
                e.args = [self.members_of(x) for x in e.args]
        if m in ("sys.set_int_max_str_digits",):
            if len(a0 := e.args) == 1 and isinstance(a0[0], ast.Constant):
                self.module.max_digits = a0[0].value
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
        if ast.unparse(e.func) in ("sys.stdin.reconfigure", "sys.stdout.reconfigure", "sys.stderr.reconfigure") and not e.args and all(isinstance(k.value, ast.Constant) for k in e.keywords):
            opts = {k.arg: k.value for k in e.keywords}
            if set(opts) <= {"encoding", "errors", "line_buffering", "write_through", "newline"} and ("newline" not in opts or opts["newline"].value in ((None, "", "\n") if ".stdin." not in ast.unparse(e.func) else ("\n",) if self.input_lines else ("", "\n"))):
                return self.stdin(e, "$reconfigure", opts) if ".stdin." in ast.unparse(e.func) else ast.copy_location(ast.Constant(None), e)
        if m == "typing.cast" and len(e.args) == 2:
            return self.visit(e.args[1])
        fixed = m == "isinstance" and len(e.args) == 2 and isinstance(e.args[1], ast.Tuple) and list(e.args[1].elts)
        self.generic_visit(e)
        if fixed:
            # Here the names of builtin types are types, not functions.
            e.args[1].elts = [x if isinstance(x, ast.Name) else y for x, y in zip(fixed, e.args[1].elts)]
        called = e.func.id if isinstance(e.func, ast.Name) else e.func.attr if isinstance(e.func, ast.Attribute) else ""
        if (called in self.functions and (not isinstance(e.func, ast.Name) or called in self.bound)) or isinstance(e.func, ast.Name) and called in self.classes:
            f = next((f for f in statements(self.module) if isinstance(f, ast.FunctionDef) and f.name == called), None)
            method = isinstance(e.func, ast.Attribute)
            for i, x in enumerate(e.args):
                self.target = f.args.args[i + method].arg if f is not None and i + method < len(f.args.args) else None
                self.within = f if self.target and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == self.target for n in ast.walk(f)) else None
                e.args[i] = self.value(x)
            self.target = self.within = None
            for k in e.keywords:
                k.value = self.value(k.value)
        elif isinstance(e.func, ast.Attribute) and called in ("append", "appendleft", "add", "insert", "setdefault", "get", "pop"):
            e.args = [self.value(x) for x in e.args]
        elif isinstance(e.func, ast.Attribute) and not any(hasattr(k, called) for k in (str, list, dict, set, tuple, collections.deque, re.Pattern, re.Match)) and not self.full(e.func):
            # A function held in a field.
            e.args = [self.value(x) for x in e.args]
            for k in e.keywords:
                k.value = self.value(k.value)
        elif isinstance(e.func, ast.Name) and called in self.bound and called not in self.imported:
            # A function held in a variable.
            e.args = [self.value(x) for x in e.args]
            for k in e.keywords:
                k.value = self.value(k.value)
        kw = {k.arg: k.value for k in e.keywords}
        a = e.args
        if m.startswith("operator."):
            f = m.split(".")[1]
            if f == "itemgetter" and len(a) == 1 and isinstance(a[0], ast.Starred):
                return self.template("itemgetter_n", e, [a[0].value])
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
        if m == "math.prod" and len(a) == 1 and (("a product of any numbers", *place(e)) in getattr(self.module, "hints", ()) or kw):
            return self.template("product_of", e, [a[0], kw.get("start") or ast.copy_location(ast.Constant(1), e)])
        if m == "dict" and len(a) == 1 and ("pairs of any length", *place(e)) in getattr(self.module, "hints", ()):
            return self.template("dict_of_pairs", e, a)
        if m == "sum" and ("sum of members", *place(e)) in getattr(self.module, "hints", ()):
            return ast.copy_location(ast.Call(e.func, [expr("(m_.value for m_ in xs_)", e, xs_=a[0]), *a[1:]], e.keywords), e)
        if m == "sum" and ("sum of a mix", *place(e)) in getattr(self.module, "hints", ()):
            return self.template("sum_mix", e, [a[0], (a[1:] + [*kw.values()] or [ast.copy_location(ast.Constant(0), e)])[0]])
        if m == "sum" and ("sum of objects", *place(e)) in getattr(self.module, "hints", ()):
            return self.template("sum_from" if len(a) + len(kw) > 1 else "sum_objects", e, [*a, *kw.values()])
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
            if set(kw) == {"repeat"} and not (isinstance(rep, ast.Constant) and isinstance(rep.value, int) and 0 < rep.value < 9) and len(a) == 1 and not isinstance(a[0], ast.Starred):
                return self.template("product_n", e, [a[0], rep])
            if set(kw) <= {"repeat"} and (any(isinstance(x, ast.Starred) for x in a) or rep and not isinstance(rep, ast.Constant)):
                return self.template("product_pools", e, [a[0].value if len(a) == 1 and isinstance(a[0], ast.Starred) else ast.copy_location(ast.List([x if isinstance(x, ast.Starred) else ast.copy_location(ast.Call(name("list", e), [x], []), e) for x in a], ast.Load()), e), rep or ast.copy_location(ast.Constant(1), e)])
            if set(kw) - {"repeat"} or rep and not isinstance(rep, ast.Constant) or not a or any(isinstance(x, ast.Starred) for x in a):
                raise Refused(e.lineno, "this use of product is not supported yet")
            ps = [f"xs{i}" for i in range(len(a))]
            return self.template(self.pool(e, f, len(a) * (rep.value if rep else 1), ps), e, a)
        if f in ("combinations", "permutations", "combinations_with_replacement"):
            r = a[1] if len(a) > 1 else kw.get("r")
            if r is None and f == "permutations":
                return self.template(f, e, a)
            if r is not None and (not isinstance(r, ast.Constant) or not 0 < r.value < 9):
                return self.template(f + "_n", e, [a[0], r])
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
        if f == "zip_longest" and len(a) == 1 and isinstance(a[0], ast.Starred):
            return self.template("zip_longest_n", e, [a[0].value, kw.get("fillvalue") or ast.copy_location(ast.Constant(None), e)])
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
        if any(isinstance(x, ast.Starred) for x in a) and m not in ("heapq.merge",) and not (isinstance(e.func, ast.Attribute) and e.func.attr in ("union", "intersection", "difference", "update", "difference_update", "intersection_update")):
            return None
        if m in ("math.gcd", "math.lcm") and len(a) > 2 and not kw:
            out = a[0]
            for x in a[1:]:
                out = ast.copy_location(ast.Call(e.func, [out, x], []), e)
            return out
        if m == "math.isclose" and len(a) == 2:
            o = opts("rel_tol abs_tol", 1e-9, 0.0)
            return self.template("isclose", e, [*a, *o])
        if getattr(self.module, "has_random", False) and isinstance(e.func, ast.Attribute) and e.func.attr in chance.TYPED and e.func.attr not in self.methods_named():
            return chance.call(self, e, a, kw)
        if m == "heapq.merge" and a and set(kw) - {"key"} == {"reverse"} and isinstance(kw["reverse"], ast.Constant):
            down = kw.pop("reverse").value
            if down and not any(isinstance(x, ast.Starred) for x in a):
                return self.template("heap_merge_down", e, [ast.copy_location(ast.List(a, ast.Load()), e), kw.get("key") or expr("lambda x: x", e)])
        if m == "heapq.merge" and a and not set(kw) - {"key"}:
            xs = a[0].value if len(a) == 1 and isinstance(a[0], ast.Starred) else ast.copy_location(ast.List(a, ast.Load()), e)
            return self.template("heap_merge", e, [xs, kw.get("key") or expr("lambda x: x", e)]) if not any(isinstance(x, ast.Starred) for x in a) or len(a) == 1 else None
        if m in ("bisect.bisect_left", "bisect.bisect_right", "bisect.bisect", "bisect.insort", "bisect.insort_right") and set(kw) == {"key"} and len(a) == 2:
            return self.template({"bisect_left": "bisect_left_key", "insort": "insort_key", "insort_right": "insort_key"}.get(m[7:], "bisect_right_key"), e, [*a, kw["key"]])
        if m == "iter" and m not in self.bound and len(a) == 2 and not kw:
            return self.template("iter_until", e, a)
        if (m == "sorted" and m not in self.bound and len(a) == 1) and isinstance(kw.get("key"), ast.Call) and self.full(kw["key"].func) == "functools.cmp_to_key":
            if "reverse" in kw:
                return self.template("sorted_cmp_reverse", e, [a[0], kw["key"].args[0], kw["reverse"]])
            return self.template("sorted_cmp", e, [a[0], kw["key"].args[0]])
        if m == "map" and len(a) > 1 and isinstance(f := a[0], ast.Lambda) and getattr(f, "optional", None) and 0 < (n := len(f.args.args) - len(a) + 1) <= len(f.optional) and m not in self.bound:
            # map gives no value for the last parameters.
            f.args.args, last = f.args.args[:-n], dict(zip([p.arg for p in f.args.args[-n:]], f.optional[-n:]))

            class Give(ast.NodeTransformer):
                def visit_Name(self, x):
                    return copy.deepcopy(last.get(x.id, x))
            f.body, f.optional = Give().visit(f.body), f.optional[:-n]
        if m == "map" and len(a) > 2 and m not in self.bound:
            q = range(len(a) - 1)
            xs, ys = ", ".join(f"x{i}" for i in q), ", ".join(f"y{i}" for i in q)
            return self.template(ast.parse(f"def map_{len(q)}(f, {xs}):\n for {ys} in zip({xs}):\n  yield f({ys})").body[0], e, a)
        if m == "functools.partial" and a:
            f, given = a[0], a[1:]
            if isinstance(f, ast.Lambda) and kw.keys() - {x.arg for x in f.args.args} and isinstance(f.body, ast.Call) and isinstance(f.body.func, ast.Attribute) and [ast.unparse(x) for x in f.body.args] == [x.arg for x in f.args.args]:
                f = f.body.func  # a method that has been written as a lambda, which only shows its positional parameters
            g, skip = None, 0
            if isinstance(f, ast.Name) and f.id in getattr(self, "freed", {}):
                g = self.freed[f.id]
            elif isinstance(f, ast.Name) and f.id in self.functions:
                g = next(g for g in ast.walk(self.module) if isinstance(g, ast.FunctionDef) and g.name == f.id)
            elif isinstance(f, ast.Name) and f.id in self.classes:
                g = next((g for g in self.classes[f.id].body if isinstance(g, ast.FunctionDef) and g.name == "__init__"), None)
                skip = 1
                if g is None:
                    fields = [x for x in self.classes[f.id].body if isinstance(x, ast.AnnAssign)]
                    g = ast.FunctionDef("f", ast.arguments([], [ast.arg(x.target.id) for x in fields], None, [], [], None, [ast.copy_location(ast.Constant(None), e) for x in fields if x.value]), [], []) if fields and all(x.value is None or isinstance(x.value, ast.Constant) for x in fields) else None
                    skip = 0
                    if g:
                        g.args.defaults = [x.value for x in fields if x.value]
            elif isinstance(f, ast.Lambda):
                g = f
            elif isinstance(f, ast.Attribute):
                # A method of an object, or one that was a static or class method.
                gs = [g for k in self.classes.values() if not (isinstance(f.value, ast.Name) and f.value.id == "self") or k is self.cls for g in k.body if isinstance(g, ast.FunctionDef) and g.name == f.attr]
                shape = {ast.dump(g.args) for g in gs}
                g, skip = (gs[0], 1) if len(shape) == 1 else (None, 0)
            elif isinstance(f, ast.Name):
                # The function that a decorator gets: the decorated functions show how many parameters it has.
                homes = [d for d in ast.walk(self.module) if isinstance(d, ast.FunctionDef) and d.args.args and d.args.args[0].arg == f.id]
                called = lambda k, x: isinstance(k := k.func if isinstance(k, ast.Call) else k, ast.Name) and k.id in x
                makers = {h.name for d in homes for h in ast.walk(self.module) if isinstance(h, ast.FunctionDef) and (h is d or d in h.body)}
                gs = [x for x in ast.walk(self.module) if isinstance(x, ast.FunctionDef) and (any(called(d, makers) for d in x.decorator_list) or any(isinstance(c, ast.Call) and called(c.func, makers) and len(c.args) == 1 and ast.unparse(c.args[0]) == x.name for c in ast.walk(self.module)))]
                if len(homes) == 1 and gs and len({len(x.args.args) for x in gs}) == 1 and not any(x.args.defaults or x.args.vararg or x.args.kwarg or x.args.kwonlyargs for x in gs) and not kw:
                    g = ast.FunctionDef("f", ast.arguments([], [ast.arg(f"q{i}") for i in range(len(gs[0].args.args))], None, [], [], None, []), [], [])
                    f = ast.copy_location(ast.Lambda(ast.arguments([], [ast.arg(f"q{i}") for i in range(len(g.args.args))], None, [], [], None, []), ast.Call(f, [ast.Name(f"q{i}", ast.Load()) for i in range(len(g.args.args))], [])), f)
                    ast.fix_missing_locations(f)
            if g is not None and not (g.args.vararg and (g.args.kwonlyargs or kw) or g.args.kwarg or g.args.posonlyargs) and None not in kw and not any(isinstance(x, ast.Starred) for x in given):
                ps = g.args.args[skip:]
                opt = dict(zip([p.arg for p in ps[len(ps) - len(g.args.defaults):]], g.args.defaults)) if g.args.defaults else {}
                rest = [x.arg for x in ps[len(given):]]
                # After a keyword argument has been given, the later ones can only be passed by name.
                cut = next((i for i, x in enumerate(rest) if x in kw), len(rest))
                after = [x for x in rest[cut:] if x not in kw]
                only = {x.arg: v for x, v in zip(g.args.kwonlyargs, g.args.kw_defaults)}
                many = g.args.vararg and [g.args.vararg.arg] or []
                if all(x in opt for x in after) and set(kw) <= {*rest, *only} and all(v for x, v in only.items() if x not in kw):
                    rest = rest[:cut]
                    held = [*(("g_f", f) for _ in range(isinstance(f, (ast.Attribute, ast.Lambda)))), *((f"g_{i}", x) for i, x in enumerate(given)), *((f"k_{k}", x) for k, x in kw.items())]
                    if isinstance(f, ast.Attribute):
                        held[0] = ("g_f", f.value)
                    call = {ast.Attribute: f"g_f.{getattr(f, 'attr', '')}", ast.Lambda: "g_f"}.get(type(f)) or f.id
                    text = f"lambda {', '.join('p_' + r for r in rest + many)}: {call}({', '.join([f'g_{i}' for i in range(len(given))] + ['p_' + r for r in rest] + ['*p_' + r for r in many] + [f'{k}=k_{k}' for k in kw])})"
                    lam = expr(text.replace(call, "g_static") if "$" in call else text, e)
                    for n in ast.walk(lam):
                        if isinstance(n, ast.Name) and n.id == "g_static":
                            n.id = call
                    lam.optional, lam.rest, lam.called = [copy.deepcopy(opt[r]) for r in rest if r in opt], bool(many), f.id if isinstance(f, ast.Name) else ast.unparse(f)[:30]
                    if all(isinstance(x, ast.Constant) for _, x in held):
                        d = dict(held)

                        class Put(ast.NodeTransformer):
                            def visit_Name(self, n):
                                return copy.deepcopy(d.get(n.id, n))
                        lam.body = Put().visit(lam.body)
                        return lam
                    make = expr_stmt(f"def partial({', '.join(n for n, _ in held)}): return 0", e)
                    make.body[0].value = lam
                    return self.template(make, e, [x for _, x in held])
            if isinstance(f, ast.Name) and f.id == "int" and f.id not in self.bound and set(kw) == {"base"}:
                return expr("lambda a: int(a, b)", e, b=kw["base"])
            if isinstance(f, ast.Name) and f.id in ("pow", "max", "min") and f.id not in self.bound and len(given) == 1 and isinstance(given[0], (ast.Constant, ast.Name)) and not kw:
                return expr("lambda a: f(b, a)", e, f=f, b=given[0])
        if m == "re.escape" and len(a) == 1 and ("escaping text", *place(e)) in getattr(self.module, "hints", ()):
            return expr("''.join(['\\\\' + c_ if c_ in S else c_ for c_ in X])", e, X=a[0], S=const("()[]{}?*+-|^$\\.&~# \t\n\r\v\f"))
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
        if m == "statistics.quantiles" and len(a) == 1 and not set(kw) - {"n", "method"} and isinstance(kw.get("method", const("exclusive")), ast.Constant):
            return self.template("quantiles_" + str(kw.get("method", const("exclusive")).value), e, [a[0], kw.get("n") or const(4)])
        if m in ("calendar.isleap", "calendar.monthrange", "calendar.monthcalendar", "calendar.weekday") and not kw:
            return self.template(m[9:], e, a)
        if m in ("json.loads", "json.load") and len(a) == 1 and (not kw or set(kw) == {"strict"} and isinstance(kw["strict"], ast.Constant)):
            x = a[0]
            if m == "json.load":
                if ast.unparse(x) != "sys.stdin":
                    raise Refused(e.lineno, "json.load is only supported on sys.stdin")
                x = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(x, "read", ast.Load()), e), [], []), e)
            return native("native_loads", x, const(not kw or bool(kw["strict"].value)))
        if m == "json.loads" and len(a) == 1 and set(kw) == {"parse_float"} and self.full(kw["parse_float"]) == "decimal.Decimal":
            return native("native_loadsdec", a[0])
        if m in ("unicodedata.normalize", "unicodedata.combining", "unicodedata.category") and not kw and len(a) == 1 + (m[12] == "n"):
            return native("native_" + m[12:], *a)
        if m in ("json.dumps", "json.dump") and not set(kw) - {"sort_keys", "indent", "separators", "ensure_ascii", "default"} and len(a) == (1 if m == "json.dumps" else 2):
            sep = kw.get("separators")
            if sep is not None and not (isinstance(sep, ast.Tuple) and all(isinstance(x, ast.Constant) for x in sep.elts)) or any(not isinstance(v, ast.Constant) for k, v in kw.items() if k not in ("separators", "default")):
                raise Refused(e.lineno, "json options need constant values")
            ind = kw["indent"].value if "indent" in kw else None
            item, key = [x.value for x in sep.elts] if sep is not None else (", " if ind is None else ",", ": ")
            pad = " " * ind if isinstance(ind, int) else ind
            out = native("native_dumps", a[0], const(item), const(key), const(pad), const(bool("sort_keys" in kw and kw["sort_keys"].value)), const("ensure_ascii" not in kw or bool(kw["ensure_ascii"].value)), *([ast.copy_location(ast.Lambda(ast.arguments([], [ast.copy_location(ast.arg("value_"), e)], None, [], [], None, []), kw["default"]), e)] if "default" in kw else []))
            return out if m == "json.dumps" else ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(a[1], "write", ast.Load()), e), [out], []), e)
        if m in ("time.time", "time.perf_counter", "time.monotonic", "time.process_time") and not a:
            return native("native_now" if m == "time.time" else "native_clock")
        if m == "time.sleep" and len(a) == 1:
            return native("native_sleep", a[0])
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
            if not set(kw) - {"file", "sep", "end", "flush"}:
                parts = [expr("str(x)", e, x=x) if not isinstance(x, ast.Starred) else ast.copy_location(ast.Starred(expr("[str(x_) for x_ in x]", e, x=x.value), ast.Load()), e) for x in a]
                text = expr("s.join(xs) + t", e, s=kw.get("sep") or const(" "), xs=ast.copy_location(ast.List(parts, ast.Load()), e), t=kw.get("end") or const("\n"))
                return ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(kw["file"], "write", ast.Load()), e), [text], []), e)
        if not isinstance(f, ast.Attribute):
            return None
        if ast.unparse(f.value) == "str" and f.attr == "maketrans":
            return native("native_maketrans", *a, *([const("")] if len(a) == 2 else [])) if len(a) in (2, 3) else self.template("maketrans_dict", e, a)
        if ast.unparse(f) == "sys.stdout.writelines" and len(a) == 1:
            return expr("sys_write(''.join(x))", e, sys_write=ast.copy_location(ast.Attribute(f.value, "write", ast.Load()), e), x=a[0])
        if f.attr in ("union", "intersection", "difference") and not kw and not any(isinstance(g, ast.FunctionDef) and g.name == f.attr for c in self.classes.values() for g in c.body):
            if f.attr != "difference" and isinstance(f.value, ast.Name) and f.value.id in ("set", "frozenset") and f.value.id not in self.bound:
                xs = a[0].value if len(a) == 1 and isinstance(a[0], ast.Starred) else ast.copy_location(ast.List(a, ast.Load()), e) if not any(isinstance(x, ast.Starred) for x in a) else None
                if xs is not None:
                    made = self.template("intersection", e, [xs]) if f.attr == "intersection" else self.template("union", e, [ast.copy_location(ast.List([], ast.Load()), e), xs])
                    return ast.copy_location(ast.Call(f.value, [made], []), e) if f.value.id == "frozenset" else made
            elif f.attr == "union" and (len(a) > 1 or a and isinstance(a[0], ast.Starred)):
                xs = a[0].value if len(a) == 1 else ast.copy_location(ast.List(a, ast.Load()), e) if not any(isinstance(x, ast.Starred) for x in a) else None
                if xs is not None:
                    return self.template("union_like", e, [f.value, xs])
            if f.attr != "union" or len(a) > 1:  # x.intersection(*xs, y): one step after the other
                made, plain = f.value, []
                if any(isinstance(x, ast.Starred) for x in a):
                    for x in a:
                        made = self.template(f.attr + "_like", e, [made, x.value]) if isinstance(x, ast.Starred) else ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(made, f.attr, ast.Load()), e), [x], []), e)
                    return made
                if not a and f.attr != "union":
                    return ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(f.value, "copy", ast.Load()), e), [], []), e)
        if f.attr in ("update", "difference_update", "intersection_update") and not kw and len(a) == 1 and isinstance(a[0], ast.Starred) and not any(isinstance(g, ast.FunctionDef) and g.name == f.attr for c in self.classes.values() for g in c.body):
            return self.template("each_" + f.attr, e, [f.value, a[0].value])
        if (f.attr, len(a)) in (("elements", 0), ("subtract", 1)) and not kw and not any(f.attr in [x.name for x in c.body if isinstance(x, ast.FunctionDef)] for c in self.classes.values()):
            return self.template(f.attr, e, [f.value, *a])
        w = self.writers.get(f.value.id) if isinstance(f.value, ast.Name) else None
        if w and len(a) == 1 or w and f.attr == "writeheader":
            out, delim, end, fields, fill, loose = w
            row = a[0] if a else fields
            put = lambda r: ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(copy.deepcopy(out), "write", ast.Load()), e), [native("native_csvrow", r, const(delim) if isinstance(delim, str) else copy.deepcopy(delim), const(end))], []), e)
            if fields is not None and f.attr != "writeheader":
                one = lambda r: self.template("dict_row_any" if loose else "dict_row", e, [r, copy.deepcopy(fields), const(fill)])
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
        # Whether sys.stdin is used for anything but reading all of it, where newline="" would make a difference.
        whole = {id(n.value) for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and n.attr in ("read", "reconfigure", "buffer")}
        self.input_lines = any(ast.unparse(n) == "sys.stdin" and id(n) not in whole for n in ast.walk(self.module) if isinstance(n, ast.Attribute)) or any(isinstance(n, ast.Name) and n.id == "input" for n in ast.walk(self.module))
        made = lambda s: isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Call) and self.full(s.value.func) in ("csv.writer", "csv.DictWriter")
        count = 0
        for b in [b for h in ast.walk(self.module) for b in (getattr(h, "body", None), getattr(h, "orelse", None), getattr(h, "finalbody", None)) if isinstance(b, list)]:
            for i, s in enumerate(b):
                if made(s):
                    # A name of its own for each writer, up to where the name is bound again.
                    old, count = s.targets[0].id, count + 1
                    s.targets[0].id = new = f"{old}$w{count}"

                    def names(x):
                        """The uses of the old name in x, without those in functions and comprehensions that bind it themselves."""
                        if isinstance(x, (ast.Lambda, ast.FunctionDef, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) and any(isinstance(n, ast.arg) and n.arg == old or isinstance(n, ast.Name) and n.id == old and not isinstance(n.ctx, ast.Load) for n in ast.walk(x)):
                            return []
                        return ([x] if isinstance(x, ast.Name) and x.id == old else []) + [n for y in ast.iter_child_nodes(x) for n in names(y)]
                    for x in b[i + 1:]:
                        if any(not isinstance(n.ctx, ast.Load) for n in names(x)):
                            break
                        for n in names(x):
                            n.id = new
        stores = [n.id for n in ast.walk(self.module) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]

        class Drop(ast.NodeTransformer):
            def visit_Assign(this, s):
                v, t = s.value, s.targets[0]
                m = self.full(v.func) if isinstance(v, ast.Call) else None
                if m not in ("csv.writer", "csv.DictWriter") or not isinstance(t, ast.Name) or stores.count(t.id) != 1 or not v.args:
                    return s
                kw = {k.arg: k.value for k in v.keywords}
                fields = (v.args[1] if len(v.args) > 1 else kw.pop("fieldnames", None)) if m == "csv.DictWriter" else None
                minimal = kw.pop("quoting", None)
                extra = kw.pop("extrasaction", None)
                if minimal is not None and ast.unparse(minimal) not in ("csv.QUOTE_MINIMAL", "0") or extra is not None and ast.unparse(extra) not in ("'ignore'", "'raise'"):
                    raise Refused(s.lineno, "this csv writer is not supported yet")
                if set(kw) - {"delimiter", "lineterminator", "restval"} or any(not isinstance(x, ast.Constant) and not (k == "delimiter" and isinstance(x, (ast.Name, ast.Attribute))) for k, x in kw.items()) or m == "csv.DictWriter" and fields is None or not isinstance(v.args[0], (ast.Name, ast.Attribute)):
                    raise Refused(s.lineno, "this csv writer is not supported yet")
                val = lambda k, d: (kw[k].value if isinstance(kw[k], ast.Constant) else kw[k]) if k in kw else d
                self.writers[t.id] = v.args[0], val("delimiter", ","), val("lineterminator", "\r\n"), None, val("restval", ""), False
                if fields is None:
                    return ast.copy_location(ast.Pass(), s)
                f = t.id + "$fields"
                self.writers[t.id] = *self.writers[t.id][:3], name(f, s), val("restval", ""), extra is not None and extra.value == "ignore"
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

    def visit_Assign(self, s):
        t = s.targets[0]
        self.target = t.id if isinstance(t, ast.Name) else t.attr if isinstance(t, ast.Attribute) else None
        self.generic_visit(s)
        self.target = t.id if isinstance(t, ast.Name) else t.attr if isinstance(t, ast.Attribute) else None
        if self.function is not None and isinstance(t, ast.Name) and not any(isinstance(n, (ast.Global, ast.Nonlocal)) and t.id in n.names for n in ast.walk(self.function)):
            self.within = self.function  # a local variable: only the calls in this function count
        s.value = self.value(s.value)
        self.target = self.within = None
        return s

    def visit_ListComp(self, e):
        self.generic_visit(e)
        e.elt = self.value(e.elt)
        return e

    visit_SetComp = visit_ListComp

    def visit_ExceptHandler(self, h):
        h.type = h.type and (h.type if isinstance(h.type, ast.Name) else ast.copy_location(ast.Tuple([self.visit(x) for x in h.type.elts], ast.Load()), h.type) if isinstance(h.type, ast.Tuple) else self.visit(h.type))
        h.body = [y for s in h.body for y in (lambda r: r if isinstance(r, list) else [r] if r is not None else [])(self.visit(s))]
        return h

    def visit_BoolOp(self, e):
        self.generic_visit(e)
        e.values = [self.value(x) for x in e.values]
        return e

    def visit_NamedExpr(self, e):
        self.target = e.target.id
        self.generic_visit(e)
        self.target = e.target.id
        e.value = self.value(e.value)
        self.target = None
        return e

    def visit_Yield(self, e):
        self.generic_visit(e)
        e.value = self.value(e.value) if e.value is not None else None
        return e

    def visit_DictComp(self, e):
        self.generic_visit(e)
        e.value = self.value(e.value)
        return e

    def visit_Return(self, s):
        self.generic_visit(s)
        s.value = self.value(s.value) if s.value is not None else None
        return s

    def visit_AnnAssign(self, s):
        if s.value is not None:
            s.value = self.value(self.visit(s.value))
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
        if len(n.ops) > 1 and any(h[0] == "a long comparison" and h[1:4] == place(n)[:3] for h in self.module.hints):
            # a < f() < g() becomes a < (t := f()) and t < g().
            tests, left = [], n.left
            for op, right in zip(n.ops, n.comparators):
                keep = right
                if not isinstance(right, ast.Constant):
                    t = self.fresh("between")
                    right, keep = ast.copy_location(ast.NamedExpr(name(t, n, ast.Store()), right), n), name(t, n)
                tests.append(ast.copy_location(ast.Compare(left, [op], [right]), n))
                left = keep
            last = tests[-1].comparators[0]
            if isinstance(last, ast.NamedExpr):
                tests[-1].comparators[0] = last.value
            return self.visit(ast.copy_location(ast.BoolOp(ast.And(), tests), n))
        n.comparators = [self.members_of(x) if isinstance(o, (ast.In, ast.NotIn)) else x for o, x in zip(n.ops, n.comparators)]
        kind = lambda x: isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "type" and "type" not in self.bound and len(x.args) == 1
        xs = [n.left, *n.comparators]
        if len(xs) == 2 and any(kind(x) for x in xs) and isinstance(n.ops[0], (ast.Is, ast.IsNot, ast.Eq, ast.NotEq, ast.In, ast.NotIn)):
            known = {"int", "str", "float", "bool", "list", "dict", "set", "tuple", "frozenset"} - self.bound | set(self.classes)
            t, k, op = n.left, n.comparators[0], type(n.ops[0])
            ks = k.elts if isinstance(k, (ast.Tuple, ast.Set, ast.List)) and op in (ast.In, ast.NotIn) else [k] if op not in (ast.In, ast.NotIn) else []
            if kind(t) and ks and all(isinstance(x, ast.Name) and x.id in known for x in ks):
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

            def whole(new, old):  # the name with what tells it from the same name in another file
                new.whole = True
                return ast.copy_location(new, old)
            text = lambda x: whole(ast.Constant(x.id), x) if isinstance(x, ast.Name) and x.id in known else whole(ast.Attribute(x, "__name__", ast.Load()), x) if kind(x) else ast.copy_location(ast.Tuple([text(y) for y in x.elts], ast.Load()), x) if isinstance(x, ast.Tuple) else x
            n.left, n.comparators = text(n.left), [text(n.comparators[0])]
            n.ops = [{ast.Is: ast.Eq, ast.IsNot: ast.NotEq}.get(type(n.ops[0]), type(n.ops[0]))()]
        self.generic_visit(n)
        if self.class_values:
            n.left, n.comparators = self.value(n.left), [self.value(x) for x in n.comparators]
        else:
            fun = lambda x: self.value(x) if isinstance(x, ast.Name) and x.id not in ("int", "str", "float", "bool", "list", "tuple", "dict", "set", "type", "object") else x
            n.left, n.comparators = fun(n.left), [fun(x) for x in n.comparators]
        return n

    def visit_Expr(self, s):
        c = s.value
        if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "sort" and not c.args and any(k.arg == "key" and isinstance(k.value, ast.Call) and self.full(k.value.func) == "functools.cmp_to_key" for k in c.keywords):
            new = expr("sorted(x)", s, x=c.func.value)
            new.keywords = c.keywords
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
        around, self.function = self.function, f
        cache = [d for d in f.decorator_list if (self.full(d.func if isinstance(d, ast.Call) else d) or "") in ("functools.cache", "functools.lru_cache")]
        f.args = self.visit(f.args)
        f.body = [x for s in f.body for x in (lambda r: r if isinstance(r, list) else [r])(self.visit(s))]
        self.cls, self.function = keep, around
        if not cache:
            return f
        d = cache[0]
        size = (d.args + [k.value for k in d.keywords]) if isinstance(d, ast.Call) else []
        ps = [a.arg for a in f.args.args]
        if len(f.decorator_list) != 1 or len(ps) != len(f.args.args + f.args.kwonlyargs + f.args.posonlyargs) or not all(isinstance(d, ast.Constant) for d in f.args.defaults) or keep is not None or not ps or any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == f.name and n.attr in ("cache_info", "cache_clear", "cache_parameters", "__wrapped__", "__name__") for n in ast.walk(self.module)):
            raise Refused(f.lineno, "this cached function is not supported yet")
        # A bounded cache only changes how often the function runs, unless running it has effects.
        memo, raw = f.name + "$memo", f.name + "$raw"
        key = ps[0] if len(ps) == 1 else f"({', '.join(ps)})"
        new = ast.parse(f"M = {{}}\ndef F({', '.join(p + (f'={ast.unparse(f.args.defaults[i])}' if (i := k - len(ps) + len(f.args.defaults)) >= 0 else '') for k, p in enumerate(ps))}):\n key = {key}\n if key in M: return M[key]\n result = R({', '.join(ps)})\n M[key] = result\n return result").body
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
        for n in own(s.body + s.orelse + [x for h in s.handlers for x in h.body]):
            n.watched = isinstance(n, ast.Yield)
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
        named = lambda p: any(isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name or isinstance(n, ast.MatchMapping) and n.rest for n in ast.walk(p))

        def ways(p):
            """The patterns that a pattern with names inside | stands for."""
            if isinstance(p, ast.MatchOr) and named(p):
                return [w for x in p.patterns for w in ways(x)]
            if not any(isinstance(n, ast.MatchOr) and named(n) for n in ast.walk(p)):
                return [p]
            if isinstance(p, ast.MatchAs):
                return [ast.copy_location(ast.MatchAs(w, p.name), p) for w in ways(p.pattern)]
            keys = [k for k in ("patterns", "kwd_patterns") if hasattr(p, k)]
            out = [copy.copy(p)]
            for k in keys:
                for i, x in enumerate(getattr(p, k)):
                    new = []
                    for w in ways(x):
                        for q in out:
                            q = copy.copy(q)
                            setattr(q, k, [*getattr(q, k)[:i], w, *getattr(q, k)[i + 1:]])
                            new.append(q)
                    out = new
            return out
        for c in m.cases:
            all_ = ways(c.pattern)
            if len(all_) > 32 or c.guard and len(all_) > 1 and not isinstance(c.pattern, ast.MatchOr):
                raise Refused(c.pattern.lineno, "names inside | patterns are not supported yet")
            cases += [ast.match_case(copy.deepcopy(p), copy.deepcopy(c.guard), copy.deepcopy(c.body)) for p in all_] if len(all_) > 1 else [c]
        m.cases = cases
        for c in cases:
            tests, binds = [], []
            self.pattern(c.pattern, subject, tests, binds)
            at = c.pattern
            if c.guard:
                if binds and self.guarded(m, c, {n for n, _ in binds}):
                    # The names get their values before the guard is tested, and keep them.
                    tests += [ast.copy_location(ast.BoolOp(ast.Or(), [expr("(x := y) is None", at, y=v), ast.copy_location(ast.Constant(True), at)]), at) for n, v in binds]
                    k = len(tests) - len(binds)
                    for t, (n, _) in zip(tests[k:], binds):
                        t.values[0].left.target.id = n
                    binds = []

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
        # A function inside f that has a parameter of that name does not see this one.
        rebound |= {id(n) for g in ast.walk(f) if g is not f and isinstance(g, (ast.FunctionDef, ast.Lambda)) for n in ast.walk(g) if isinstance(n, ast.Name) and n.id in {a.arg for a in g.args.posonlyargs + g.args.args + g.args.kwonlyargs}}
        for g in ast.walk(f):
            if isinstance(g, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):  # its own variables of that name
                own = {n.id for k in g.generators for n in ast.walk(k.target) if isinstance(n, ast.Name)}
                first = {id(n) for n in ast.walk(g.generators[0].iter)}
                rebound |= {id(n) for n in ast.walk(g) if isinstance(n, ast.Name) and n.id in own and id(n) not in first}
        if any(isinstance(n, ast.Name) and n.id in names and isinstance(n.ctx, ast.Load) and id(n) not in inside | rebound for n in ast.walk(f)):
            return True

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
            if c in ("int", "str", "float", "bool", "list", "tuple", "dict", "set", "frozenset"):
                if len(p.patterns) == 1:
                    self.pattern(p.patterns[0], x, tests, binds)
                elif p.patterns:
                    raise Refused(p.lineno, "this class pattern is not supported yet")
            else:
                if c not in self.classes:
                    if p.patterns or p.kwd_attrs or c not in ("Clock_", "date$", "datetime$", "timedelta$", "Decimal", "Fraction"):
                        raise Refused(p.lineno, "this class pattern is not supported yet")
                    return
                fields = [s.target.id for s in self.classes[c].body if isinstance(s, ast.AnnAssign)]
                for f, q in [*zip(fields, p.patterns), *zip(p.kwd_attrs, p.kwd_patterns)]:
                    self.pattern(q, expr("x." + f, p, x=x), tests, binds)
        elif isinstance(p, T.MatchMapping):
            tests.append(expr("isinstance(x, dict)", p, x=x))
            for k, q in zip(p.keys, p.patterns):
                tests.append(expr("k in x", p, x=x, k=self.visit(k)))
                self.pattern(q, expr("x[k]", p, x=x, k=k), tests, binds)
            if p.rest:
                binds.append((p.rest, expr("{k_: v_ for k_, v_ in x.items() if k_ not in ks}", p, x=x, ks=ast.copy_location(ast.List(list(p.keys), ast.Load()), p))))
        else:
            raise Refused(p.lineno, "this pattern is not supported yet")


class Local(ast.NodeTransformer):
    """Inside a class body, a bare name may refer to an earlier class attribute."""

    def __init__(self, d, c):
        self.d, self.c = d, c

    def visit_Name(self, n):
        g = self.d.shared.get((self.c.name, n.id))
        return name(g, n) if g else n
