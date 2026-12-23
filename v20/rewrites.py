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
        self.threads()
        self.raised_calls()
        self.by_name()
        self.dispatch()
        self.streams()
        self.unbound()
        self.special()
        self.getattrs()
        self.patterns()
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

    def threads(self):
        """A thread that is only started and joined runs its target in place."""
        full = self.d.full
        if "threading" not in self.d.mods.values() and not any(v.startswith("threading.") for v in self.d.froms.values()):
            return
        made = {}

        class Do(ast.NodeTransformer):
            def visit_Assign(self, s):
                v = s.value
                if isinstance(v, ast.Call) and full(v.func) == "threading.Thread" and isinstance(s.targets[0], ast.Name):
                    made[s.targets[0].id] = v
                    return at(ast.Pass(), s)
                return s

            def visit_Expr(self, s):
                v = s.value
                if not isinstance(v, ast.Call):
                    return s
                if full(v.func) == "threading.stack_size":
                    return at(ast.Pass(), s)
                if isinstance(v.func, ast.Attribute):
                    t = v.func.value
                    t = made.get(t.id) if isinstance(t, ast.Name) else t if isinstance(t, ast.Call) and full(t.func) == "threading.Thread" else None
                    if t is not None:
                        kw = {k.arg: k.value for k in t.keywords}
                        if t.args or set(kw) - {"target", "args", "daemon", "name"} or v.func.attr not in ("start", "join") or not isinstance(kw.get("args", ast.Tuple([])), ast.Tuple):
                            raise Refused(s.lineno, "this use of threads is not supported yet")
                        if v.func.attr == "join":
                            return at(ast.Pass(), s)
                        return at(ast.Expr(ast.Call(kw["target"], kw["args"].elts if "args" in kw else [], [])), s)
                return s
        Do().visit(self.module)
        # The module is not needed any more.
        self.d.mods = {k: v for k, v in self.d.mods.items() if v != "threading"}
        self.module.body = [s for s in self.module.body if not (isinstance(s, ast.ImportFrom) and s.module == "threading")]
        for s in self.module.body:
            if isinstance(s, ast.Import):
                s.names = [a for a in s.names if a.name != "threading"] or [ast.alias("sys")]

    def by_name(self):
        """getattr(self, "visit_" + type(x).__name__)(x, ...) becomes a chain of tests on the class of x."""
        names = [c.name for c in self.classes]
        for c in self.classes:
            ms = {m.name for m in c.body if isinstance(m, ast.FunctionDef)}
            for f in [m for m in c.body if isinstance(m, ast.FunctionDef)]:
                is_get = lambda n: isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "getattr" and len(n.args) == 2 and isinstance(n.args[0], ast.Name) and n.args[0].id == me(f)
                gets = [n for n in inside(f.body) if is_get(n)]
                if len(gets) != 1:
                    continue
                # The method may be stored in a variable first.
                held = next((s for s in inside(f.body) if isinstance(s, ast.Assign) and s.value is gets[0] and isinstance(s.targets[0], ast.Name)), None)
                key = gets[0].args[1]
                parts = key.values if isinstance(key, ast.JoinedStr) else [key.left, key.right] if isinstance(key, ast.BinOp) and isinstance(key.op, ast.Add) else []
                parts = [p.value if isinstance(p, ast.FormattedValue) and p.conversion == -1 and not p.format_spec else p for p in parts]
                if len(parts) != 2 or not isinstance(parts[0], ast.Constant):
                    continue
                kind = parts[1]
                if not (isinstance(kind, ast.Attribute) and kind.attr == "__name__" and isinstance(kind.value, ast.Call) and ast.unparse(kind.value.func) == "type" and isinstance(kind.value.args[0], ast.Name)):
                    continue
                x, head = kind.value.args[0].id, parts[0].value
                calls = [n for n in inside(f.body) if isinstance(n, ast.Call) and (n.func is gets[0] or held and isinstance(n.func, ast.Name) and n.func.id == held.targets[0].id)]
                if len(calls) != 1 or not calls[0].args or ast.unparse(calls[0].args[0]) != x or calls[0].keywords:
                    continue
                n = calls[0]
                ps = [f"p{i}_" for i in range(len(n.args))]
                g = f"by_name_{head}"
                if g not in ms:
                    tests = "".join(f" if type(p0_) is {k}: return self_.{head}{k}({', '.join(ps)})\n" for k in names if head + k in ms)
                    c.body += stmts(f"def {g}(self_, {', '.join(ps)}):\n{tests} raise AttributeError(\"'{c.name}' object has no attribute '{head}\" + type(p0_).__name__ + \"'\")", f)
                    ms.add(g)
                n.func = at(ast.Attribute(ast.Name(me(f), ast.Load()), g, ast.Load()), n)
                if held:
                    held.__class__ = ast.Pass
                    held._fields = ()

    def raised_calls(self):
        """raise self.error(...), where that function returns a new exception: let the function raise it."""
        raised = {}
        for n in ast.walk(self.module):
            if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call):
                f = n.exc.func
                raised.setdefault(f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None, []).append(n)
        bases = {c.name for c in self.classes} | {"ValueError", "TypeError", "KeyError", "RuntimeError", "SyntaxError"}
        for name, sites in raised.items():
            fs = [f for f in ast.walk(self.module) if isinstance(f, ast.FunctionDef) and f.name == name]
            if len(fs) != 1 or name in bases:
                continue
            returns = [r for r in inside(fs[0].body) if isinstance(r, ast.Return)]
            made = lambda r: isinstance(r.value, ast.Call) and isinstance(r.value.func, ast.Name) and r.value.func.id in bases
            uses = sum(isinstance(n, ast.Attribute) and n.attr == name or isinstance(n, ast.Name) and n.id == name for n in ast.walk(self.module))
            if not returns or not all(made(r) for r in returns) or uses != len(sites):
                continue

            class Raise(ast.NodeTransformer):
                def visit_Return(self, r):
                    return at(ast.Raise(r.value, None), r)
            for i, s in enumerate(fs[0].body):
                fs[0].body[i] = Raise().visit(s)
            fs[0].returns = None
            hit = {id(n) for n in sites}

            class Call(ast.NodeTransformer):
                def visit_Raise(self, r):
                    return [at(ast.Expr(r.exc), r), *stmts("raise RuntimeError('unreachable')", r)] if id(r) in hit else r
            Call().visit(self.module)

    def dispatch(self):
        """TABLE[type(x)](x, ...) with a constant table of classes becomes a chain of tests, so each handler sees its own class."""
        names = {c.name for c in self.classes}
        parents = {b.id for c in self.classes for b in c.bases if isinstance(b, ast.Name)}
        homes = [(None, self.module.body, s) for s in self.module.body] + [(c, body, s) for c in self.classes for body in [c.body, *[m.body for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"]] for s in body]
        for c, body, s in homes:
            if not (isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.value, ast.Dict) and s.value.keys and all(isinstance(k, ast.Name) and k.id in names - parents for k in s.value.keys)):
                continue
            t = s.targets[0]
            if isinstance(t, ast.Name):
                key = t.id
            elif isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and c is not None:
                key = t.attr
            else:
                continue
            is_table = lambda n: isinstance(n, ast.Attribute) and n.attr == key or isinstance(n, ast.Name) and n.id == key and c is None
            uses = [n for n in ast.walk(self.module) if is_table(n) and n is not t]

            def fits(n):
                f = n.func
                return isinstance(f, ast.Subscript) and is_table(f.value) and isinstance(f.slice, ast.Call) and isinstance(f.slice.func, ast.Name) and f.slice.func.id == "type" and n.args and not n.keywords and ast.dump(f.slice.args[0]) == ast.dump(n.args[0]) and isinstance(n.args[0], ast.Name)
            calls = [n for n in ast.walk(self.module) if isinstance(n, ast.Call) and fits(n)]
            if not calls or len(calls) != len(uses) or len({len(n.args) for n in calls}) != 1:
                continue
            if c is not None and any(not (isinstance(n.func.value.value, ast.Name) and n.func.value.value.id == "self") or not any(n is x for x in ast.walk(c)) for n in calls):
                continue
            ps = [f"p{i}_" for i in range(len(calls[0].args))]
            f = f"by_class_{key}"
            new = stmts(f"def {f}({', '.join((['self'] if c else []) + ps)}): raise KeyError(type(p0_).__name__)", s)[0]
            tests = []
            for k, v in zip(s.value.keys, s.value.values):
                if isinstance(v, ast.Lambda) and len(v.args.args) == len(ps) and not v.args.defaults:
                    swap = {a.arg: p for a, p in zip(v.args.args, ps)}
                    e = copy.deepcopy(v.body)
                    for n in ast.walk(e):
                        if isinstance(n, ast.Name) and n.id in swap:
                            n.id = swap[n.id]
                else:
                    e = at(ast.Call(v, [ast.Name(p, ast.Load()) for p in ps], []), v)
                tests += stmts("if type(p0_) is K: return V", v, K=k, V=e)
            new.body = tests + new.body
            body[body.index(s)] = at(ast.Pass(), s)
            (c.body if c else self.module.body).append(new)
            if c is None:
                self.module.body.remove(new)
                self.module.body.insert(next(i for i, x in enumerate(self.module.body) if isinstance(x, (ast.FunctionDef, ast.ClassDef))), new)
            for n in calls:
                n.func = at(ast.Attribute(n.func.value.value, f, ast.Load()) if c else ast.Name(f, ast.Load()), n)

    def synthetic(self, text, n):
        c = stmts(text, n)[0]
        if all(c.name != x.name for x in self.classes):
            self.classes.append(c)
        return at(ast.Call(ast.Name(c.name, ast.Load()), [], []), n)

    def streams(self):
        """sys.stdout passed around as a value, and object() as a unique value."""
        this, full = self, self.d.full
        skip = set()
        for n in ast.walk(self.module):
            if isinstance(n, ast.Attribute):
                skip.add(id(n.value))
            if isinstance(n, ast.Call):
                skip.add(id(n.func))
                skip |= {id(k.value) for k in n.keywords if k.arg == "file"}
                if (full(n.func) or "").startswith("csv."):
                    skip |= {id(a) for a in n.args}

        class Do(ast.NodeTransformer):
            def visit_Attribute(self, n):
                self.generic_visit(n)
                if id(n) in skip or not isinstance(n.ctx, ast.Load):
                    return n
                if full(n) == "sys.stdout":
                    return this.synthetic("class Stdout_:\n def write(self, text): return sys.stdout.write(text)\n def flush(self): pass", n)
                if full(n) == "sys.stdout.write" or ast.unparse(n) == "sys.stdout.write":
                    return stmts("lambda text_: sys.stdout.write(text_)", n)[0].value
                return n

            def visit_Call(self, n):
                self.generic_visit(n)
                if isinstance(n.func, ast.Name) and n.func.id == "object" and not n.args and not n.keywords:
                    return this.synthetic("class Object_:\n pass", n)
                return n
        old = len(self.classes)
        Do().visit(self.module)
        # NotImplemented as an ordinary value, outside the operators of a class.
        within = {id(n) for c in self.classes for m in c.body if isinstance(m, ast.FunctionDef) and m.name.startswith("__") for n in ast.walk(m)}
        marks = [n for n in ast.walk(self.module) if isinstance(n, ast.Name) and n.id == "NotImplemented" and id(n) not in within]
        made = []
        if marks:
            made = stmts("NotImplemented_ = X", marks[0], X=self.synthetic("class NotImplementedType_:\n pass", marks[0]))
            for n in marks:
                n.id = "NotImplemented_"
        i = next((i for i, s in enumerate(self.module.body) if not isinstance(s, (ast.Import, ast.ImportFrom, ast.Expr))), 0)
        self.module.body[i:i] = self.classes[old:] + made

    def unbound(self):
        """Class.method used as a value, or called with the object as its first argument."""
        ms = {(c.name, m.name): m for c in self.classes for m in c.body if isinstance(m, ast.FunctionDef) and not m.decorator_list and not m.name.startswith("__")}

        class Do(ast.NodeTransformer):
            def visit_Call(self, n):
                f = n.func
                if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and (f.value.id, f.attr) in ms and n.args and not isinstance(n.args[0], ast.Starred):
                    f.value = n.args.pop(0)
                self.generic_visit(n)
                return n

            def visit_Attribute(self, n):
                self.generic_visit(n)
                if not (isinstance(n.value, ast.Name) and (n.value.id, n.attr) in ms and isinstance(n.ctx, ast.Load)):
                    return n
                a = ms[n.value.id, n.attr].args
                ps = [f"{x.arg}_" for x in a.args[:len(a.args) - len(a.defaults)]]
                return stmts(f"lambda {', '.join(ps)}: {ps[0]}.{n.attr}({', '.join(ps[1:])})", n)[0].value
        Do().visit(self.module)

    def special(self):
        """A copy of a function for each class passed to it, or for each list or object that it changes."""
        kinds = {c.name for c in self.classes}
        homes = [(self.module.body, s) for s in self.module.body] + [(c.body, s) for c in self.classes for s in c.body]
        defs = {}
        for body, f in homes:
            if isinstance(f, ast.FunctionDef):
                defs.setdefault(f.name, []).append((body, f))
        for name, found in defs.items():
            if len(found) != 1 or name.startswith("__"):
                continue
            body, f = found[0]
            deco = [ast.unparse(d) for d in f.decorator_list]
            if deco not in ([], ["staticmethod"]) or f.args.vararg or f.args.kwarg:
                continue
            ps = [a.arg for a in f.args.args]
            if body is not self.module.body and not deco:
                ps = ps[1:]
            uses = [n for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and n.attr == name or isinstance(n, ast.Name) and n.id == name]
            calls = [n for n in ast.walk(self.module) if isinstance(n, ast.Call) and any(n.func is u for u in uses)]
            if len(calls) < 2 or len(calls) != len(uses) or any(isinstance(a, ast.Starred) for n in calls for a in n.args) or any(c is n for c in calls for n in ast.walk(f)):
                continue
            stored = {n.id for n in ast.walk(f) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
            by_class, changed = [], []
            for i, p in enumerate(ps):
                if p in stored or any(len(n.args) <= i for n in calls):
                    continue
                if all(isinstance(n.args[i], ast.Name) and n.args[i].id in kinds for n in calls):
                    by_class.append(i)
                elif any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == p and (n.attr in ("append", "add", "insert", "extend") or not isinstance(n.ctx, ast.Load)) for n in ast.walk(f)):
                    if all(isinstance(n.args[i], (ast.Name, ast.Attribute)) for n in calls):
                        changed.append(i)
                elif all(isinstance(n.args[i], ast.Attribute) for n in calls) and len({n.args[i].attr for n in calls}) > 1 and any(isinstance(n, (ast.For, ast.comprehension)) and isinstance(n.iter, ast.Name) and n.iter.id == p for n in ast.walk(f)):
                    changed.append(i)
            if not by_class and sum(isinstance(n, ast.stmt) for n in ast.walk(f)) > 25:
                continue
            key = lambda n: tuple(ast.unparse(n.args[i]) for i in by_class + changed)
            keys = list(dict.fromkeys(key(n) for n in calls))
            if not by_class + changed or not (2 <= len(keys) <= 8 or by_class):
                continue
            new = []
            for j, k in enumerate(keys):
                g = copy.deepcopy(f)
                g.name = f"{name}_{j}_"
                swap = {ps[i]: v for i, v in zip(by_class, k)}
                for n in ast.walk(g):
                    if isinstance(n, ast.Name) and n.id in swap:
                        n.id = swap[n.id]
                g.args.args = [a for a in g.args.args if a.arg not in swap]
                new.append(g)
                for n in calls:
                    if key(n) == k and not hasattr(n, "special"):
                        n.special = g.name
            for n in calls:
                n.args = [a for i, a in enumerate(n.args) if i not in by_class]
                if isinstance(n.func, ast.Name):
                    n.func.id = n.special
                else:
                    n.func.attr = n.special
            i = body.index(f)
            body[i:i + 1] = new

    def getattrs(self):
        """getattr(x, name) with a name computed by the program: one of the methods whose name appears in it."""
        this = self
        texts = {n.value for n in ast.walk(self.module) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        texts |= {w for t in texts for w in t.split()}

        class Do(ast.NodeTransformer):
            cls = None

            def visit_ClassDef(self, c):
                self.cls = c
                self.generic_visit(c)
                self.cls = None
                return c

            def visit_Call(self, n):
                self.generic_visit(n)
                if not (isinstance(n.func, ast.Name) and n.func.id in ("getattr", "hasattr") and len(n.args) in (2, 3)):
                    return n
                x, key = n.args[:2]
                if isinstance(key, ast.Constant) and n.func.id == "getattr" and len(n.args) == 2:
                    return at(ast.Attribute(x, key.value, ast.Load()), n)
                if n.func.id != "getattr" or isinstance(key, ast.Constant) or not isinstance(x, (ast.Name, ast.Attribute)):
                    return n
                head = key.values[0].value if isinstance(key, ast.JoinedStr) and isinstance(key.values[0], ast.Constant) else key.left.value if isinstance(key, ast.BinOp) and isinstance(key.left, ast.Constant) else None
                good = lambda m: isinstance(m, ast.FunctionDef) and not m.decorator_list and not m.name.startswith("__") and (m.name.startswith(head) if head else m.name in texts)
                cs = [self.cls] if isinstance(x, ast.Name) and x.id == "self" else [c for c in this.classes if any(good(m) for m in c.body)]
                if len(cs) != 1 or cs[0] is None:
                    raise Refused(n.lineno, "getattr with this name is not supported yet")
                ms = [m for m in cs[0].body if good(m)]
                out = n.args[2] if len(n.args) == 3 else stmts("{'': lambda: None}[K]", n, K=key)[0].value
                for m in ms:
                    ps = [a.arg + "_" for a in m.args.args[1:len(m.args.args) - len(m.args.defaults)]]
                    out = stmts(f"(lambda {', '.join(ps)}: X.{m.name}({', '.join(ps)})) if K == {m.name!r} else R", n, X=x, K=key, R=out)[0].value
                return out
        Do().visit(self.module)

    def patterns(self):
        """A regular expression chosen by a condition: test the condition, then use a constant pattern."""
        for f in ast.walk(self.module):
            if not isinstance(f, ast.FunctionDef):
                continue
            stores = {}
            for n in inside(f.body):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                    stores[n.id] = stores.get(n.id, 0) + 1
            picks = {s.targets[0].id: s.value for s in inside(f.body) if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and stores[s.targets[0].id] == 1 and isinstance(s.value, ast.IfExp) and all(isinstance(x, ast.Constant) for x in (s.value.body, s.value.orelse))}
            for n in inside(f.body):
                if isinstance(n, ast.Call) and (self.d.full(n.func) or "").startswith("re.") and n.args:
                    p = n.args[0]
                    p = picks.get(p.id) if isinstance(p, ast.Name) else p
                    if isinstance(p, ast.IfExp) and not any(isinstance(x, ast.Call) for x in ast.walk(p.test)):
                        yes, no = (at(ast.Call(n.func, [x, *n.args[1:]], n.keywords), n) for x in (p.body, p.orelse))
                        n.__class__, n.test, n.body, n.orelse = ast.IfExp, copy.deepcopy(p.test), copy.deepcopy(yes), copy.deepcopy(no)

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
        partial = set()
        for c in self.classes:
            init = next((m for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"), None)
            if init is not None:
                if not init.args.defaults and not init.args.vararg and not init.args.kwonlyargs:
                    fs[c.name] = [p.arg for p in init.args.args[1:]]
            elif c.decorator_list or c.bases:
                fields = [s for s in c.body if isinstance(s, ast.AnnAssign)]
                if fields and all(isinstance(s, (ast.AnnAssign, ast.FunctionDef, ast.Expr, ast.Pass)) for s in c.body) and not any(isinstance(b, ast.Name) and b.id in [x.name for x in self.classes] for b in c.bases):
                    fs[c.name] = [s.target.id for s in fields if not s.value]
                    if any(s.value for s in fields):
                        partial.add(c.name)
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
                if len(n.keywords) == 1 and n.keywords[0].arg is None and n.func.id not in partial and not any(isinstance(x, ast.Starred) for x in n.args):
                    f = this.d.fresh("spread")
                    lead = [f"x{i}" for i in range(len(n.args))]
                    this.d.extra += stmts(f"def {f}({', '.join(lead + ['row_'])}):\n for k_ in row_:\n  if k_ not in {tuple(ps[len(lead):])!r}: raise TypeError(f\"{n.func.id}() got an unexpected keyword argument '{{k_}}'\")\n return {n.func.id}({', '.join(lead + [f'row_[{p!r}]' for p in ps[len(lead):]])})", n)
                    return at(ast.Call(ast.Name(f, ast.Load()), [*n.args, n.keywords[0].value], []), n)
                if n.args and isinstance(n.args[-1], ast.Starred) and not any(isinstance(x, ast.Starred) for x in n.args[:-1]) and all(k.arg is not None for k in n.keywords):
                    ps = [p for p in ps if p not in {k.arg for k in n.keywords}]
                    extra = [k.arg for k in n.keywords]
                    f = this.d.fresh("spread")
                    lead = [f"x{i}" for i in range(len(n.args) - 1)]
                    rest = [f"y{i}" for i in range(len(ps) - len(lead))]
                    if rest:
                        text = f"def {f}({', '.join(lead + ['rest_'] + [k + '_' for k in extra])}):\n {', '.join(rest)}, = rest_\n return {n.func.id}({', '.join(lead + rest + [f'{k}={k}_' for k in extra])})"
                        this.d.extra += stmts(text, n)
                        return at(ast.Call(ast.Name(f, ast.Load()), [*n.args[:-1], n.args[-1].value, *(k.value for k in n.keywords)], []), n)
                return n
        Do().visit(self.module)
