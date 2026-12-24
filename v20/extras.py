"""Small rewrites of common Python that run before all others: each replaces a construct by plainer Python."""
import ast
import builtins
import copy

from methods import FUNCTIONS, METHODS, TEMPLATE
from types_ import Refused, place

ABSTRACT = {"Mapping": ["dict"], "MutableMapping": ["dict"], "Sequence": ["list", "tuple", "str"], "MutableSequence": ["list"], "Set": ["set"], "MutableSet": ["set"], "Iterable": ["list", "tuple", "str", "dict", "set"],
            "Collection": ["list", "tuple", "str", "dict", "set"], "Sized": ["list", "tuple", "str", "dict", "set"]}
TYPING = {"typing", "collections.abc", "types", "typing_extensions"}
ESCAPED = "()[]{}?*+-|^$\\.&~# \t\n\r\v\f"


class Extras:
    def __init__(self, rewrites):
        from classes import at, stmts
        self.at, self.stmts = at, stmts
        self.r, self.d, self.module = rewrites, rewrites.d, rewrites.module

    def run(self):
        self.new = []
        self.groups()
        self.types()
        self.exceptions()
        self.classes()
        self.hooks()
        self.late()
        self.noted_functions()
        self.wrapped()
        self.statements()
        self.expressions()
        self.nested()
        self.lambdas()
        self.defaults()

    # ----- types that exist only for the reader -----
    def groups(self):
        """Shape = Circle | Square, or a tuple of classes, where the name is only used in isinstance() and annotations."""
        names = [s.name for s in self.module.body if isinstance(s, ast.ClassDef)]
        for s in self.module.body:
            if isinstance(s, ast.ClassDef) and names.count(s.name) > 1:
                raise Refused(s.lineno, f"two classes with the name {s.name} are not supported yet")
        kinds = {*names} | {"int", "str", "float", "bool", "list", "dict", "tuple", "set"}
        parts = lambda x: parts(x.left) + parts(x.right) if isinstance(x, ast.BinOp) and isinstance(x.op, ast.BitOr) else [y for z in x.elts for y in parts(z)] if isinstance(x, ast.Tuple) else [x]
        found = {}
        for s in self.module.body:
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and isinstance(s.value, (ast.BinOp, ast.Tuple)):
                ks = [y for x in parts(s.value) for y in (found[x.id][1] if isinstance(x, ast.Name) and x.id in found else [x])]
                if ks and all(isinstance(k, ast.Name) and k.id in kinds or isinstance(k, ast.Constant) and k.value is None for k in ks):
                    found[s.targets[0].id] = s, ks
        if not found:
            return
        notes = {id(n) for x in ast.walk(self.module) for a in [getattr(x, "annotation", None), getattr(x, "returns", None)] if a is not None for n in ast.walk(a)}
        tests = {id(n) for x in ast.walk(self.module) if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in ("isinstance", "issubclass") and len(x.args) == 2 for n in parts(x.args[1])}
        inside = {id(n) for s, _ in found.values() for n in ast.walk(s.value)}
        for name in list(found):
            if any(isinstance(n, ast.Name) and n.id == name and not isinstance(n.ctx, ast.Store) and id(n) not in notes | tests | inside for n in ast.walk(self.module)) or sum(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store) for n in ast.walk(self.module)) != 1:
                del found[name]
        for x in ast.walk(self.module):
            if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in ("isinstance", "issubclass") and len(x.args) == 2 and any(isinstance(n, ast.Name) and n.id in found for n in parts(x.args[1])):
                x.args[1] = self.at(ast.Tuple([copy.deepcopy(k) for n in parts(x.args[1]) for k in (found[n.id][1] if isinstance(n, ast.Name) and n.id in found else [n])], ast.Load()), x)
        self.module.body = [s for s in self.module.body if not any(s is t for t, _ in found.values())]

    def types(self):
        d, gone = self.d, set()
        is_type = lambda x: isinstance(x, ast.Subscript) and ((d.full(x.value) or "").rpartition(".")[0] in TYPING or isinstance(x.value, ast.Name) and x.value.id in ("list", "dict", "tuple", "set", "type", "frozenset") and x.value.id not in d.taken) \
            or (d.full(x) or "").rpartition(".")[0] in TYPING or isinstance(x, ast.BinOp) and isinstance(x.op, ast.BitOr) and (is_type(x.left) or is_type(x.right) or all(isinstance(y, (ast.Name, ast.Constant)) and getattr(y, "id", None) in (None, *dir(builtins)) and getattr(y, "value", None) is None for y in (x.left, x.right)))
        body, same = [], set()
        for s in self.module.body:
            if isinstance(s, ast.TypeAlias):
                continue
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) or isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name) and s.value is not None:
                t = s.targets[0].id if isinstance(s, ast.Assign) else s.target.id
                if isinstance(s, ast.AnnAssign) and "TypeAlias" in ast.unparse(s.annotation) or is_type(s.value) or isinstance(s.value, ast.Call) and d.full(s.value.func) in ("typing.TypeVar", "typing.ParamSpec"):
                    gone.add(t)
                    continue
                if isinstance(s.value, ast.Call) and d.full(s.value.func) == "typing.NewType":
                    same.add(t)
                    continue
            if isinstance(s, ast.If) and ast.unparse(s.test) in ("TYPE_CHECKING", "typing.TYPE_CHECKING"):
                body += s.orelse
                continue
            body.append(s)
        self.module.body = body
        this = self
        for c in [c for c in ast.walk(self.module) if isinstance(c, ast.ClassDef)]:
            for i, s in enumerate(c.body):
                # name = property(getter) is the same as the decorator.
                if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Call) and isinstance(s.value.func, ast.Name) and s.value.func.id == "property" and len(s.value.args) == 1 and not s.value.keywords:
                    g = s.value.args[0]
                    if isinstance(g, ast.Lambda):
                        c.body[i] = self.stmts(f"@property\ndef {s.targets[0].id}(self): return 0", s)[0]
                        c.body[i].args, c.body[i].body[0].value = g.args, g.body
                    elif isinstance(g, ast.Name):
                        c.body[i] = self.stmts(f"@property\ndef {s.targets[0].id}(self): return self.{g.id}()", s)[0]

        class Do(ast.NodeTransformer):
            def visit_FunctionDef(self, f):
                f.type_params = []
                if any(d.full(x) == "typing.overload" for x in f.decorator_list):
                    return None
                f.decorator_list = [x for x in f.decorator_list if d.full(x) not in ("typing.final", "typing.override", "typing.no_type_check")]
                self.generic_visit(f)
                return f

            def visit_ClassDef(self, c):
                c.type_params = []
                c.decorator_list = [x for x in c.decorator_list if d.full(x) not in ("typing.final", "typing.runtime_checkable")]
                self.generic_visit(c)
                return c

            def visit_AnnAssign(self, s):
                s.value = s.value and self.visit(s.value)
                s.target = self.visit(s.target)
                return s

            def visit_arg(self, a):
                a.annotation = None
                return a

            def visit_Call(self, n):
                if isinstance(n.func, ast.Name) and n.func.id in same and len(n.args) == 1:
                    return self.visit(n.args[0])
                if isinstance(n.func, ast.Name) and n.func.id == "isinstance" and len(n.args) == 2:
                    ks = n.args[1].elts if isinstance(n.args[1], ast.Tuple) else [n.args[1]]
                    while any(isinstance(k, ast.BinOp) for k in ks):
                        ks = [y for k in ks for y in ((k.left, k.right) if isinstance(k, ast.BinOp) else (k,))]
                    out = []
                    for k in ks:
                        m = (d.full(k) or "").rpartition(".")
                        if m[0] in TYPING and m[2] == "Callable":
                            if len(ks) > 1:
                                raise Refused(n.lineno, "this isinstance test is not supported yet")
                            return self.visit(this.at(ast.Call(ast.Name("callable", ast.Load()), n.args[:1], []), n))
                        out += [this.at(ast.Name(x, ast.Load()), n) for x in [*ABSTRACT[m[2]], *getattr(this.module, "abstract", {}).get(m[2], ())]] if m[0] in TYPING and m[2] in ABSTRACT else [k]
                    if len(out) > 1 or len(ks) > 1:
                        n.args[1] = this.at(ast.Tuple(out, ast.Load()), n)
                    elif out:
                        n.args[1] = out[0]
                self.generic_visit(n)
                return n
        Do().visit(self.module)
        for s in ast.walk(self.module):
            if isinstance(s, ast.ImportFrom) and s.module in TYPING:
                s.module = "typing"
            elif isinstance(s, ast.Import):
                for a in s.names:
                    if a.name in TYPING - {"typing"} and a.asname:
                        a.name = "typing"
                    elif a.name == "collections.abc":
                        a.name = "collections"

    # ----- exceptions -----
    def exceptions(self):
        """An exception class with several bases is caught by a handler for any of them."""
        classes = {c.name: c for c in self.r.classes}
        known = lambda n: isinstance(getattr(builtins, n, None), type) and issubclass(getattr(builtins, n), BaseException)

        def above(n):
            if n in classes:
                return {n}.union(*(above(b.id) for b in classes[n].bases if isinstance(b, ast.Name)))
            return {k.__name__ for k in getattr(builtins, n).__mro__} if known(n) else {n}
        more = {}
        for c in classes.values():
            if len(c.bases) > 1 and all(isinstance(b, ast.Name) for b in c.bases) and any("BaseException" in above(b.id) for b in c.bases):
                # One base stays, which decides how it prints: KeyError shows its key as repr() does.
                errs = [b for b in c.bases if "BaseException" in above(b.id)]
                plain = all(isinstance(s, ast.Pass) or isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) for k in classes.values() if "BaseException" in above(k.name) for s in k.body)
                c.keyed = "KeyError" in above(c.name)
                keep = next((b for b in errs if plain and "KeyError" in above(b.id)), errs[0])
                rest = set().union(*(above(b.id) for b in c.bases)) - above(keep.id)
                for b in c.bases:
                    if b is not keep and b.id in classes and "BaseException" not in above(b.id):
                        raise Refused(c.lineno, "an exception class with this base is not supported yet")
                c.bases = [keep]
                for x in rest:
                    more.setdefault(x, []).append(c.name)
        if not more:
            return
        for h in ast.walk(self.module):
            if isinstance(h, ast.ExceptHandler) and h.type is not None:
                ts = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
                new = [n for t in ts if isinstance(t, ast.Name) for n in more.get(t.id, ())]
                if new:
                    h.type = self.at(ast.Tuple([*ts, *(ast.Name(n, ast.Load()) for n in dict.fromkeys(new))], ast.Load()), h)

    # ----- classes inside functions -----
    def classes(self):
        out = []
        for f in [n for n in ast.walk(self.module) if isinstance(n, ast.FunctionDef)]:
            for c in [s for s in f.body if isinstance(s, ast.ClassDef)]:
                inner = {n.id for n in ast.walk(f) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} | {a.arg for a in ast.walk(f.args) if isinstance(a, ast.arg)}
                own = {n.id for n in ast.walk(c) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} | {a.arg for a in ast.walk(c) if isinstance(a, ast.arg)}
                used = {n.id for n in ast.walk(c) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
                if used & (inner - own) or any(isinstance(s, ast.Assign) for s in c.body) or any(isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n is not c and n.name == c.name for n in ast.walk(self.module)):
                    continue
                f.body.remove(c)
                out.append(c)
            f.body = f.body or [self.at(ast.Pass(), f)]
        if out:
            i = next((i for i, s in enumerate(self.module.body) if not isinstance(s, (ast.Import, ast.ImportFrom, ast.ClassDef)) and not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))), len(self.module.body))
            self.module.body[i:i] = out
            self.r.classes[:] = [s for s in self.module.body if isinstance(s, ast.ClassDef)]

    def hooks(self):
        """__init_subclass__ runs once for each subclass, right after the subclass is made."""
        by = {c.name: c for c in self.r.classes}
        up = lambda c: [y for b in c.bases if isinstance(b, ast.Name) and b.id in by for y in [by[b.id], *up(by[b.id])]]
        hook = {c.name: m for c in self.r.classes for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__init_subclass__"}
        if not hook:
            return
        body = []
        for s in self.module.body:
            body.append(s)
            m = next((hook[c.name] for c in up(s) if c.name in hook), None) if isinstance(s, ast.ClassDef) else None
            if m is None:
                continue
            f = copy.deepcopy(m)
            f.name, f.decorator_list = self.d.fresh("subclass"), []
            f.args.args, f.args.posonlyargs = f.args.posonlyargs + f.args.args, []
            cls = f.args.args.pop(0).arg
            f.body = [x for x in f.body if not (isinstance(x, ast.Expr) and "super().__init_subclass__" in ast.unparse(x))] or [self.at(ast.Pass(), m)]
            if f.args.kwarg and not any(isinstance(n, ast.Name) and n.id == f.args.kwarg.arg for n in ast.walk(f)):
                f.args.kwarg = None
            for n in ast.walk(f):
                if isinstance(n, ast.Name) and n.id == cls:
                    n.id = s.name
            have = {t.id for c in (s, *up(s)) for x in c.body for t in ([x.target] if isinstance(x, ast.AnnAssign) and x.value else x.targets if isinstance(x, ast.Assign) else [ast.Name(x.name)] if isinstance(x, ast.FunctionDef) else []) if isinstance(t, ast.Name)}

            class Known(ast.NodeTransformer):
                def visit_Call(self, n):
                    self.generic_visit(n)
                    if ast.unparse(n.func) == "hasattr" and len(n.args) == 2 and ast.unparse(n.args[0]) == s.name and isinstance(n.args[1], ast.Constant):
                        return ast.copy_location(ast.Constant(n.args[1].value in have), n)
                    return n
            Known().visit(f)
            kws = [k for k in s.keywords if k.arg != "metaclass"]
            s.keywords = [k for k in s.keywords if k not in kws]
            body += [f, self.at(ast.Expr(ast.Call(ast.Name(f.name, ast.Load()), [], kws)), s)]
        self.module.body = body
        for c in self.r.classes:
            c.body = [m for m in c.body if m is not hook.get(c.name)] or [self.at(ast.Pass(), c)]

    def late(self):
        """An attribute that only a method other than __init__ sets: it starts out missing."""
        by = {c.name: c for c in self.r.classes}
        up = lambda c: [c] + [y for b in c.bases if isinstance(b, ast.Name) and b.id in by for y in up(by[b.id])]
        family = {n: {x.name for c in self.r.classes for x in up(c) if n in {y.name for y in up(c)}} for n in by}
        # x.__dict__.pop("name", None) forgets a cached property and nothing else.
        plain = {id(n.func.value) for n in ast.walk(self.module) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "pop" and len(n.args) == 2 and isinstance(n.args[0], ast.Constant)}
        made = [n for n in ast.walk(self.module) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "__new__"]
        for c in self.r.classes:
            data = any("dataclass" in ast.unparse(d) for d in c.decorator_list)
            # An object that C.__new__(C) makes has no fields yet.
            c.blank = any(ast.unparse(n.func.value) in family[c.name] or any(n is x for x in ast.walk(c)) for n in made)
            if any(not isinstance(b, ast.Name) or b.id not in by for b in c.bases if ast.unparse(b) not in ("ABC", "abc.ABC", "object")):
                continue
            have, mine = set(), {}
            for n in family[c.name]:
                for s in by[n].body:
                    if isinstance(s, ast.FunctionDef):
                        have.add(s.name)
                        this = s.args.args[0].arg if s.args.args else None
                        for x in ast.walk(s):
                            if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == this and isinstance(x.ctx, ast.Store):
                                if s.name == "__init__" and not c.blank:
                                    have.add(x.attr)
                                elif n == c.name and not any(ast.unparse(d) in ("classmethod", "staticmethod") for d in s.decorator_list):
                                    mine[x.attr] = s
                    elif isinstance(s, (ast.Assign, ast.AnnAssign)):
                        have |= {x.id for t in (s.targets if isinstance(s, ast.Assign) else [s.target]) for x in ast.walk(t) if isinstance(x, ast.Name)}
            mine |= {a: c for a in getattr(c, "args_late", ())}
            # The compiler asks for the ones that __init__ sets only in some branches.
            names = [a for a in mine if a not in have and not data] + sorted({h[0][5:].split(".")[1] for h in getattr(self.module, "hints", ()) if h[0].startswith(f"late:{c.name}.")})
            if names and not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("vars", "delattr") or isinstance(n, ast.Attribute) and n.attr == "__dict__" and id(n) not in plain for n in ast.walk(self.module)):
                c.late = names

    def wrapped(self):
        """@wraps(m) on an inner function, where m is a parameter around it: the function value takes the name of m."""
        for f in ast.walk(self.module):
            if not isinstance(f, ast.FunctionDef):
                continue
            ps = {a.arg for a in f.args.args + f.args.posonlyargs + f.args.kwonlyargs}
            ps -= {n.id for n in ast.walk(f) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
            for g in f.body:
                if isinstance(g, ast.FunctionDef) and len(g.decorator_list) == 1 and isinstance(d := g.decorator_list[0], ast.Call) and self.d.full(d.func) == "functools.wraps" and len(d.args) == 1 and not d.keywords and isinstance(d.args[0], ast.Name) and d.args[0].id in ps:
                    if not any(isinstance(n, ast.Name) and n.id == g.name for h in ast.walk(f) if h is not f and isinstance(h, (ast.FunctionDef, ast.Lambda)) for n in ast.walk(h)):
                        g.wraps, g.decorator_list, g._fields = d.args[0], [], (*g._fields, "wraps")  # later passes see it too

    def noted_functions(self):
        """f.label = "x", where f is a function value: a list of the module holds the functions and their notes."""
        hints = {h[1:]: h[0][5:] for h in getattr(self.module, "hints", ()) if h[0].startswith("note:")}
        if not hints:
            return
        this, used = self, set()

        def call(what, a, n, *args):
            used.add(a)
            return this.at(ast.Call(ast.Name(f"{what}_{a}_", ast.Load()), list(args), []), n)

        class Do(ast.NodeTransformer):
            def visit_Assign(self, s):
                self.generic_visit(s)
                t = s.targets[0]
                if len(s.targets) == 1 and isinstance(t, ast.Attribute) and place(t) in hints:
                    return this.at(ast.Expr(call("note", t.attr, s, t.value, s.value)), s)
                return s

            def visit_AugAssign(self, s):
                self.generic_visit(s)
                t = s.target
                if isinstance(t, ast.Attribute) and place(t) in hints and isinstance(t.value, ast.Name):
                    return this.at(ast.Expr(call("note", t.attr, s, t.value, ast.BinOp(call("noted", t.attr, s, copy.deepcopy(t.value)), s.op, s.value))), s)
                return s

            def visit_Attribute(self, n):
                self.generic_visit(n)
                return call("noted", n.attr, n, n.value) if place(n) in hints and isinstance(n.ctx, ast.Load) else n

            def visit_Call(self, n):
                self.generic_visit(n)
                if place(n) in hints and isinstance(n.func, ast.Name):
                    a = n.args[1].value
                    has = call("has_note", a, n, n.args[0])
                    return has if n.func.id == "hasattr" else this.at(ast.IfExp(has, call("noted", a, n, copy.deepcopy(n.args[0])), n.args[2]), n)
                return n
        Do().visit(self.module)
        # A method that was noted in its class is known by its name when an object gives it later.
        inside = {f.name for c in ast.walk(self.module) if isinstance(c, ast.ClassDef) for f in c.body if isinstance(f, ast.FunctionDef) and f.decorator_list}
        inside -= {f.name for c in ast.walk(self.module) if not isinstance(c, ast.ClassDef) and isinstance(getattr(c, "body", None), list) for f in c.body if isinstance(f, ast.FunctionDef)}
        same = "g is f" + (f" or g.__name__ == f.__name__ and f.__name__ in {sorted(inside)!r}" if inside else "")
        for a in sorted(used):
            i = next((i for i, s in enumerate(self.module.body) if not isinstance(s, (ast.Import, ast.ImportFrom)) and not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))), 0)
            self.module.body[i:i] = self.stmts(f"""
notes_{a}_ = []
def note_{a}_(f, x):
    for i, (g, _) in enumerate(notes_{a}_):
        if g is f:
            notes_{a}_[i] = (f, x)
            return
    notes_{a}_.append((f, x))
def has_note_{a}_(f): return any({same} for g, _ in notes_{a}_)
def noted_{a}_(f):
    for g, x in notes_{a}_:
        if {same}: return x
    raise AttributeError("'function' object has no attribute '{a}'")
""", self.module.body[i])

    # ----- statements -----
    def statements(self):
        at = self.at
        this = self
        mine = any(isinstance(f, ast.FunctionDef) and f.name == "update" for c in ast.walk(self.module) if isinstance(c, ast.ClassDef) for f in c.body)

        class Do(ast.NodeTransformer):
            def visit_Expr(self, s):
                self.generic_visit(s)
                c = s.value
                if (not mine or isinstance(c, ast.Call) and ("update by name", *place(c)) in getattr(this.module, "hints", ())) and isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "update":
                    f = c.func
                    simple = isinstance(f.value, ast.Name) or isinstance(f.value, ast.Attribute) and isinstance(f.value.value, ast.Name)
                    if len(c.args) > 1 and not c.keywords and simple and not any(isinstance(x, ast.Starred) for x in c.args):
                        return [at(ast.Expr(ast.Call(copy.deepcopy(f), [x], [])), s) for x in c.args]
                    if c.keywords and all(k.arg for k in c.keywords) and (simple or not c.args):
                        d = ast.Dict([ast.Constant(k.arg) for k in c.keywords], [k.value for k in c.keywords])
                        return [at(ast.Expr(ast.Call(copy.deepcopy(f), [x], [])), s) for x in [*c.args, d]]
                return s
        Do().visit(self.module)

    # ----- expressions -----
    def expressions(self):
        this, d, hints = self, self.d, getattr(self.module, "hints", ())
        expr = lambda text, n, **parts: self.stmts(text, n, **parts)[0].value
        iters = ("map", "filter", "zip", "iter", "enumerate", "reversed")

        class Do(ast.NodeTransformer):
            def visit(self, n):
                n = super().visit(n)
                for h in hints if isinstance(n, ast.expr) and not hasattr(n, "listed") else ():
                    merged = h[0].startswith("iterating an object") and h[2:4] == (getattr(n, "lineno", 0), getattr(n, "col_offset", 0)) and isinstance(n, ast.Call) and d.full(n.func) == "heapq.merge"
                    if (merged or h[1:] == place(n)) and h[0].startswith("iterating an object"):
                        n.listed = True
                        walk = lambda x: this.call(f"def items(x):\n" + "".join(f" if isinstance(x, {c}):\n  for y in x: yield y\n  return\n" for c in dict.fromkeys(c for g in hints if g[2:4] == h[2:4] and g[0].startswith("iterating an object") for c in g[0].split(":")[1].split(","))) + (" for y in x: yield y" if not merged else ""), n, [x])
                        if merged:
                            # The collections that are merged are the ones to walk through.
                            n.args = [this.at(ast.Starred(expr("[W for x_ in X]", n, W=walk(this.at(ast.Name("x_", ast.Load()), n)), X=x.value), ast.Load()), n) if isinstance(x, ast.Starred) else walk(x) for x in n.args]
                            return n
                        return walk(n)
                if isinstance(n, ast.expr) and any(h[0].startswith(("the value of an enumeration", "an enumeration or something else:")) and h[2:] == place(n)[1:] for h in hints) and not hasattr(n, "bare"):
                    n.bare = True
                    for h in hints:
                        if h[0].startswith("an enumeration or something else:") and h[2:] == place(n)[1:]:
                            return this.call(f"def bare(x):\n return x.value if isinstance(x, ({h[0].split(':')[1]},)) else x", n, [n])
                    out = this.at(ast.Attribute(n, "value", ast.Load()), n)
                    out.unwrapped = True
                    return out
                if isinstance(n, ast.Call) and ("keeping a view", *place(n)) in hints and isinstance(n.func, ast.Attribute) and n.func.attr in ("values", "keys", "items") and not hasattr(n, "listed"):
                    n.listed = True
                    return expr("list(X)", n, X=n)
                if isinstance(n, ast.Call) and ("a default for the next item", *place(n)) in hints and not hasattr(n, "listed"):
                    n.listed = True
                    return this.call("def next_or(x, d):\n try: return next(x)\n except StopIteration: return d", n, n.args)
                if isinstance(n, ast.expr) and ("members of an enumeration that are text", *place(n)) in hints and not hasattr(n, "listed"):
                    n.listed = True
                    return expr("[m_.value for m_ in X]", n, X=n)
                if isinstance(n, ast.expr) and ("a dict from an object", *place(n)) in hints and not hasattr(n, "listed"):
                    n.listed = True
                    return this.call("def row_of(x): return {k: x[k] for k in x.keys()}", n, [n])
                if isinstance(n, ast.Call) and ("a dict or pairs", *place(n)) in hints and not hasattr(n, "listed"):
                    n.listed = True
                    made = this.call("def pairs(x):\n if isinstance(x, dict): return dict(x)\n return dict(x)", n, n.args)
                    if isinstance(n.func, ast.Name):
                        return made
                    n.args = [made]  # d.update(x)
                    return n
                for h in hints if isinstance(n, ast.BinOp) and not hasattr(n, "listed") else ():
                    if h[1:] == place(n) and h[0].startswith("a tuple for %:"):
                        k = int(h[0].split(":")[1])
                        made = this.call(f"def filled(t):\n if not isinstance(t, tuple): raise TypeError('not enough arguments for format string')\n return {ast.unparse(n.left)} % ({', '.join(f't[{i}]' for i in range(k))},)", n, [n.right])
                        made.listed = True
                        return made
                if isinstance(n, ast.expr) and ("unpacking an object", *place(n)) in hints and not hasattr(n, "listed"):
                    n.listed = True
                    return this.at(ast.Call(ast.Name("list", ast.Load()), [n], []), n)
                return n

            def visit_Set(self, n):
                self.generic_visit(n)
                if ("* in a set", *place(n)) in hints:
                    return this.at(ast.Call(ast.Name("set", ast.Load()), [ast.List(n.elts, ast.Load())], []), n)
                return n

            def frozen(self, n, targets, before):
                for t in targets:
                    if isinstance(t, ast.Attribute) and ("a field of a frozen class", *place(t)) in hints:
                        if len(targets) > 1:
                            raise Refused(n.lineno, "several targets, one in a frozen class, are not supported yet")
                        return [this.at(x, n) for x in [*(ast.Expr(b) for b in before if not isinstance(b, ast.Constant)), ast.Expr(t.value), *ast.parse('raise FrozenInstanceError("cannot assign to field ' + repr(t.attr) + '")').body]]
                return n

            def visit_AugAssign(self, n):
                self.generic_visit(n)
                t = n.target
                return self.frozen(n, [t], [ast.BinOp(ast.Attribute(t.value, t.attr, ast.Load()), n.op, n.value)] if isinstance(t, ast.Attribute) else [])

            def visit_Assign(self, n):
                self.generic_visit(n)
                if isinstance(made := self.frozen(n, n.targets, [n.value]), list):
                    return made
                if any(isinstance(t, ast.Subscript) and ("assigning to a slice", *place(t)) in hints for t in n.targets):
                    n.value = this.at(ast.Call(ast.Name("list", ast.Load()), [n.value], []), n)
                return n

            def visit_BinOp(self, n):
                self.generic_visit(n)
                if isinstance(n.op, ast.Pow) and ("a negative power", *place(n)) in hints:
                    n.left = this.at(ast.Call(ast.Name("float", ast.Load()), [n.left], []), n.left)
                return n

            def visit_UnaryOp(self, n):
                self.generic_visit(n)
                if isinstance(n.op, ast.UAdd) and ("the positive counts", *place(n)) in hints:
                    return this.call("def positive(c):\n if c is None: raise TypeError(\"bad operand type for unary +: 'NoneType'\")\n out = Counter({k: c[k] for k in c if c[k] > 0})\n return out", n, [n.operand])
                if isinstance(n.op, ast.USub) and ("the negative counts", *place(n)) in hints:
                    return this.call("def negative(c):\n if c is None: raise TypeError(\"bad operand type for unary -: 'NoneType'\")\n out = Counter({k: -c[k] for k in c if c[k] < 0})\n return out", n, [n.operand])
                return n

            def visit_Call(self, n):
                if this.d.full(n.func) == "collections.Counter" and n.keywords and not n.args and all(k.arg for k in n.keywords):
                    n.args, n.keywords = [this.at(ast.Dict([this.at(ast.Constant(k.arg), n) for k in n.keywords], [k.value for k in n.keywords]), n)], []
                if isinstance(n.func, ast.Name) and n.func.id in ("list", "sorted", "set", "tuple", "sum", "any", "all", "min", "max", "dict", "frozenset", "enumerate") or isinstance(n.func, ast.Attribute) and n.func.attr in ("extend", "join", "update", "union", "fromkeys"):
                    for x in n.args[:1]:
                        # Everything is read at once here, so a list does as well as an iterator.
                        if isinstance(x, ast.IfExp) and ("a conditional iterator", *place(x)) in hints:
                            x.body, x.orelse = (this.at(ast.Call(ast.Name("list", ast.Load()), [y], []), y) for y in (x.body, x.orelse))
                self.generic_visit(n)
                for h in hints:
                    if h[1:] == place(n) and h[0].startswith("written out:"):
                        return this.call(f"def fields_of(_):\n return {h[0][12:]}", n, n.args)
                    if h[1:] == place(n) and h[0].startswith("replace by name:") and isinstance(k := n.keywords[0].value, ast.Dict) and k.keys and None not in k.keys:
                        # replace(x, **{name: value}): one call for each field that name may be.
                        method = isinstance(n.func, ast.Attribute) and n.func.attr == "_replace"
                        what = "o_._replace({}=v_)" if method else ast.unparse(n.func) + "(o_, {}=v_)"
                        x = n.func.value if method else n.args[0]
                        for key, v in zip(k.keys, k.values):
                            x = this.call("def replaced(o_, k_, v_):\n" + "".join(f" if k_ == {f!r}: return {what.format(f)}\n" for f in h[0].split(":")[1].split(",")) + " raise TypeError(f'got an unexpected keyword argument {k_!r}')", n, [x, key, v])
                        return x
                if ("a set method with several arguments", *place(n)) in hints and not any(isinstance(x, ast.Starred) for x in n.args):
                    if not n.args:
                        return this.at(ast.Call(ast.Attribute(n.func.value, "copy", ast.Load()), [], []), n)
                    out = n.func.value
                    for x in n.args:
                        out = this.at(ast.Call(ast.Attribute(out, n.func.attr, ast.Load()), [x], []), x)
                    return out
                m = d.full(n.func) or (n.func.id if isinstance(n.func, ast.Name) and n.func.id not in d.taken else "")
                kw = {k.arg: k.value for k in n.keywords}
                if any((f"a {k} of a value just made", *place(n)) in hints for k in ("method", "function")) and not m and isinstance(n.func, ast.Attribute) and None not in kw:
                    ps = "".join(f", {k}_" for k in kw)
                    return this.call(f"def held(it{ps}):\n return it.{n.func.attr}({', '.join(f'{k}={k}_' for k in kw)})", n, [n.func.value, *kw.values()])
                if ("a key that may be None", *place(n)) in hints and any(k.arg == "key" for k in n.keywords):
                    key = next(k.value for k in n.keywords if k.arg == "key")
                    bare = this.at(ast.Call(n.func, n.args, [k for k in n.keywords if k.arg != "key"]), n)
                    return this.at(ast.IfExp(this.at(ast.Compare(copy.deepcopy(key), [ast.IsNot()], [ast.Constant(None)]), n), n, copy.deepcopy(bare)), n)
                if (h := next((h for h in hints if h[0].startswith("starred fields:") and h[1:] == place(n)), None)) and len(n.args) == 1 and isinstance(n.args[0], ast.Starred):
                    low, high = map(int, h[0].split(":")[1:])
                    rows = "".join(f" if len(xs_) == {i}: return {ast.unparse(n.func)}({', '.join(f'xs_[{j}]' for j in range(i))})\n" for i in range(high, low - 1, -1))
                    return this.call(f"def filled(ys_):\n xs_ = list(ys_)\n{rows} native_stop('a wrong number of values for the fields of {ast.unparse(n.func)} is not supported by the experiment')", n, [n.args[0].value])
                if ("divmod of values just made", *place(n)) in hints:
                    return this.call("def divided(a_, b_):\n return divmod(a_, b_)", n, n.args)
                if ("a function of a value just made", *place(n)) in hints and None not in kw:
                    ps = "".join(f", {k}_" for k in kw)
                    return this.call(f"def held(it{ps}):\n return F(it{''.join(f', {k}={k}_' for k in kw)})", n, [*n.args, *kw.values()], F=n.func)
                if m == "operator.methodcaller" and n.args and isinstance(n.args[0], ast.Constant) and all(isinstance(x, ast.Constant) for x in [*n.args, *kw.values()]):
                    out = expr(f"lambda x_: x_.{n.args[0].value}()", n)
                    out.body.args, out.body.keywords = n.args[1:], n.keywords
                    return out
                if m == "zip" and set(kw) == {"strict"} and 2 <= len(n.args) <= 4 and not any(isinstance(x, ast.Starred) for x in n.args):
                    if isinstance(kw["strict"], ast.Constant) and not kw["strict"].value:
                        n.keywords = []
                        return n
                    q = range(len(n.args))
                    text = f"def zip_strict({', '.join(f'x{i}' for i in q)}):\n" + "".join(f" l{i} = list(x{i})\n" for i in q)
                    text += f" for t in zip({', '.join(f'l{i}' for i in q)}): yield t\n"
                    first = lambda i: "argument 1" if i == 1 else f"arguments 1-{i}"
                    for i in q[1:]:
                        same = " and ".join(f"len(l{j}) == len(l0)" for j in range(1, i)) or "True"
                        text += f" if {same} and len(l{i}) != len(l0): raise ValueError('zip() argument {i + 1} is ' + ('shorter' if len(l{i}) < len(l0) else 'longer') + ' than {first(i)}')\n"
                    return this.call(text, n, n.args)
                if m == "math.hypot" and len(n.args) not in (1, 2) and not kw and not any(isinstance(x, ast.Starred) for x in n.args):
                    return expr("native_vnorm(XS)", n, XS=this.at(ast.List([this.at(ast.Call(ast.Name("float", ast.Load()), [x], []), n) for x in n.args], ast.Load()), n))
                if m == "math.hypot" and len(n.args) == 1 and isinstance(n.args[0], ast.Starred) and not kw:
                    return expr("native_vnorm([float(x_) for x_ in XS])", n, XS=n.args[0].value)
                if m in FUNCTIONS and None not in kw and (m == "math.dist" or not any(isinstance(x, ast.Starred) for x in n.args)):
                    out = this.call(FUNCTIONS[m].strip(), n, n.args)
                    out.keywords = n.keywords
                    return out
                if m == "collections.defaultdict" and n.args and isinstance(n.args[0], (ast.Name, ast.Attribute)):
                    f = n.args[0]
                    if isinstance(f, ast.Attribute) and not d.full(f) or isinstance(f, ast.Name) and f.id in {x.name for x in ast.walk(this.module) if isinstance(x, ast.FunctionDef)}:
                        n.args[0] = this.at(ast.Lambda(ast.arguments([], [], None, [], [], None, []), ast.Call(f, [], [])), n)
                if m == "pow" and len(n.args) == 2 and not kw and not any(isinstance(x, ast.Starred) for x in n.args):
                    out = this.at(ast.BinOp(n.args[0], ast.Pow(), n.args[1]), n)
                    if ("a negative power", *place(out)) in hints:
                        out.left = this.at(ast.Call(ast.Name("float", ast.Load()), [out.left], []), n)
                    return out
                if ("a template known at run time", *place(n)) in hints:
                    if None in kw or any(isinstance(x, ast.Starred) for x in n.args):
                        args = None
                        if n.args:
                            args = expr("[(str(i_), x_) for i_, x_ in enumerate(XS)]", n, XS=ast.List(n.args, ast.Load()))
                        for k in n.keywords:
                            new = expr("list(X.items())", n, X=k.value) if k.arg is None else ast.List([this.at(ast.Tuple([ast.Constant(k.arg), k.value], ast.Load()), n)], ast.Load())
                            args = this.at(ast.BinOp(args, ast.Add(), new), n) if args else new
                        return this.call(TEMPLATE.strip(), n, [n.func.value, args])
                    args = ast.List([this.at(ast.Tuple([ast.Constant(k), v], ast.Load()), n) for k, v in [*((str(i), x) for i, x in enumerate(n.args)), *kw.items()]], ast.Load())
                    return this.call(TEMPLATE.strip(), n, [n.func.value, args])
                for h in hints:
                    if h[1:] == place(n) and h[0].startswith("method:") and isinstance(n.func, ast.Attribute) and not any(x[0] == "a method of several types" and x[1:4] == place(n)[:3] for x in hints):
                        out = this.call(METHODS[h[0][7:]].strip(), n, [n.func.value, *n.args])
                        out.keywords, out.method_of = n.keywords, h[0][7:].split(".")[0]
                        return out
                return n

            def visit_Attribute(self, n):
                self.generic_visit(n)
                if d.full(n) == "math.tau":
                    return expr("6.283185307179586", n)
                return n
        Do().visit(self.module)

    def call(self, text, n, args, **parts):
        """A call of a new function with this text."""
        f = self.d.fresh(text.split("(")[0][4:])
        if "math." in text and self.d.mods.get("math") != "math":
            text = text.replace("math.", "math_lib_.")
            if "math_lib_" not in self.d.mods:
                self.d.mods["math_lib_"] = "math"
                self.new.insert(0, self.at(ast.Import([ast.alias("math", "math_lib_")]), n))
        new = self.stmts(text, n, **parts)[0]
        new.name = f
        self.new.append(new)
        return self.at(ast.Call(ast.Name(f, ast.Load()), list(args), []), n)

    # ----- functions in functions in functions -----
    def outer_names(self, module):
        """A function that uses a variable from two levels up finds a copy one level up, if the variable is set once."""
        scopes = (ast.FunctionDef, ast.Lambda)

        def own(f):
            """The nodes of f outside the functions in it."""
            todo = list(f.body) if isinstance(f.body, list) else [f.body]
            while todo:
                n = todo.pop()
                yield n
                if not isinstance(n, (*scopes, ast.ClassDef)):
                    todo += ast.iter_child_nodes(n)

        def bound(f):
            a = f.args
            names = {x.arg for x in a.posonlyargs + a.args + a.kwonlyargs + [y for y in (a.vararg, a.kwarg) if y]}
            return names | {n.id for n in own(f) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.name for n in own(f) if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.ExceptHandler))}

        def visit(f):
            inner = [n for n in own(f) if isinstance(n, ast.FunctionDef)]
            stores = [n.id for n in ast.walk(f) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)] + [x for n in ast.walk(f) if isinstance(n, ast.Nonlocal) for x in n.names]
            params = {x.arg for x in ast.walk(f.args) if isinstance(x, ast.arg)}
            top = {}
            for i, s in enumerate(f.body):
                if isinstance(s, ast.Assign):
                    for n in ast.walk(s):
                        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                            top[n.id] = i
            for g in inner:
                at_ = f.body.index(g) if g in f.body else -1
                mine = bound(g)
                fixed = {v for v in params if v not in stores} | {v for v, i in top.items() if stores.count(v) == 1 and v not in params and i < at_}
                deep = [n for k in own(g) if isinstance(k, scopes) for n in ast.walk(k)]
                hidden = {x.arg for n in deep if isinstance(n, ast.arguments) for x in ast.walk(n) if isinstance(x, ast.arg)} | {n.id for n in deep if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
                need = sorted({n.id for n in deep if isinstance(n, ast.Name)} & fixed - mine - hidden)
                for v in need:
                    new = self.d.fresh(v)
                    for n in deep:
                        if isinstance(n, ast.Name) and n.id == v:
                            n.id = new
                    g.body.insert(0, self.at(ast.Assign([ast.Name(new, ast.Store())], ast.Name(v, ast.Load())), g.body[0]))
                visit(g)
        for f in [n for s in module.body for n in ([s] if isinstance(s, ast.FunctionDef) else s.body if isinstance(s, ast.ClassDef) else [])]:
            if isinstance(f, ast.FunctionDef):
                visit(f)

    # ----- default values -----
    def defaults(self):
        """A default value is computed once, when the function is made."""
        def plain(x):
            if isinstance(x, (ast.Tuple, ast.UnaryOp, ast.BinOp)):
                return all(plain(y) for y in ast.iter_child_nodes(x) if isinstance(y, ast.expr))
            if isinstance(x, ast.Attribute):
                while isinstance(x, ast.Attribute):
                    x = x.value
                return isinstance(x, ast.Name) and (x.id in classes or "$" in x.id)
            return x is None or isinstance(x, (ast.Constant, ast.Name, ast.Lambda))
        classes = {c.name for c in self.module.body if isinstance(c, ast.ClassDef)}
        body = []
        for s in self.module.body:
            for f in [s] if isinstance(s, ast.FunctionDef) else s.body if isinstance(s, ast.ClassDef) else []:
                if not isinstance(f, ast.FunctionDef):
                    continue
                own = {t.id for x in s.body if isinstance(x, ast.Assign) for t in x.targets if isinstance(t, ast.Name)} if f is not s else set()
                for ds in (f.args.defaults, f.args.kw_defaults):
                    for i, d in enumerate(ds):
                        if plain(d) or own & {n.id for n in ast.walk(d) if isinstance(n, ast.Name)}:
                            continue
                        name = self.d.fresh("default")
                        body.append(self.at(ast.Assign([ast.Name(name, ast.Store())], d), d))
                        ds[i] = self.at(ast.Name(name, ast.Load()), d)
            body.append(s)
        self.module.body = body

    # ----- lambdas -----
    def nested(self):
        """lambda p, q: lambda x: p(x) and q(x) becomes a function that returns a function."""
        for box in ast.walk(self.module):
            for field in ("body", "orelse", "finalbody"):
                body = getattr(box, field, None)
                if not isinstance(body, list) or isinstance(box, ast.ClassDef):
                    continue
                out = []
                for s in body:
                    if isinstance(s, (ast.FunctionDef, ast.ClassDef)):
                        out.append(s)
                        continue
                    own = [n for f, v in ast.iter_fields(s) if f not in ("body", "orelse", "finalbody", "handlers", "cases") for x in (v if isinstance(v, list) else [v]) if isinstance(x, ast.AST) for n in ast.walk(x)]
                    bound = {n.id for c in own if isinstance(c, ast.comprehension) for n in ast.walk(c.target) if isinstance(n, ast.Name)} | {n.target.id for n in own if isinstance(n, ast.NamedExpr)}
                    inner = {id(m) for n in own if isinstance(n, ast.Lambda) for m in ast.walk(n.body)}
                    for n in own:
                        if isinstance(n, ast.Lambda) and id(n) not in inner and (n.args.args or n.args.kwonlyargs or n.args.vararg) and any(isinstance(m, ast.Lambda) for m in ast.walk(n.body)) and not bound & {m.id for m in ast.walk(n) if isinstance(m, ast.Name)}:
                            f = self.stmts("def nested(): return 0", n)[0]
                            f.name, f.args, f.body[0].value = self.d.fresh("nested"), n.args, n.body
                            out.append(f)
                            n.__class__, n.id, n.ctx = ast.Name, f.name, ast.Load()
                            del n.args, n.body
                    out.append(s)
                body[:] = out

    def lambdas(self):
        """lambda x, i=i: ... keeps the value that i has now; a function that returns the lambda does the same."""
        this = self

        class Do(ast.NodeTransformer):
            def visit_Call(self, n):
                if isinstance(n.func, ast.Lambda):
                    n.func = this.immediate(n) or n.func
                    if not isinstance(n.func, ast.Lambda):
                        return self.visit(n.func)
                self.generic_visit(n)
                return n

            def visit_Lambda(self, n):
                self.generic_visit(n)
                a = n.args
                if not a.defaults and not a.kwonlyargs or a.vararg or a.kwarg or any(x is None for x in a.kw_defaults):
                    return n
                if not a.kwonlyargs and all(isinstance(x, ast.Constant) for x in a.defaults):
                    n.optional, n.rest, a.defaults = a.defaults, False, []  # arguments that callers may leave out
                    return n
                n.held = True
                k = len(a.args) - len(a.defaults)
                held = [*a.args[k:], *a.kwonlyargs]
                values = [*a.defaults, *a.kw_defaults]
                a.args, a.defaults, a.kwonlyargs, a.kw_defaults = a.args[:k], [], [], []
                f = this.stmts(f"def bind({', '.join(x.arg for x in held)}): return 0", n)[0]
                f.name = this.d.fresh("bind")
                f.body[0].value = n
                this.new.append(f)
                return this.at(ast.Call(ast.Name(f.name, ast.Load()), values, []), n)
        Do().visit(self.module)
        self.module.body[:0] = self.new  # these are ordinary functions of the program for the later stages

    def immediate(self, n):
        """(lambda a, b=2: ...)(1) is a call of a function."""
        a = n.func.args
        if not (a.defaults or a.vararg or a.kwarg or a.kwonlyargs or n.keywords):
            return None
        inside = {x.arg for x in ast.walk(a) if isinstance(x, ast.arg)}
        free = {x.id for x in ast.walk(n.func) if isinstance(x, ast.Name)} - inside - set(dir(builtins))
        if free:
            return None
        f = self.stmts("def immediate(): return 0", n)[0]
        f.name, f.args, f.body[0].value = self.d.fresh("immediate"), a, n.func.body
        self.new.append(f)
        return self.at(ast.Call(ast.Name(f.name, ast.Load()), n.args, n.keywords), n)
