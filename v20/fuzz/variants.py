"""variants.py SEED COUNT FOLDER [PART]: write programs in other ways, build the results and compare them with CPython.

Every program NAME.py in FOLDER (as written by study20/corpus.py) is a starting point. A variant applies a few random
rewrites that people and models use as alternatives: a value kept in a table first, a method kept in a variable, spread
arguments, functions called through a dictionary, decorators, match instead of if, loops instead of comprehensions.
CPython runs the variant too, so a rewrite does not even have to keep the meaning.
A variant that differs is made smaller by leaving out rewrites. PART selects programs by name.
"""
import ast
import collections
import copy
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE.parent / "study20"))
import compare  # noqa: E402

BLOCKED = (ast.Yield, ast.YieldFrom, ast.Await, ast.NamedExpr, ast.Starred)


def expr(text, **parts):
    """The expression text, with the names in it replaced by parts."""
    class Put(ast.NodeTransformer):
        def visit_Name(self, n):
            return parts.get(n.id, n)
    return Put().visit(ast.parse(text, mode="eval").body)


def plain(e):
    return not any(isinstance(n, BLOCKED) or isinstance(n, ast.Name) and n.id == "super" for n in ast.walk(e))


class Variant(ast.NodeTransformer):
    """Applies random rewrites, or only those at the places in pick."""

    def __init__(self, tree, seed, pick=None, rate=0.01):
        self.seed, self.pick, self.rate, self.used = seed, pick, rate, []
        self.depth, self.extra, self.now, self.tables = 0, set(), None, []
        self.functions, self.classes = {}, {}
        for s in tree.body:
            if isinstance(s, ast.FunctionDef):
                self.functions[s.name] = s
            if isinstance(s, ast.ClassDef):
                self.classes[s.name] = s
        names = collections.Counter(n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
        names.update(n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef)))
        names.update(a.arg for a in ast.walk(tree) if isinstance(a, ast.arg))
        self.functions = {k: v for k, v in self.functions.items() if names[k] == 1}
        self.classes = {k: v for k, v in self.classes.items() if names[k] == 1}

    def visit(self, node):
        keep, self.now = self.now, node
        r = super().visit(node)
        self.now = keep
        return r

    def chance(self, kind, rate=1):
        """Whether to rewrite here. The answer depends only on the seed and the place, so a smaller pick gives the same rewrites."""
        n = self.now
        if not hasattr(n, "lineno"):
            return False
        place = f"{type(n).__name__} {n.lineno} {n.col_offset} {n.end_lineno} {n.end_col_offset} {kind}"
        self.rng = random.Random(f"{self.seed} {place}")
        if self.rng.random() < self.rate * rate and (self.pick is None or place in self.pick):
            self.used.append((place, kind))
            return True
        return False

    def name(self, text):
        return f"{text}{self.now.lineno}_{self.now.col_offset}_"

    # ----- whole functions -----
    def visit_FunctionDef(self, f):
        inner = self.depth > 0
        self.depth += 1
        names, self.shared = getattr(self, "shared", None), "value_"
        self.generic_visit(f)
        self.shared = names
        self.depth -= 1
        special = f.decorator_list or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(f)) or f.name.startswith("__")
        if not special and self.chance("decorator", 3):
            self.extra.add("decorator")
            f.decorator_list = [ast.Name("traced_", ast.Load())]
        elif not special and not inner and f.name in self.functions and self.chance("callable object", 0.3):
            self.extra.add("object")
            f.decorator_list = [ast.Name("Doer_", ast.Load())]
        return f

    visit_AsyncFunctionDef = None

    def visit_ClassDef(self, c):
        keep, self.depth = self.depth, 0
        self.generic_visit(c)
        self.depth = keep
        return c

    def visit_Lambda(self, e):
        return e

    # ----- statements -----
    def simple(self, s):
        """Rewrites that put a function or a loop in front of a statement and use its result there."""
        if not self.depth or not isinstance(s.value, (ast.Call, ast.ListComp, ast.BinOp, ast.IfExp)) or not plain(s.value):
            return [s]
        v = s.value
        if self.chance("local function", 2):
            f = self.name("part")
            s.value = expr(f"{f}()")
            return [ast.FunctionDef(f, ast.arguments([], [], None, [], [], None, []), [ast.Return(v)], [], type_params=[]), s]
        if isinstance(v, ast.ListComp) and len(v.generators) == 1 and self.chance("local generator", 5):
            f, g = self.name("each"), v.generators[0]
            body = ast.Expr(ast.Yield(v.elt))
            for c in reversed(g.ifs):
                body = ast.If(c, [body], [])
            s.value = expr(f"list({f}())")
            return [ast.FunctionDef(f, ast.arguments([], [], None, [], [], None, []), [ast.For(g.target, g.iter, [body], [])], [], type_params=[]), s]
        if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in ("sum", "any", "all", "max", "min") and len(v.args) == 1 and not v.keywords and isinstance(v.args[0], ast.GeneratorExp) and len(v.args[0].generators) == 1 and self.chance("loop for a sum", 8):
            g, r = v.args[0].generators[0], self.name("total")
            x = v.args[0].elt
            start, step = {"sum": ("0", f"{r} += X"), "any": ("False", f"if X:\n {r} = True\n break"), "all": ("True", f"if not X:\n {r} = False\n break"),
                           "max": ("None", f"y_ = X\nif {r} is None or y_ > {r}: {r} = y_"), "min": ("None", f"y_ = X\nif {r} is None or y_ < {r}: {r} = y_")}[v.func.id]

            class Put(ast.NodeTransformer):
                def visit_Name(self, n):
                    return x if n.id == "X" else n
            body = [Put().visit(b) for b in ast.parse(step).body]
            for c in reversed(g.ifs):
                body = [ast.If(c, body, [])]
            s.value = ast.Name(r, ast.Load())
            return [*ast.parse(f"{r} = {start}").body, ast.For(g.target, g.iter, body, []), s]
        return [s]

    def visit_Compare(self, e):
        self.generic_visit(e)
        if self.depth and len(e.ops) == 2 and plain(e) and self.chance("two comparisons", 5):
            a, b = e.comparators
            return ast.BoolOp(ast.And(), [ast.Compare(e.left, e.ops[:1], [a]), ast.Compare(copy.deepcopy(a), e.ops[1:], [b])])
        if self.depth and len(e.ops) == 1 and isinstance(e.ops[0], ast.In) and isinstance(e.comparators[0], (ast.Tuple, ast.Set)) and all(isinstance(x, ast.Constant) for x in e.comparators[0].elts) and plain(e) and self.chance("any() for in", 5):
            return expr("any(X == y_ for y_ in L)", X=e.left, L=e.comparators[0])
        return e

    def visit_If(self, s):
        self.generic_visit(s)
        cases, x, t = [], None, s
        while True:
            c = t.test
            if not (isinstance(c, ast.Compare) and len(c.ops) == 1 and isinstance(c.ops[0], ast.Eq) and isinstance(c.left, ast.Name) and isinstance(c.comparators[0], ast.Constant)
                    and isinstance(c.comparators[0].value, (str, int)) and not isinstance(c.comparators[0].value, bool) and (x is None or c.left.id == x)):
                break
            x = c.left.id
            cases.append((c.comparators[0], t.body))
            if len(t.orelse) == 1 and isinstance(t.orelse[0], ast.If):
                t = t.orelse[0]
                continue
            if len(cases) >= 1 and self.chance("match", 5):
                out = [ast.match_case(ast.MatchValue(v), None, b) for v, b in cases]
                if t.orelse:
                    out.append(ast.match_case(ast.MatchAs(), None, t.orelse))
                return ast.Match(ast.Name(x, ast.Load()), out)
            break
        return s

    def visit_For(self, s):
        self.generic_visit(s)
        if self.depth and not s.orelse and plain(s.iter):
            if self.chance("loop over zip", 2):
                s.iter = expr("zip(X)", X=s.iter)
                s.target = ast.Tuple([s.target], ast.Store())
            elif isinstance(s.iter, ast.Call) and isinstance(s.iter.func, ast.Attribute) and s.iter.func.attr == "items" and not s.iter.args and isinstance(s.target, ast.Tuple) and len(s.target.elts) == 2 and isinstance(s.target.elts[0], ast.Name) and self.chance("loop over keys", 8):
                k, v = s.target.elts
                d = s.iter.func.value
                s.iter, s.target = d, k
                s.body.insert(0, ast.Assign([v], ast.Subscript(copy.deepcopy(d), ast.Name(k.id, ast.Load()), ast.Load())))
            elif self.chance("loop over enumerate", 2):
                s.iter = expr("enumerate(X)", X=s.iter)
                s.target = ast.Tuple([ast.Name(self.name("at"), ast.Store()), s.target], ast.Store())
            elif self.chance("loop with next", 2):
                it = self.name("it")
                first = ast.Assign([ast.Name(it, ast.Store())], expr("iter(X)", X=s.iter))
                step = ast.parse(f"try:\n x = next({it})\nexcept StopIteration:\n break").body[0]
                step.body[0].targets = [s.target]
                return [first, ast.While(ast.Constant(True), [step, *s.body], [])]
        return s

    def visit_Assign(self, s):
        self.generic_visit(s)
        if not self.depth or len(s.targets) != 1:
            return s
        v, t = s.value, s.targets[0]
        if isinstance(v, ast.IfExp) and self.chance("if statement", 5):
            return ast.If(v.test, [ast.Assign([t], v.body)], [ast.Assign([copy.deepcopy(t)], v.orelse)])
        if isinstance(v, ast.ListComp) and isinstance(t, ast.Name) and len(v.generators) == 1 and plain(v) and not any(isinstance(n, ast.Name) and n.id == t.id for n in ast.walk(v)) and self.chance("loop for list", 5):
            g = v.generators[0]
            body = ast.Expr(ast.Call(ast.Attribute(ast.Name(t.id, ast.Load()), "append", ast.Load()), [v.elt], []))
            for c in reversed(g.ifs):
                body = ast.If(c, [body], [])
            return [ast.Assign([t], ast.List([], ast.Load())), ast.For(g.target, g.iter, [body], [])]
        if isinstance(t, ast.Attribute) and self.chance("setattr", 3):
            return ast.Expr(expr("setattr(O, N, V)", O=t.value, N=ast.Constant(t.attr), V=v))
        if isinstance(t, ast.Name) and self.chance("shared name", 3):
            return [ast.Assign([ast.Name(self.shared, ast.Store())], v), ast.Assign([t], ast.Name(self.shared, ast.Load()))]
        return self.simple(s)

    def visit_AugAssign(self, s):
        self.generic_visit(s)
        if isinstance(s.target, ast.Name) and self.chance("plain assignment", 3):
            return ast.Assign([s.target], ast.BinOp(ast.Name(s.target.id, ast.Load()), s.op, s.value))
        return s

    def visit_Return(self, s):
        self.generic_visit(s)
        if s.value is not None and self.depth and self.chance("shared result", 3):
            return [ast.Assign([ast.Name(self.shared, ast.Store())], s.value), ast.Return(ast.Name(self.shared, ast.Load()))]
        return self.simple(s)

    # ----- expressions -----
    def visit_Call(self, e):
        self.generic_visit(e)
        f = e.func
        if not self.depth:
            return e
        free = all(not isinstance(a, ast.Starred) for a in e.args) and all(k.arg for k in e.keywords)
        mine = isinstance(f, ast.Name) and f.id in self.functions
        made = isinstance(f, ast.Name) and f.id in self.classes
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "self":
            if self.chance("getattr", 2):
                e.func = expr("getattr(O, N)", O=f.value, N=ast.Constant(f.attr))
            elif self.chance("method in a table", 2):
                e.func = expr("{'m': F}['m']", F=f)
            elif self.chance("method through a function", 2):
                e.func = expr("(lambda f_: f_)(F)", F=f)
        elif mine or made:
            node = self.functions.get(f.id) or self.classes.get(f.id)
            if free and mine and e.args and not e.keywords and not node.args.vararg and not node.args.posonlyargs and len(e.args) <= len(node.args.args) and self.chance("named arguments", 3):
                k = self.rng.randrange(len(e.args))
                e.keywords = [ast.keyword(a.arg, x) for a, x in list(zip(node.args.args, e.args))[k:]]
                del e.args[k:]
            elif free and len(e.args) > 1 and self.chance("spread arguments", 3):
                e.args = [ast.Starred((ast.List if self.rng.random() < 0.4 else ast.Tuple)(e.args, ast.Load()), ast.Load())]
            elif free and e.args and mine and self.chance("partial", 2):
                self.extra.add("partial")
                return ast.Call(expr("partial_(F, A)", F=f, A=e.args[0]), e.args[1:], e.keywords)
            elif self.chance("table of functions", 3):
                # A table of functions with as many parameters, or of classes, as programs keep them for their commands.
                same = [k for k, g in self.functions.items() if [a.arg for a in g.args.args] == [a.arg for a in node.args.args]] if mine else [k for k, c in self.classes.items() if c.bases and [ast.dump(b) for b in c.bases] == [ast.dump(b) for b in node.bases]]
                keys = list(dict.fromkeys([f.id, *self.rng.sample(sorted(same), min(3, len(same)))]))
                table = self.name("TABLE")
                self.tables.append(ast.Assign([ast.Name(table, ast.Store())], ast.Dict([ast.Constant(k) for k in keys], [ast.Name(k, ast.Load()) for k in keys])))
                e.func = expr("T[K]", T=ast.Name(table, ast.Load()), K=ast.Constant(f.id))
        return self.wrap(e)

    def visit_BinOp(self, e):
        self.generic_visit(e)
        return self.wrap(e)

    def visit_ListComp(self, e):
        self.generic_visit(e)
        if self.depth and plain(e):
            g = e.generators[0]
            if len(e.generators) == 1 and not g.ifs and isinstance(g.target, ast.Name) and self.chance("map", 4):
                return expr("list(map(F, X))", F=ast.Lambda(ast.arguments([], [ast.arg(g.target.id)], None, [], [], None, []), e.elt), X=g.iter)
            if self.chance("list of a generator", 4):
                return expr("list(G)", G=ast.GeneratorExp(e.elt, e.generators))
        return self.wrap(e)

    def visit_JoinedStr(self, e):
        for v in e.values:
            if isinstance(v, ast.FormattedValue):
                v.value = self.visit(v.value)
        vs = [v for v in e.values if isinstance(v, ast.FormattedValue)]
        simple = all(v.format_spec is None or all(isinstance(p, ast.Constant) for p in v.format_spec.values) for v in vs)
        if self.depth and vs and simple and self.chance("format()", 3):
            text = ""
            for v in e.values:
                if isinstance(v, ast.Constant):
                    text += v.value.replace("{", "{{").replace("}", "}}")
                else:
                    text += "{" + (f"!{chr(v.conversion)}" if v.conversion > 0 else "") + (":" + "".join(p.value for p in v.format_spec.values) if v.format_spec else "") + "}"
            return ast.Call(ast.Attribute(ast.Constant(text), "format", ast.Load()), [v.value for v in vs], [])
        return e

    def visit_Raise(self, s):
        for x in [*s.exc.args, *s.exc.keywords] if isinstance(s.exc, ast.Call) else []:
            self.generic_visit(x)
        return s

    def visit_FormattedValue(self, e):
        return e

    def visit_IfExp(self, e):
        self.generic_visit(e)
        return self.wrap(e)

    def wrap(self, e):
        if not self.depth or not plain(e) or not isinstance(getattr(e, "ctx", ast.Load()), ast.Load) or not self.chance("wrapped value", 1.5):
            return e
        way = self.rng.choice(["(X,)[0]", "[X][0]", "{'k': X}['k']", "(lambda: X)()", "next(iter([X]))", "[X].pop()", "(X, None)[0]", "(lambda x_: x_)(X)", "[w_ for w_ in [X]][0]", "{'a': X, 'b': None}['a']", "dict(k=X)['k']"])
        return expr(way, X=e)


