"""Source rewrites for inheritance, exceptions with fields, *args and simple decorators.

Every class gets its own copy of the methods it inherits, so later stages see unrelated classes. A value that may
belong to several of them has one case per class. An exception with fields becomes a plain exception plus a data object.
"""
import ast
import collections
import builtins
import copy

from types_ import Refused

DROP = {"abc.ABC", "ABC", "object", "typing.Protocol", "Protocol", "typing.Generic", "Generic"}
ERRORS = {n for n in dir(builtins) if isinstance(getattr(builtins, n), type) and issubclass(getattr(builtins, n), BaseException)}


def at(new, old):
    for x in ast.walk(new):
        if "lineno" in x._attributes and not hasattr(x, "lineno"):
            x.lineno, x.col_offset = old.lineno, old.col_offset
    return new


def stmts(text, old, **subs):
    """Parse statements, placing them at old and replacing some names by syntax trees."""
    class Put(ast.NodeTransformer):
        def visit_Name(self, n):
            return copy.deepcopy(subs[n.id]) if n.id in subs else n
    m = ast.parse(text.replace("$", "_dollar_"))
    for x in ast.walk(m):
        for f in ("id", "name", "arg", "attr"):
            if isinstance(getattr(x, f, None), str):
                setattr(x, f, getattr(x, f).replace("_dollar_", "$"))
        if hasattr(x, "lineno"):
            x.lineno, x.col_offset = old.lineno, old.col_offset
    return Put().visit(m).body


def is_super(n):
    return isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "super"


def me(f):
    """The name of self in a method; a static method has none."""
    a = f.args.posonlyargs + f.args.args
    return a[0].arg if a and not any(isinstance(d, ast.Name) and d.id == "staticmethod" for d in f.decorator_list) else None


