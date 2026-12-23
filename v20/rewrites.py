"""Source rewrites that need no types: with statements, property setters, bound methods, iterator classes, keyword arguments."""
import ast
import copy

from classes import at, me, stmts
from types_ import Refused

LEAVING = (ast.Return, ast.Break, ast.Continue)


def inside(body):
    """Nodes of some statements, without nested functions."""
    todo = list(body)
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.Lambda, ast.ClassDef)):
            todo += ast.iter_child_nodes(n)


def leaves(body):
    """Whether control can leave these statements by return, break or continue."""
    for s in body:
        if isinstance(s, LEAVING):
            return True
        if isinstance(s, (ast.For, ast.While)):
            if any(isinstance(n, ast.Return) for n in inside(s.body)) or leaves(s.orelse):
                return True
        elif isinstance(s, (ast.If, ast.With, ast.Try, ast.Match)):
            parts = [getattr(s, f, []) for f in ("body", "orelse", "finalbody")] + [h.body for h in getattr(s, "handlers", [])] + [c.body for c in getattr(s, "cases", [])]
            if any(leaves(p) for p in parts):
                return True
    return False


def contain(body, fresh, old):
    """Run body so that return, break and continue only end it. Returns (statements, what to do afterwards)."""
    if not leaves(body):
        return body, []
    how, val = fresh("how"), fresh("result")
    used = set()

    def put(ss, loop):
        out = []
        for s in ss:
            if isinstance(s, ast.Return):
                used.add(1)
                if s.value is not None:
                    used.add(0)
                    out.append(at(ast.Assign([ast.Name(val, ast.Store())], s.value), s))
                out += stmts(f"{how} = 1\nbreak", s)
                break
            if isinstance(s, (ast.Break, ast.Continue)) and not loop:
                k = 2 if isinstance(s, ast.Break) else 3
                used.add(k)
                out += stmts(f"{how} = {k}\nbreak", s)
                break
            if isinstance(s, (ast.For, ast.While)):
                back = any(isinstance(n, ast.Return) for n in inside(s.body))
                s.body, s.orelse = put(s.body, True), put(s.orelse, loop)
                out.append(s)
                if back:
                    out += stmts(f"if {how}: break", s)
                continue
            for f in ("body", "orelse", "finalbody"):
                if isinstance(getattr(s, f, None), list) and not isinstance(s, (ast.FunctionDef, ast.ClassDef)):
                    setattr(s, f, put(getattr(s, f), loop))
            for h in [*getattr(s, "handlers", []), *getattr(s, "cases", [])]:
                h.body = put(h.body, loop)
            out.append(s)
        return out
    new = put(body, False)
    loop = stmts("while True:\n pass", old)[0]
    loop.body = new + stmts("break", old)
    after = []
    if 1 in used:
        after += stmts(f"if {how} == 1: return {val if 0 in used else ''}", old)
    if 2 in used:
        after += stmts(f"if {how} == 2: break", old)
    if 3 in used:
        after += stmts(f"if {how} == 3: continue", old)
    return stmts(f"{how} = 0", old) + [loop], after