EXTRA = {
    "partial": "from functools import partial as partial_\n",
    "decorator": "from functools import wraps as wraps_\ndef traced_(f):\n    @wraps_(f)\n    def inner(*args, **more):\n        return f(*args, **more)\n    return inner\n",
    "object": "class Doer_:\n    def __init__(self, f):\n        self.f = f\n    def __call__(self, *args, **more):\n        return self.f(*args, **more)\n",
}


def variant(text, seed, pick=None):
    tree = ast.parse(text)
    size = sum(1 for _ in ast.walk(tree))
    v = Variant(tree, seed, pick, min(0.2, float(os.environ.get("VARIANTS_RATE", 15)) / size))
    tree = v.visit(tree)
    last = max([i for i, s in enumerate(tree.body) if isinstance(s, (ast.FunctionDef, ast.ClassDef))], default=-1) + 1
    tree.body[last:last] = v.tables
    i = 1 if ast.get_docstring(tree) is not None else 0
    while i < len(tree.body) and isinstance(tree.body[i], ast.ImportFrom) and tree.body[i].module == "__future__":
        i += 1
    tree.body[i:i] = ast.parse("".join(EXTRA[k] for k in sorted(v.extra))).body
    return ast.unparse(ast.fix_missing_locations(tree)) + "\n", v.used


