"""Rewrite Python features into simpler Python before type inference.

This covers match statements, finally, caching decorators, class attributes, static methods, enumerations,
the operator module, and itertools functions, which are copied from the templates below for each use.
"""
import ast
import copy
import string

from classes import Classes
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
TEMPLATES = {f.name: f for f in ast.parse(TEMPLATES).body}
BUILTINS = {"max": "max(a, b)", "min": "min(a, b)"} | {f: "{}(a)" for f in ("int", "str", "float", "bool", "len", "abs", "sum", "sorted", "list", "tuple", "set", "ord", "chr", "round", "repr")}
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
        self.classes = {c.name: c for c in module.body if isinstance(c, ast.ClassDef)}
        self.functions = {f.name for f in ast.walk(module) if isinstance(f, ast.FunctionDef)}
        self.bound = self.functions | {n.id for n in ast.walk(module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.arg for n in ast.walk(module) if isinstance(n, ast.arg)}
        self.shared, self.static, self.cls = {}, {}, None
        self.enums = {}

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
        if bases in (["enum.Enum"], ["enum.IntEnum"]):
            return self.enum(c, bases[0])
        data = "dataclass" in deco or bases in (["typing.NamedTuple"], ["$namedtuple"])
        c.before, c.after, body = [], [], []
        written = {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load)}
        for s in c.body:
            target = s.targets[0] if isinstance(s, ast.Assign) and len(s.targets) == 1 else s.target if isinstance(s, ast.AnnAssign) and s.value is not None else None
            constant = isinstance(target, ast.Name) and target.id != "__slots__" and (not data or isinstance(s, ast.Assign) or "ClassVar" in ast.unparse(s.annotation))
            if constant:
                if target.id in written:
                    raise Refused(s.lineno, "assigning to a class attribute through an object is not supported yet")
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

    def enum(self, c, base):
        names, count, c.after, methods = [], 0, [], []
        for s in c.body:
            if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name):
                v = s.value
                if isinstance(v, ast.Call) and (self.full(v.func) == "enum.auto"):
                    v = ast.copy_location(ast.Constant(count + 1), v)
                count = v.value if isinstance(v, ast.Constant) and type(v.value) is int else count
                names.append(s.targets[0].id)
                g = f"{c.name}${names[-1]}"
                self.shared[c.name, names[-1]] = g
                c.after.append(ast.copy_location(ast.Assign([name(g, s, ast.Store())], ast.copy_location(ast.Call(name(c.name, s), [ast.copy_location(ast.Constant(names[-1]), s), v], []), s)), s))
            elif isinstance(s, ast.FunctionDef):
                methods.append(s)
            elif not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) or isinstance(s, ast.Pass)):
                raise Refused(s.lineno, "this enumeration body is not supported yet")
        if base != "enum.Enum" or not names:
            raise Refused(c.lineno, "this kind of enumeration is not supported yet")
        self.enums[c.name] = names
        c.bases = []
        new = ast.parse(f"class C:\n def __init__(self, name, value):\n  self.name = name\n  self.value = value\n def __str__(self):\n  return '{c.name}.' + self.name\n def __repr__(self):\n  return f'<{c.name}.{{self.name}}: {{self.value!r}}>'").body[0].body
        for n in new:
            for x in ast.walk(n):
                x.lineno, x.col_offset = c.lineno, 0
        given = {m.name for m in methods}
        c.body = [n for n in new if n.name not in given] + methods

    def visit_ClassDef(self, c):
        self.cls = c
        c.body = [x for s in c.body for x in (lambda r: r if isinstance(r, list) else [r])(self.visit(s))]
        self.cls = None
        return c

    # ----- names and calls -----
    def value(self, x):
        """A builtin stored or passed as a value becomes a lambda."""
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
        if m in ("sys.set_int_max_str_digits",):
            return ast.copy_location(ast.Constant(None), e)
        if m == "hasattr" and len(e.args) == 2 and isinstance(e.args[0], ast.Name) and self.mods.get(e.args[0].id) == "sys" and isinstance(e.args[1], ast.Constant):
            import sys
            return ast.copy_location(ast.Constant(hasattr(sys, e.args[1].value)), e)
        # Whole-input reads that go around the text layer.
        if isinstance(e.func, ast.Attribute) and e.func.attr == "decode" and isinstance(e.func.value, ast.Call) and ast.unparse(e.func.value.func) == "sys.stdin.buffer.read" and not e.func.value.args:
            opts = dict(zip(["encoding", "errors"], e.args)) | {k.arg: k.value for k in e.keywords}
            if all(isinstance(v, ast.Constant) for v in opts.values()) and set(opts) <= {"encoding", "errors"}:
                return self.stdin(e, "$read", opts)
        if ast.unparse(e.func) in ("sys.stdin.reconfigure", "sys.stdout.reconfigure") and not e.args and all(isinstance(k.value, ast.Constant) for k in e.keywords):
            opts = {k.arg: k.value for k in e.keywords}
            if set(opts) <= {"encoding", "errors", "line_buffering", "newline"} and "newline" not in opts:
                return self.stdin(e, "$reconfigure", opts) if ".stdin." in ast.unparse(e.func) else ast.copy_location(ast.Constant(None), e)
        if m == "typing.cast" and len(e.args) == 2:
            return self.visit(e.args[1])
        self.generic_visit(e)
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
            names = [n for k in ks for n in (self.tree.subs.get(k.id, [k.id]) if isinstance(k, ast.Name) else [None])]
            if None not in names and len(names) > len(ks):
                a[1] = ast.copy_location(ast.Tuple([name(n, e) for n in dict.fromkeys(names)], ast.Load()), e)
            return e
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
        if f == "zip_longest" and len(a) == 2:
            return self.template("zip_longest_2", e, [*a, kw.get("fillvalue") or ast.copy_location(ast.Constant(None), e)])
        key = f if len(a) < 2 or f in ("takewhile", "dropwhile", "filterfalse", "batched") or (f == "islice" and len(a) == 2) else f"{f}_{len(a)}"
        if key in TEMPLATES and not kw:
            return self.template(key, e, a)
        raise Refused(e.lineno, f"{m} is not supported yet")

    def stdin(self, e, f, opts):
        enc, bad = (opts[k].value if k in opts else None for k in ("encoding", "errors"))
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

    def visit_For(self, s):
        if isinstance(s.iter, ast.Name) and s.iter.id in self.enums:
            s.iter = ast.copy_location(ast.List([name(f"{s.iter.id}${n}", s) for n in self.enums[s.iter.id]], ast.Load()), s.iter)
        self.generic_visit(s)
        return s

    def visit_Expr(self, s):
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
        inside = s.body + s.orelse + [x for h in s.handlers for x in h.body]
        loops = [n for n in own(inside) if isinstance(n, (ast.For, ast.While))]
        nested = {id(x) for l in loops for x in own(l.body)}
        if any(isinstance(n, (ast.Return, ast.Yield)) or isinstance(n, (ast.Break, ast.Continue)) and id(n) not in nested for n in own(inside)):
            raise Refused(s.lineno, "leaving a try block that has finally is not supported yet")
        inner = [s] if s.handlers else s.body
        again = ast.copy_location(ast.Raise(), s)
        h = ast.copy_location(ast.ExceptHandler(None, None, copy.deepcopy(last) + [again]), s)
        return [ast.copy_location(ast.Try(inner, [h], [], []), s), *last]

    visit_TryStar = None

    def visit_Match(self, m):
        captured = {n.name for c in m.cases for n in ast.walk(c.pattern) if isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name} | {n.rest for c in m.cases for n in ast.walk(c.pattern) if isinstance(n, ast.MatchMapping) and n.rest}
        out, subject = [], self.visit(m.subject)
        if not isinstance(subject, ast.Name) or subject.id in captured:
            t = self.fresh("match")
            out.append(ast.copy_location(ast.Assign([name(t, m, ast.Store())], subject), m))
            subject = name(t, m)
        first = last = None
        for c in m.cases:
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