class Classes:
    def __init__(self, d):
        self.d, self.module = d, d.module
        from rewrites import Rewrites
        Rewrites(d).run()
        self.order = [s for s in self.module.body if isinstance(s, ast.ClassDef)]
        self.by, self.subs, self.kinds, self.errors = {}, {}, set(), {}
        self.last = {}  # exception with fields -> the class whose variable keeps the newest one

    def run(self):
        generic, done = set(), []
        self.module.body = [s for s in self.module.body if not (isinstance(s, ast.Assign) and isinstance(s.value, ast.Call) and self.d.full(s.value.func) in ("typing.TypeVar", "typing.NewType"))]
        for c in self.order:
            keep = []
            for b in c.bases:
                x = b.value if isinstance(b, ast.Subscript) else b
                if (self.d.full(x) or ast.unparse(x)) in DROP:
                    if isinstance(b, ast.Subscript):
                        generic.add(c.name)
                elif isinstance(b, ast.Subscript) and isinstance(x, ast.Name) and x.id in self.by:
                    generic.add(c.name)
                    keep.append(x)
                else:
                    keep.append(b)
            c.bases = keep
            c.keywords = [k for k in c.keywords if not (k.arg == "metaclass" and ast.unparse(k.value).endswith("ABCMeta"))]
            c.body = [s for s in c.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))] or [at(ast.Pass(), c)]
            self.by[c.name] = c
            self.subs[c.name] = [c.name]
            b = c.bases[0] if c.bases else None
            if isinstance(b, ast.Name) and (b.id in ERRORS or b.id in self.kinds):
                self.kinds.add(c.name)
                self.error(c, b.id)
                continue
            users = [x.id for x in c.bases if isinstance(x, ast.Name) and x.id in self.by]
            if not users:
                self.ordering(c)
                done.append(c)
                continue
            if len(c.bases) > 1:
                raise Refused(c.lineno, "a class with several base classes is not supported yet")
            self.inherit(c, self.by[users[0]])
            self.ordering(c)
            done.append(c)
        # Only now, since a subclass copies methods in which type(self) must still name the subclass.
        for c in done:
            self.names(c)
        self.module.body = [x for s in self.module.body for x in (s if isinstance(s, list) else [s])]
        if generic:
            class Plain(ast.NodeTransformer):
                def visit_Subscript(self, n):
                    self.generic_visit(n)
                    return n.value if isinstance(n.value, ast.Name) and n.value.id in generic else n
            Plain().visit(self.module)
        for c in self.order:
            c.body = [s for s in c.body if not (isinstance(s, ast.FunctionDef) and any(ast.unparse(x).split(".")[-1] == "abstractmethod" for x in s.decorator_list))] or [at(ast.Pass(), c)]
        self.sites()
        self.varargs()
        self.decorators()

    # ----- inheritance -----
    def inherit(self, c, b):
        for p in list(self.subs):
            if b.name in self.subs[p]:
                self.subs[p].append(c.name)
        own = {s.name for s in c.body if isinstance(s, ast.FunctionDef)}
        mine = {t.id for s in c.body for t in (s.targets if isinstance(s, ast.Assign) else [s.target] if isinstance(s, ast.AnnAssign) else []) if isinstance(t, ast.Name)}
        used = set()
        methods = {s.name: s for s in b.body if isinstance(s, ast.FunctionDef)}
        for m in c.body:
            if not isinstance(m, ast.FunctionDef):
                continue
            this = me(m)

            class Up(ast.NodeTransformer):
                def visit_Attribute(self, n):
                    self.generic_visit(n)
                    direct = isinstance(n.value, ast.Name) and n.value.id == b.name and n.attr in methods and not methods[n.attr].decorator_list and False
                    if not is_super(n.value) and not direct:
                        return n
                    if n.attr not in methods:
                        if n.attr == "__init__" and not any("dataclass" in ast.unparse(x) for x in b.decorator_list):
                            return n
                        raise Refused(n.lineno, f"super().{n.attr} is not supported here yet")
                    used.add(n.attr)
                    return at(ast.Attribute(at(ast.Name(this, ast.Load()), n), f"{n.attr}${b.name}", n.ctx), n)
            Up().visit(m)

            class Gone(ast.NodeTransformer):
                def visit_Expr(self, n):
                    return at(ast.Pass(), n) if isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute) and is_super(n.value.func.value) else n
            Gone().visit(m)
        fields, rest = [], []
        for s in b.body:
            if isinstance(s, ast.FunctionDef):
                if s.name in used:
                    f = copy.deepcopy(s)
                    f.name = f"{s.name}${b.name}"
                    f.decorator_list = [x for x in f.decorator_list if ast.unparse(x).split(".")[-1] != "abstractmethod"]
                    rest.append(f)
                if s.name not in own:
                    rest.append(copy.deepcopy(s))
            elif isinstance(s, ast.AnnAssign) and s.target.id not in mine:
                fields.append(copy.deepcopy(s))
            elif isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and s.targets[0].id not in mine:
                n = s.targets[0].id
                if n == "__slots__":
                    continue
                fields += stmts(f"{n} = {b.name}.{n}", s)
        c.bases = []
        if not c.decorator_list and "__init__" not in own and not any(isinstance(s, ast.AnnAssign) for s in c.body):
            c.decorator_list = [copy.deepcopy(x) for x in b.decorator_list if "dataclass" in ast.unparse(x)]
        c.body = fields + c.body + rest

    def finish(self, c):
        self.ordering(c)
        self.names(c)

    def names(self, c):
        """type(self) names the class of each copy; drop NotImplemented, which only reports an unsupported operand."""
        for m in c.body:
            if not isinstance(m, ast.FunctionDef):
                continue
            this, eq = me(m), m.name == "__eq__"

            class Fix(ast.NodeTransformer):
                def visit_Attribute(self, n):
                    self.generic_visit(n)
                    if n.attr == "__name__" and isinstance(n.value, ast.Name) and n.value.id == c.name:
                        return at(ast.Constant(c.name), n)
                    if n.attr == "__class__" and isinstance(n.value, ast.Name) and n.value.id == this:
                        return at(ast.Name(c.name, ast.Load()), n)
                    return n

                def visit_Call(self, n):
                    self.generic_visit(n)
                    if isinstance(n.func, ast.Name) and n.func.id == "type" and len(n.args) == 1 and isinstance(n.args[0], ast.Name) and n.args[0].id == this:
                        return at(ast.Name(c.name, ast.Load()), n)
                    return n

                def visit_Return(self, n):
                    self.generic_visit(n)
                    if isinstance(n.value, ast.Name) and n.value.id == "NotImplemented":
                        return stmts("return False" if eq else "raise TypeError('unsupported operand type(s)')", n)[0]
                    if m.name == "__hash__" and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name) and n.value.func.id == "hash":
                        return at(ast.Return(n.value.args[0]), n)
                    if m.name == "__iter__" and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name) and n.value.func.id == "iter":
                        return [*stmts("for item_ in xs: yield item_", n, xs=n.value.args[0]), at(ast.Return(None), n)]
                    return n
            Fix().visit(m)

    def ordering(self, c):
        """The methods that total_ordering adds."""
        if any(ast.unparse(x).split(".")[-1] == "total_ordering" for x in c.decorator_list):
            c.decorator_list = [x for x in c.decorator_list if ast.unparse(x).split(".")[-1] != "total_ordering"]
            have = {s.name for s in c.body if isinstance(s, ast.FunctionDef)}
            root = next((r for r in ("__lt__", "__gt__", "__le__", "__ge__") if r in have), None)
            if root is None or "__eq__" not in have:
                raise Refused(c.lineno, "total_ordering needs __eq__ and one ordering method")
            r = {"__lt__": "a < b", "__gt__": "a > b", "__le__": "a <= b", "__ge__": "a >= b"}
            how = {"__lt__": {"__gt__": "not (R) and a != b", "__le__": "(R) or a == b", "__ge__": "not (R)"}, "__gt__": {"__lt__": "not (R) and a != b", "__ge__": "(R) or a == b", "__le__": "not (R)"},
                   "__le__": {"__ge__": "not (R) or a == b", "__lt__": "(R) and a != b", "__gt__": "not (R)"}, "__ge__": {"__le__": "not (R) or a == b", "__gt__": "(R) and a != b", "__lt__": "not (R)"}}[root]
            c.body += [f for n, text in how.items() if n not in have for f in stmts(f"def {n}(a, b):\n return {text.replace('R', r[root])}", c)]

    # ----- exceptions with fields -----
    def error(self, c, base):
        up = self.errors.get(base)
        plain = all(isinstance(s, ast.Pass) for s in c.body)
        # Class attributes are constants that the messages use.
        shared = {s.targets[0].id: s.value for s in c.body if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Constant)}
        c.body = [s for s in c.body if not (isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and s.targets[0].id in shared)] or [at(ast.Pass(), c)]
        if not up and plain:
            return
        if up and plain:
            self.errors[c.name] = up
            return
        if up:
            own = {s.name for s in c.body if isinstance(s, ast.FunctionDef)}
            if any(isinstance(n, ast.Call) and is_super(n) for s in c.body for n in ast.walk(s)):
                raise Refused(c.lineno, "extending an exception that has fields is not supported yet")
            src = self.sources[up]
            shared = {**src[1], **shared}
            c.body = [s for s in c.body if not isinstance(s, ast.Pass)] + [copy.deepcopy(s) for s in src[0] if s.name not in own]
        self.sources = getattr(self, "sources", {})
        self.sources[c.name] = [copy.deepcopy(s) for s in c.body if isinstance(s, ast.FunctionDef)], shared
        self.errors[c.name] = c.name
        self.last[c.name] = self.last.get(up, up) if up else c.name

        class Const(ast.NodeTransformer):
            def visit_Attribute(self, n):
                self.generic_visit(n)
                return at(copy.deepcopy(shared[n.attr]), n) if isinstance(n.value, ast.Name) and n.value.id == "self" and n.attr in shared and isinstance(n.ctx, ast.Load) else n
        for s in c.body:
            Const().visit(s)
        init = next((s for s in c.body if isinstance(s, ast.FunctionDef) and s.name == "__init__"), None)
        text = next((s for s in c.body if isinstance(s, ast.FunctionDef) and s.name == "__str__"), None)
        if any(not (isinstance(s, ast.Pass) or isinstance(s, ast.FunctionDef)) for s in c.body) or init is None or init.args.vararg:
            raise Refused(c.lineno, "this exception class is not supported yet")
        found = []

        class Up(ast.NodeTransformer):
            def visit_Expr(self, n):
                v = n.value
                if isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr == "__init__" and is_super(v.func.value):
                    if len(v.args) > 1 and not v.keywords and not any(isinstance(x, ast.Starred) for x in v.args):
                        found.append(n)
                        return stmts(f"{me(init)}.message_ = repr(m)", n, m=at(ast.Tuple(v.args, ast.Load()), n))[0]
                    if v.keywords or v.args and isinstance(v.args[0], ast.Starred):
                        raise Refused(n.lineno, "this exception message is not supported yet")
                    found.append(n)
                    return stmts(f"{me(init)}.message_ = str(m)", n, m=v.args[0] if v.args else at(ast.Constant(""), n))[0]
                return n
        Up().visit(init)
        if not found:
            if len(init.args.args) != 2:
                raise Refused(c.lineno, "this exception never calls super().__init__")
            init.body += stmts(f"{me(init)}.message_ = str({init.args.args[1].arg})", init)
        data = copy.copy(c)
        data.name, data.bases, data.body = c.name + "$data", [], list(c.body)
        if text:
            data.body.remove(text)
            text.name = "text_"
            data.body.append(text)
        c.body = [at(ast.Pass(), c)]
        self.finish(data)
        i = self.module.body.index(c)
        self.module.body[i] = [c, data, *(stmts(f"{c.name}$last = None", c) if self.last[c.name] == c.name else [])]
        data.has_text = text is not None
        self.order.append(data)
        self.by[c.name].data = data

    def sites(self):
        """Raise and catch sites of exceptions with fields."""
        if not self.errors:
            return
        outer = self
        n_ = [0]

        class Sites(ast.NodeTransformer):
            def visit_FunctionDef(self, f):
                self.generic_visit(f)
                used = {x.id for x in ast.walk(f) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store) and x.id.endswith("$last")}
                if used:
                    f.body.insert(0, at(ast.Global(sorted(used)), f))
                return f

            def visit_Raise(self, r):
                x = r.exc.func if isinstance(r.exc, ast.Call) else r.exc
                if not isinstance(x, ast.Name) or x.id not in outer.errors:
                    return r
                root = outer.errors[x.id]
                last = outer.last[root] + "$last"
                call = r.exc if isinstance(r.exc, ast.Call) else at(ast.Call(x, [], []), r)
                make = at(ast.Call(at(ast.Name(root + "$data", ast.Load()), r), call.args, call.keywords), r)
                n_[0] += 1
                t = f"raised${n_[0]}"
                new = at(ast.Assign([ast.Name(t, ast.Store())], make), r)
                keep = at(ast.Assign([ast.Name(last, ast.Store())], ast.Name(t, ast.Load())), r)
                msg = "t.text_()" if outer.by[root].data.has_text else "t.message_"
                r.exc = at(ast.Call(x, [stmts(msg, r, t=at(ast.Name(t, ast.Load()), r))[0].value], []), r)
                r.cause = None
                return [new, keep, r]

            def visit_ExceptHandler(self, h):
                self.generic_visit(h)
                ts = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
                roots = {outer.last[outer.errors[t.id]] if isinstance(t, ast.Name) and t.id in outer.errors else None for t in ts}
                if len(roots) != 1 or None in roots:
                    return h
                last = roots.pop() + "$last"
                n_[0] += 1
                d = f"caught${n_[0]}"

                class Use(ast.NodeTransformer):
                    hit = False

                    def visit_Attribute(self, n):
                        self.generic_visit(n)
                        if h.name and isinstance(n.value, ast.Name) and n.value.id == h.name and n.attr != "args":
                            Use.hit = True
                            n.value = at(ast.Name(d, ast.Load()), n)
                        return n

                    def visit_Raise(self, r):
                        self.generic_visit(r)
                        if r.exc is None:
                            Use.hit = True
                            return [at(ast.Assign([ast.Name(last, ast.Store())], ast.Name(d, ast.Load())), r), r]
                        return r
                body = [x for s in h.body for x in (lambda q: q if isinstance(q, list) else [q])(Use().visit(s))]
                h.body = ([at(ast.Assign([ast.Name(d, ast.Store())], ast.Name(last, ast.Load())), h)] if Use.hit else []) + body
                return h
        Sites().visit(self.module)

    # ----- *args -----
    def varargs(self):
        up = {id(c): n for n in ast.walk(self.module) for c in ast.iter_child_nodes(n)}
        owner = {id(m): c for c in self.order for m in c.body}
        funs = [f for f in ast.walk(self.module) if isinstance(f, ast.FunctionDef) and f.args.vararg and not f.args.kwarg]
        for f in funs:
            c = owner.get(id(f))
            a = f.args
            fixed = len(a.posonlyargs + a.args) - (1 if c is not None and not any(ast.unparse(x) == "staticmethod" for x in f.decorator_list) else 0)
            same = [g for g in ast.walk(self.module) if isinstance(g, ast.FunctionDef) and g.name == f.name]
            if f.decorator_list and c is None:
                continue
            calls = []
            for n in ast.walk(self.module):
                hit = isinstance(n, ast.Attribute) and n.attr == f.name if c is not None else isinstance(n, ast.Name) and n.id == f.name
                if hit:
                    p = up.get(id(n))
                    if not (isinstance(p, ast.Call) and p.func is n):
                        calls = None
                        break
                    calls.append(p)
            if c is not None and any(hasattr(k, f.name) for k in (list, dict, set, str, collections.deque)):
                # The same name on a list or dictionary has nothing to do with this method.
                mine = {id(n) for n in ast.walk(c)}
                calls = [n for n in ast.walk(self.module) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == f.name and isinstance(n.func.value, ast.Name) and (n.func.value.id != "self" or id(n) in mine)]
            if f.name == "__init__":
                calls = [n for n in ast.walk(self.module) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == c.name]
            if calls is None or len(same) > 1:
                continue
            for call in calls:
                stars = [i for i, x in enumerate(call.args) if isinstance(x, ast.Starred)]
                if stars and stars[0] < fixed:
                    raise Refused(call.lineno, "this * argument is not supported yet")
                rest, call.args = call.args[fixed:], call.args[:fixed]
                v = at(ast.Tuple(rest, ast.Load()), call)
                if len(rest) == 1 and isinstance(rest[0], ast.Starred):
                    v = at(ast.Call(ast.Name("tuple", ast.Load()), [rest[0].value], []), call)
                call.keywords.append(at(ast.keyword(a.vararg.arg, v), call))
            a.kwonlyargs.insert(0, a.vararg)
            a.kw_defaults.insert(0, None)
            a.vararg = None

    # ----- decorators written in the program -----
    def decorators(self):
        """Apply a simple decorator at compile time: its body is copied for the function it decorates."""
        funs = {f.name: f for f in self.module.body if isinstance(f, ast.FunctionDef)}
        body, self.applied = [], set()
        for s in self.module.body:
            if not isinstance(s, ast.FunctionDef) or not s.decorator_list or not all((x.func if isinstance(x, ast.Call) else x).__class__ is ast.Name and (x.func if isinstance(x, ast.Call) else x).id in funs for x in s.decorator_list):
                body.append(s)
                continue
            out = [s]
            for x in reversed(s.decorator_list):
                self.applied.add((x.func if isinstance(x, ast.Call) else x).id)
                out = self.decorate(funs[(x.func if isinstance(x, ast.Call) else x).id], x, out, s)
            s.decorator_list = []
            body += out
        # A decorator that is only used as one has been copied and is no longer needed.
        used = {x.id for s in body if not isinstance(s, ast.FunctionDef) or s.name not in self.applied for x in ast.walk(s) if isinstance(x, ast.Name)}
        self.module.body = [s for s in body if not (isinstance(s, ast.FunctionDef) and s.name in self.applied and s.name not in used)]

    def decorate(self, d, x, out, f):
        d = copy.deepcopy(d)
        lift = []
        self.d.n += 1
        tag = f"${self.d.n}"
        if isinstance(x, ast.Call):
            inner = [s for s in d.body if isinstance(s, ast.FunctionDef)]
            if len(inner) != 1 or x.keywords or len(x.args) != len(d.args.args) or not (isinstance(d.body[-1], ast.Return) and ast.unparse(d.body[-1].value) == inner[0].name):
                raise Refused(x.lineno, "this decorator is not supported yet")
            lift = [at(ast.Assign([ast.Name(p.arg, ast.Store())], v), x) for p, v in zip(d.args.args, x.args)] + [s for s in d.body[:-1] if s is not inner[0]]
            d = inner[0]
        inner = [s for s in d.body if isinstance(s, ast.FunctionDef)]
        if len(d.args.args) != 1 or len(inner) > 1 or not isinstance(d.body[-1], ast.Return) or not isinstance(d.body[-1].value, ast.Name) or any(isinstance(n, (ast.Return, ast.Nonlocal)) for s in d.body[:-1] if s not in inner for n in ast.walk(s)):
            raise Refused(x.lineno, "this decorator is not supported yet")
        p = d.args.args[0].arg
        if d.body[-1].value.id != (inner[0].name if inner else p):
            raise Refused(x.lineno, "this decorator is not supported yet")
        lift += [s for s in d.body[:-1] if s not in inner]
        names = {n.id for s in lift for n in ast.walk(s) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        target = next(s for s in out if isinstance(s, ast.FunctionDef) and s.name == f.name)
        ps = [a.arg for a in f.args.posonlyargs + f.args.args + f.args.kwonlyargs]
        raw = f.name
        new = []
        if inner:
            g = inner[0]
            raw = f"{f.name}$raw{self.d.n}"
            va, kw = g.args.vararg, g.args.kwarg
            if (va or kw) and (g.args.args or f.args.vararg or f.args.kwarg):
                raise Refused(x.lineno, "this decorator is not supported yet")

            class Args(ast.NodeTransformer):
                def visit_Call(self, n):
                    n.args = [y for q in n.args for y in ([at(ast.Name(v, ast.Load()), n) for v in ps] if va and isinstance(q, ast.Starred) and ast.unparse(q.value) == va.arg else [q])]
                    n.keywords = [q for q in n.keywords if not (kw and q.arg is None and ast.unparse(q.value) == kw.arg)]
                    self.generic_visit(n)
                    return n

                def visit_Name(self, n):
                    if va and n.id == va.arg:
                        return at(ast.Tuple([ast.Name(v, ast.Load()) for v in ps], ast.Load()), n)
                    if kw and n.id == kw.arg:
                        raise Refused(n.lineno, "this use of **kwargs is not supported yet")
                    return n

                def visit_Attribute(self, n):
                    if n.attr == "__name__" and isinstance(n.value, ast.Name) and n.value.id == p:
                        return at(ast.Constant(f.name), n)
                    self.generic_visit(n)
                    return n
            clash = {n.id for n in ast.walk(g) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} & set(ps)
            if clash:
                raise Refused(x.lineno, "this decorator is not supported yet")
            g.body = [Args().visit(s) for s in g.body]
            if va or kw:
                g.args = copy.deepcopy(f.args)
            changed = {v for n in ast.walk(g) if isinstance(n, ast.Nonlocal) for v in n.names}
            g.body = [s for s in g.body if not isinstance(s, ast.Nonlocal)]
            if changed:
                g.body.insert(0, at(ast.Global(sorted(changed)), g))
            g.name, g.decorator_list = f.name, []
            target.name = raw
            new = [g]
        for s in lift + new:
            for n in ast.walk(s):
                if isinstance(n, ast.Name):
                    n.id = raw if n.id == p else n.id + tag if n.id in names else n.id
                elif isinstance(n, ast.Attribute) and n.attr == "__name__" and isinstance(n.value, ast.Name) and n.value.id in (p, raw):
                    n.__class__, n.value, n.kind = ast.Constant, f.name, None
                    n._fields = ast.Constant._fields
                elif isinstance(n, ast.Global):
                    n.names = [v + tag if v in names else v for v in n.names]
        return out + lift + new