def inputs(name):
    kit, task = name.split("_")[0].removeprefix("trials-claude-"), name.rsplit("_", 1)[1]
    rng = random.Random(name)
    all_ = [d for t, d in compare.cases(kit) if t == task and len(d) < 20000]
    some = rng.sample(all_, min(8, len(all_)))
    return some + [compare.damage(rng.choice(some), rng) for _ in range(6) if some]


def check(text, name, tmp):
    """None if the build does what CPython does, else what went wrong."""
    source, out = Path(tmp) / f"{name}.py", Path(tmp) / name
    source.write_text(text)
    wanted = [compare.run([sys.executable, "-I", source], d) for d in inputs(name)]
    try:
        r = subprocess.run([sys.executable, HERE / "genesis.py", "build", "--no-check", "--no-fallback", source, "-o", out], capture_output=True, text=True, timeout=300, env={**os.environ, "GENESIS_CXXFLAGS": "-O0"})
    except subprocess.TimeoutExpired:
        return "refused", "the build takes too long"
    if r.returncode:
        last = [x for x in r.stderr.strip().splitlines() if x and not x.startswith("  ")][-1:]
        lines = text.split("\n")
        n = int(last[0].split(":")[1]) if last and last[0].count(":") > 1 and last[0].split(":")[1].isdigit() else 0
        return "refused", (last[0].split(":", 2)[-1].strip() if last else "?") + (f"   | {lines[n - 1].strip()[:150]}" if n else "")
    for d, a in zip(inputs(name), wanted):
        if a[0] == "timeout":
            continue
        b = compare.run([out], d)
        if b[0] == "timeout":
            continue
        if a[:2] != b[:2] or compare.error(a) != compare.error(b):
            return "differs", f"python {a[0]} {a[1][-80:]!r} {compare.error(a)!r} genesis {b[0]} {b[1][-80:]!r} {compare.error(b)!r}"
    return None