class Rewrites:
    def __init__(self, d):
        self.d, self.module = d, d.module
        self.classes = [s for s in self.module.body if isinstance(s, ast.ClassDef)]

    def run(self):
        self.stars()
        self.typed_dicts()
        self.managers = {f.name: f for f in self.module.body if isinstance(f, ast.FunctionDef) and any(self.d.full(x) == "contextlib.contextmanager" for x in f.decorator_list)}
        if any(isinstance(n, ast.With) for n in ast.walk(self.module)):
            self.withs()
        self.module.body = [s for s in self.module.body if getattr(s, "name", None) not in self.managers]
        for c in self.classes:
            self.iterator(c)
            self.cached(c)
        self.setters()
        self.bound_methods()
        self.kwargs()
        self.spread()

    def stars(self):
        import importlib
        for s in self.module.body:
            if isinstance(s, ast.ImportFrom) and s.names[0].name == "*" and s.module in ("itertools", "collections", "math", "functools", "typing", "heapq", "bisect", "string", "decimal", "fractions", "dataclasses", "enum"):
                m = importlib.import_module(s.module)
                used = {n.id for n in ast.walk(self.module) if isinstance(n, ast.Name)}
                names = [n for n in getattr(m, "__all__", None) or [x for x in dir(m) if x[0] != "_"] if n in used]
                self.d.froms.pop("*", None)
                for n in names:
                    self.d.froms[n] = f"{s.module}.{n}"
                s.names = [ast.alias(n) for n in names] or [ast.alias(next(x for x in dir(m) if x[0] != "_"))]

    def typed_dicts(self):
        gone = {c.name for c in self.classes if any(self.d.full(b) == "typing.TypedDict" for b in c.bases)}
        for c in self.classes:
            if any(isinstance(b, ast.Name) and b.id in gone for b in c.bases):
                gone.add(c.name)
        if not gone:
            return
        self.module.body = [s for s in self.module.body if not (isinstance(s, ast.ClassDef) and s.name in gone)]
        self.classes = [c for c in self.classes if c.name not in gone]
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in gone:
                n.func.id = "dict"

    # ----- with -----
    def withs(self):
        this = self

        class Do(ast.NodeTransformer):
            def visit_With(self, s):
                x, t = s.items[0].context_expr, s.items[0].optional_vars
                if len(s.items) > 1:
                    s.body = [at(ast.With(s.items[1:], s.body), s)]
                    s.items = s.items[:1]
                self.generic_visit(s)
                f = this.d.full(x.func) if isinstance(x, ast.Call) else None
                if f == "contextlib.suppress":
                    kind = x.args[0] if len(x.args) == 1 else at(ast.Tuple(x.args, ast.Load()), x)
                    return at(ast.Try(s.body, [ast.ExceptHandler(kind, None, [ast.Pass()])], [], []), s)
                if f == "decimal.localcontext" or f and f != "contextlib.nullcontext":
                    raise Refused(s.lineno, f"with {f} is not supported yet")
                if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in this.managers:
                    return this.manager(s, x, t)
                cm = this.d.fresh("with")
                out = [at(ast.Assign([ast.Name(cm, ast.Store())], x), s)]
                out += [at(ast.Assign([t], stmts(f"{cm}.__enter__()", s)[0].value), s)] if t is not None else stmts(f"{cm}.__enter__()", s)
                body, after = contain(s.body, this.d.fresh, s)
                new = stmts(f"try:\n pass\nexcept BaseException:\n if not {cm}.__exit__(None, None, None): raise\nelse:\n {cm}.__exit__(None, None, None)", s)
                new[0].body = body
                return out + new + after

        exits = [m for c in self.classes for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__exit__"]
        for m in exits:
            a = m.args
            if a.vararg:
                names = [f"a${i}" for i in range(3)]
                if any(isinstance(n, ast.Name) and n.id == a.vararg.arg for n in ast.walk(m)):
                    raise Refused(m.lineno, "using the arguments of __exit__ is not supported yet")
                a.args += [at(ast.arg(n), m) for n in names[:4 - len(a.args)]]
                a.vararg = None
            if any(isinstance(n, ast.Name) and n.id in [x.arg for x in a.args[1:]] for n in ast.walk(m)):
                raise Refused(m.lineno, "using the arguments of __exit__ is not supported yet")
            if not any(isinstance(n, ast.Return) and n.value is not None for n in ast.walk(m)):
                m.body += stmts("return False", m.body[-1])
        Do().visit(self.module)

    def manager(self, s, call, target):
        """The body of a @contextmanager function is copied around the with body."""
        f = copy.deepcopy(self.managers[call.func.id])
        yields = [n for n in inside(f.body) if isinstance(n, (ast.Yield, ast.YieldFrom))]
        places = [n for n in inside(f.body) if isinstance(n, ast.Expr) and n.value in yields]
        a = f.args
        if len(yields) != 1 or len(places) != 1 or any(isinstance(n, ast.Return) for n in inside(f.body)) or a.vararg or a.kwarg or a.kwonlyargs or call.keywords or len(call.args) > len(a.args) or len(call.args) < len(a.args) - len(a.defaults) or any(isinstance(x, ast.Starred) for x in call.args):
            raise Refused(s.lineno, "this context manager is not supported yet")
        names = {x.arg for x in a.args} | {n.id for n in inside(f.body) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
        names -= {x for n in inside(f.body) if isinstance(n, ast.Global) for x in n.names}
        new = {n: self.d.fresh(n) for n in names}
        for n in ast.walk(f):
            if isinstance(n, ast.Name) and n.id in new:
                n.id = new[n.id]
        body, after = contain(s.body, self.d.fresh, s)
        place = places[0]

        class Put(ast.NodeTransformer):
            def visit_Expr(self, e):
                if e is not place:
                    return e
                v = e.value.value or ast.Constant(None)
                return ([at(ast.Assign([target], v), s)] if target is not None else [at(ast.Expr(v), s)]) + body
        args = [*call.args, *a.defaults[len(a.defaults) - (len(a.args) - len(call.args)):]] if len(call.args) < len(a.args) else call.args
        out = [at(ast.Assign([ast.Name(new[p.arg], ast.Store())], v), s) for p, v in zip(a.args, args)]
        for x in f.body:
            r = Put().visit(x)
            out += r if isinstance(r, list) else [r]
        return out + after

    # ----- classes -----
    def iterator(self, c):
        """A class with __next__: iterating over it calls the method until StopIteration."""
        ms = {m.name: m for m in c.body if isinstance(m, ast.FunctionDef)}
        if "__next__" not in ms:
            return
        it = ms.get("__iter__")
        if it is not None and ast.unparse(it.body[-1]) == "return self":
            it.name = "iter$"
            if len(it.body) == 1:
                c.body.remove(it)
                start = ""
            else:
                it.body = it.body[:-1]
                start = " self.iter$()\n".replace("$", "_start")
                it.name = "iter_start"
            c.body += stmts(f"def __iter__(self):\n{start} while True:\n  try: v = self.__next__()\n  except StopIteration: return\n  yield v", c)

    def cached(self, c):
        for m in list(c.body):
            if isinstance(m, ast.FunctionDef) and [self.d.full(x) for x in m.decorator_list] == ["functools.cached_property"]:
                init = next((x for x in c.body if isinstance(x, ast.FunctionDef) and x.name == "__init__"), None)
                if init is None:
                    if c.decorator_list or c.bases:
                        raise Refused(m.lineno, "cached_property needs a class with __init__")
                    c.body += stmts("def __init__(self): pass", c)
                    init = c.body[-1]
                n = m.name
                init.body = stmts(f"{me(init)}.{n}_kept = None", init) + init.body
                m.name, m.decorator_list = n + "_make", []
                c.body += stmts(f"@property\ndef {n}(self):\n if self.{n}_kept is None: self.{n}_kept = self.{n}_make()\n return self.{n}_kept", m)

    def setters(self):
        names = set()
        for c in self.classes:
            for m in c.body:
                if isinstance(m, ast.FunctionDef) and len(m.decorator_list) == 1 and ast.unparse(m.decorator_list[0]) == f"{m.name}.setter":
                    names.add(m.name)
                    m.name, m.decorator_list = m.name + "_set", []
        if not names:
            return
        this = self

        class Do(ast.NodeTransformer):
            def visit_Assign(self, s):
                self.generic_visit(s)
                hit = [n for t in s.targets for n in ast.walk(t) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and n.attr in names]
                if not hit:
                    return s
                if hit != s.targets:
                    raise Refused(s.lineno, "this assignment to a property is not supported yet")
                return self.put(hit[0], s.value, s)

            def visit_AugAssign(self, s):
                self.generic_visit(s)
                t = s.target
                if not isinstance(t, ast.Attribute) or t.attr not in names:
                    return s
                if not isinstance(t.value, ast.Name):
                    raise Refused(s.lineno, "this assignment to a property is not supported yet")
                return self.put(t, ast.BinOp(ast.Attribute(copy.deepcopy(t.value), t.attr, ast.Load()), s.op, s.value), s)

            def visit_AnnAssign(self, s):
                return self.visit_Assign(at(ast.Assign([s.target], s.value), s)) if s.value is not None and isinstance(s.target, ast.Attribute) else s

            def put(self, t, v, s):
                return at(ast.Expr(ast.Call(ast.Attribute(t.value, t.attr + "_set", ast.Load()), [v], [])), s)
        for c in self.classes:
            mine = {m.name for m in c.body if isinstance(m, ast.FunctionDef)}
            for n in ast.walk(c):
                if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and n.attr in names and n.attr + "_set" not in mine and not c.bases:
                    raise Refused(n.lineno, "a property with a setter that is a plain attribute in another class is not supported yet")
        Do().visit(self.module)

    def bound_methods(self):
        """self.method used as a value becomes a lambda that calls it."""
        for c in self.classes:
            ms = {m.name: m for m in c.body if isinstance(m, ast.FunctionDef) and not m.decorator_list}
            for f in ms.values():
                this = me(f)
                calls = {id(n.func) for n in ast.walk(f) if isinstance(n, ast.Call)}

                class Do(ast.NodeTransformer):
                    def visit_Attribute(self, n):
                        self.generic_visit(n)
                        if id(n) in calls or n.attr not in ms or not isinstance(n.ctx, ast.Load) or not isinstance(n.value, ast.Name) or n.value.id != this:
                            return n
                        a = ms[n.attr].args
                        ps = [f"{x.arg}_" for x in a.args[1:len(a.args) - len(a.defaults)]]
                        return at(ast.parse(f"lambda {', '.join(ps)}: {this}.{n.attr}({', '.join(ps)})", mode="eval").body, n)
                for i, s in enumerate(f.body):
                    f.body[i] = Do().visit(s)

    # ----- calls -----
    def kwargs(self):
        """def f(**options) takes one dict."""
        fs = {f.name: f for f in self.module.body if isinstance(f, ast.FunctionDef) and f.args.kwarg}
        for f in fs.values():
            f.args.kwonlyargs.append(at(ast.arg(f.args.kwarg.arg), f))
            f.args.kw_defaults.append(None)
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in fs:
                a = fs[n.func.id].args
                named = {x.arg for x in [*a.args, *a.kwonlyargs[:-1]]}
                rest = [k for k in n.keywords if k.arg not in named]
                if len(rest) == 1 and rest[0].arg is None:
                    d = ast.Call(ast.Name("dict", ast.Load()), [rest[0].value], [])
                else:
                    d = ast.Dict([k.arg and ast.Constant(k.arg) for k in rest], [k.value for k in rest])
                n.keywords = [k for k in n.keywords if k.arg in named] + [ast.keyword(a.kwarg.arg, d)]
                at(n, n)
        for f in fs.values():
            f.args.kwarg = None

    def spread(self):
        """f(*[a, b]), f(**{'x': 1}) and f(**row) where the parameters of f are known."""
        fs = {f.name: [p.arg for p in f.args.args] for f in self.module.body if isinstance(f, ast.FunctionDef) and not f.args.vararg and not f.args.defaults and not f.args.kwonlyargs}
        for c in self.classes:
            init = next((m for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"), None)
            if init is not None:
                if not init.args.defaults and not init.args.vararg and not init.args.kwonlyargs:
                    fs[c.name] = [p.arg for p in init.args.args[1:]]
            elif c.decorator_list or c.bases:
                fields = [s for s in c.body if isinstance(s, ast.AnnAssign)]
                if fields and not any(s.value for s in fields) and all(isinstance(s, (ast.AnnAssign, ast.FunctionDef, ast.Expr, ast.Pass)) for s in c.body) and not any(isinstance(b, ast.Name) and b.id in [x.name for x in self.classes] for b in c.bases):
                    fs[c.name] = [s.target.id for s in fields]
        this = self

        class Do(ast.NodeTransformer):
            def visit_Call(self, n):
                self.generic_visit(n)
                n.args = [y for x in n.args for y in (x.value.elts if isinstance(x, ast.Starred) and isinstance(x.value, (ast.List, ast.Tuple)) else [x])]
                n.keywords = [y for k in n.keywords for y in ([ast.keyword(a.value, b) for a, b in zip(k.value.keys, k.value.values)] if k.arg is None and isinstance(k.value, ast.Dict) and all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in k.value.keys) else [k])]
                at(n, n)
                if not isinstance(n.func, ast.Name) or n.func.id not in fs:
                    return n
                ps = fs[n.func.id]
                if len(n.keywords) == 1 and n.keywords[0].arg is None and not any(isinstance(x, ast.Starred) for x in n.args):
                    f = this.d.fresh("spread")
                    lead = [f"x{i}" for i in range(len(n.args))]
                    this.d.extra += stmts(f"def {f}({', '.join(lead + ['row_'])}):\n for k_ in row_:\n  if k_ not in {tuple(ps[len(lead):])!r}: raise TypeError(f\"{n.func.id}() got an unexpected keyword argument '{{k_}}'\")\n return {n.func.id}({', '.join(lead + [f'row_[{p!r}]' for p in ps[len(lead):]])})", n)
                    return at(ast.Call(ast.Name(f, ast.Load()), [*n.args, n.keywords[0].value], []), n)
                if n.args and isinstance(n.args[-1], ast.Starred) and not any(isinstance(x, ast.Starred) for x in n.args[:-1]) and not n.keywords:
                    f = this.d.fresh("spread")
                    lead = [f"x{i}" for i in range(len(n.args) - 1)]
                    rest = [f"y{i}" for i in range(len(ps) - len(lead))]
                    if rest:
                        this.d.extra += stmts(f"def {f}({', '.join(lead + ['rest_'])}):\n {', '.join(rest)}, = rest_\n return {n.func.id}({', '.join(lead + rest)})" if len(rest) == 1 else f"def {f}({', '.join(lead + ['rest_'])}):\n {', '.join(rest)} = rest_\n return {n.func.id}({', '.join(lead + rest)})", n)
                        return at(ast.Call(ast.Name(f, ast.Load()), [*n.args[:-1], n.args[-1].value], []), n)
                return n
        Do().visit(self.module)