def smaller(text, seed, name, used, tmp, kind):
    """The rewrites that are needed for the same kind of result."""
    keep = [n for n, _ in used]
    size = max(1, len(keep) // 2)
    while size:
        i = 0
        while i < len(keep):
            less = keep[:i] + keep[i + size:]
            r = check(variant(text, seed, set(less))[0], name, tmp)
            if r and r[0] == kind:
                keep = less
            else:
                i += size
        size //= 2
    return set(keep)


def one(job):
    path, seed, reduce = job
    text = path.read_text()
    new, used = variant(text, seed)
    with tempfile.TemporaryDirectory() as tmp:
        r = check(new, path.stem, tmp)
        if r is None:
            return path.stem, seed, None, used, ""
        if r[0] in reduce:
            keep = smaller(text, seed, path.stem, used, tmp, r[0])
            new, used = variant(text, seed, keep)
            r = check(new, path.stem, tmp) or r
        return path.stem, seed, r, used, new


def main():
    seed, count, folder = int(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
    part = sys.argv[4] if len(sys.argv) > 4 else ""
    keep = Path(os.environ.get("VARIANTS_KEEP", tempfile.gettempdir()))
    reduce = os.environ.get("VARIANTS_REDUCE", "differs").split(",")
    paths = [p for f in str(folder).split(",") for p in sorted(Path(f).glob("*.py")) if part in p.stem]
    rng = random.Random(seed)
    jobs = [(rng.choice(paths), rng.randrange(10 ** 9), reduce) for _ in range(count)]
    good = 0
    with ThreadPoolExecutor(4) as ex:
        for name, at, r, used, text in ex.map(one, jobs):
            if r is None:
                good += 1
                continue
            to = keep / f"{r[0]}_{at}_{name}.py"
            to.write_text(text)
            print(f"{r[0]} {name} {at} {[k for _, k in used]}\n    {r[1]}\n    {to}", flush=True)
    print(f"{count} variants, {good} built and match")


if __name__ == "__main__":
    main()
