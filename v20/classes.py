"""Source rewrites for inheritance, *args and simple decorators.

Every class gets its own copy of the methods it inherits, so later stages see unrelated classes. A value that may
belong to several of them has one case per class.
"""
import ast
import collections
import builtins
import copy

import types_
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


def only_star(g, name):
    """Whether g uses its *name other than as the last argument of a call."""
    ok = {id(n.args[-1].value) for n in ast.walk(g) if isinstance(n, ast.Call) and n.args and isinstance(n.args[-1], ast.Starred)}
    return any(isinstance(n, ast.Name) and n.id == name and id(n) not in ok for n in ast.walk(g))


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
        self.by, self.subs, self.kinds, self.errs = {}, {k: [k, *v] for k, v in getattr(d.module, "plain_classes", {}).items() if v}, set(), []

    def run(self):
        generic, done = set(), []
        self.done = done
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
            c.abc = getattr(c, "abc", False) or any((self.d.full(b) or "").split(".")[-1] == "ABC" for b in c.bases) or any(ast.unparse(k.value).endswith("ABCMeta") for k in c.keywords) or any(getattr(self.by.get(ast.unparse(b)), "abc", False) for b in keep)
            c.bases = keep
            c.keywords = [k for k in c.keywords if not (k.arg == "metaclass" and ast.unparse(k.value).endswith("ABCMeta"))]
            c.body = [s for s in c.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))] or [at(ast.Pass(), c)]
            for i, s in enumerate(c.body):
                m = next((m for m in c.body[:i] if isinstance(m, ast.FunctionDef) and isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Name) and s.value.id == m.name), None)
                if m is not None:
                    c.body[i] = copy.deepcopy(m)
                    c.body[i].name = s.targets[0].id
            self.by[c.name] = c
            self.subs[c.name] = [c.name]
            for p in getattr(c, "line", ()):
                self.subs[p].append(c.name)
            b = c.bases[0] if c.bases else None
            if isinstance(b, ast.Name) and (b.id in ERRORS or b.id in self.kinds):
                self.kinds.add(c.name)
                self.errs.append(c)
                continue
            users = [x.id for x in c.bases if isinstance(x, ast.Name) and x.id in self.by]
            if not users:
                for m in ast.walk(c):
                    for i, x in enumerate(getattr(m, "body", ()) if isinstance(getattr(m, "body", None), list) else ()):
                        if isinstance(x, ast.Expr) and isinstance(x.value, ast.Call) and not x.value.args and not x.value.keywords and isinstance(x.value.func, ast.Attribute) and x.value.func.attr == "__init__" and is_super(x.value.func.value):
                            m.body[i] = at(ast.Pass(), x)  # what object does
                self.ordering(c)
                done.append(c)
                continue
            if len(users) < len(c.bases):
                raise Refused(c.lineno, f"a class based on {' and '.join(map(ast.unparse, c.bases))} is not supported yet")
            # A base that another base already extends adds nothing.
            users = [u for i, u in enumerate(users) if not any(v in self.subs[u] for v in users[:i])]
            for u in users:
                self.inherit(c, self.by[u], u == users[-1])
            self.ordering(c)
            done.append(c)
        from errors import Errors
        Errors(self).run()
        # Only now, since a subclass copies methods in which type(self) must still name the subclass.
        for c in done:
            self.names(c)
        self.module.body = [x for s in self.module.body for x in (s if isinstance(s, list) else [s])]
        called = {n.func.id for n in ast.walk(self.module) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        for c in done:
            left = sorted(m.name for m in c.body if isinstance(m, ast.FunctionDef) and any(ast.unparse(x).split(".")[-1] == "abstractmethod" for x in m.decorator_list))
            if left and c.name in called and getattr(c, "abc", False):
                text = f"Can't instantiate abstract class {c.name} without an implementation for abstract method{'s' if len(left) > 1 else ''} {', '.join(map(repr, left))}"
                c.body = [m for m in c.body if getattr(m, "name", None) not in ("__init__", "__post_init__")] + stmts(f"def __init__(self, *args, **options): raise TypeError({text!r})", c)
        if generic:
            class Plain(ast.NodeTransformer):
                def visit_Subscript(self, n):
                    self.generic_visit(n)
                    return n.value if isinstance(n.value, ast.Name) and n.value.id in generic else n
            Plain().visit(self.module)
        for c in self.order:
            c.body = [s for s in c.body if not (isinstance(s, ast.FunctionDef) and any(ast.unparse(x).split(".")[-1] == "abstractmethod" for x in s.decorator_list))] or [at(ast.Pass(), c)]
        self.decorators()
        from idioms import signatures
        signatures(self)
        self.d.extras.outer_names(self.module)

    # ----- inheritance -----
    def inherit(self, c, b, last=True):
        c.late = [*getattr(c, "late", []), *getattr(b, "late", [])]
        c.family = getattr(c, "family", {c.name}) | getattr(b, "family", {b.name}) | set(getattr(c, "line", ()))
        for p in list(self.subs):
            if b.name in self.subs[p] and c.name not in self.subs[p]:
                self.subs[p].append(c.name)
        for s in c.body:
            # __rmul__ = __mul__
            if isinstance(s, ast.Assign) and isinstance(s.value, ast.Name) and any(isinstance(m, ast.FunctionDef) and m.name == s.value.id for m in b.body):
                f = copy.deepcopy(next(m for m in b.body if isinstance(m, ast.FunctionDef) and m.name == s.value.id))
                f.name = s.targets[0].id
                c.body[c.body.index(s)] = f
        own = {s.name for s in c.body if isinstance(s, ast.FunctionDef)}
        own |= {t.id for s in c.body if isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value for t in (s.targets if isinstance(s, ast.Assign) else [s.target]) if isinstance(t, ast.Name)}
        mine = own | {t.id for s in c.body for t in (s.targets if isinstance(s, ast.Assign) else [s.target] if isinstance(s, ast.AnnAssign) else []) if isinstance(t, ast.Name)}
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
                    if n.attr not in methods and not last:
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
            if last:
                Gone().visit(m)
        fields, rest = [], []
        data = lambda k: any("dataclass" in ast.unparse(x) for x in k.decorator_list)
        again = {s.target.id: s for s in c.body if isinstance(s, ast.AnnAssign) and "ClassVar" not in ast.unparse(s.annotation)} if data(b) and data(c) else {}
        for s in b.body:
            if isinstance(s, ast.AnnAssign) and "ClassVar" not in ast.unparse(s.annotation) and s.target.id in again:
                # A field that the subclass declares again keeps its first place.
                fields.append(again.pop(s.target.id))
                c.body = [x for x in c.body if x is not fields[-1]]
                continue
            if isinstance(s, ast.AnnAssign) and data(b) and "ClassVar" not in ast.unparse(s.annotation) and s.target.id in mine and s.target.id not in methods and "__init__" not in own:
                raise Refused(c.lineno, f"{s.target.id} is a field of {b.name} and set in the body of {c.name}, which is not supported yet")
            if isinstance(s, ast.FunctionDef):
                if s.name in used:
                    f = copy.deepcopy(s)
                    f.name = f"{s.name}${b.name}"
                    f.decorator_list = [x for x in f.decorator_list if ast.unparse(x).split(".")[-1] != "abstractmethod"]
                    rest.append(f)
                if s.name not in own:
                    rest.append(copy.deepcopy(s))
                    rest[-1].inherited = True
            elif isinstance(s, ast.AnnAssign) and s.value is not None and s.target.id not in mine and (not any("dataclass" in ast.unparse(x) for x in b.decorator_list) or "ClassVar" in ast.unparse(s.annotation)):
                # One value, shared with the base class.
                fields += stmts(f"{s.target.id} = {b.name}.{s.target.id}", s)
                fields[-1].inherited = b.name
            elif isinstance(s, ast.Assign) and hasattr(s, "shares") and isinstance(s.targets[0], ast.Name):
                # The value of the class that this one copies.
                if s.targets[0].id not in mine:
                    fields.append(copy.deepcopy(s))
                    fields[-1].inherited = s.shares
            elif isinstance(s, ast.AnnAssign) and s.target.id not in mine:
                fields.append(copy.deepcopy(s))
            elif isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and s.targets[0].id not in mine:
                n = s.targets[0].id
                if n == "__slots__":
                    continue
                fields += stmts(f"{n} = {b.name}.{n}", s)
                fields[-1].inherited = b.name
        c.bases = []
        if not c.decorator_list and "__init__" not in own and not any(isinstance(s, ast.AnnAssign) for s in c.body):
            c.decorator_list = [copy.deepcopy(x) for x in b.decorator_list if "dataclass" in ast.unparse(x)]
        c.body = fields + c.body + rest

    def names(self, c):
        """type(self) names the class of each copy; drop NotImplemented, which only reports an unsupported operand."""
        inside = any(isinstance(m, ast.FunctionDef) and m.name == "__hash__" for m in c.body) and {id(n) for m in ast.walk(self.d.module) if isinstance(m, ast.FunctionDef) and m.name == "__hash__" for n in ast.walk(m)}
        hashed = inside and any(isinstance(n, ast.Name) and n.id == "hash" and id(n) not in inside for n in ast.walk(self.d.module))
        for m in c.body:
            if not isinstance(m, ast.FunctionDef):
                continue
            this, eq = me(m), m.name == "__eq__"

            class Fix(ast.NodeTransformer):
                def visit_Attribute(self, n):
                    self.generic_visit(n)
                    if n.attr == "__name__" and isinstance(n.value, ast.Name) and n.value.id == c.name:
                        return at(ast.Constant(c.name.removesuffix("$data")), n)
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
                        m.unsure = True
                        return stmts("return native_declined()" if eq else "raise TypeError('\\x01declined')", n)[0]
                    if m.name == "__hash__" and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name) and n.value.func.id == "hash" and (isinstance(n.value.args[0], ast.Tuple) or not hashed):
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
            if root is None or "__eq__" not in have and not any("dataclass" in ast.unparse(x) for x in c.decorator_list):
                raise Refused(c.lineno, "total_ordering needs __eq__ and one ordering method")
            r = {"__lt__": "a < b", "__gt__": "a > b", "__le__": "a <= b", "__ge__": "a >= b"}
            how = {"__lt__": {"__gt__": "not (R) and a != b", "__le__": "(R) or a == b", "__ge__": "not (R)"}, "__gt__": {"__lt__": "not (R) and a != b", "__ge__": "(R) or a == b", "__le__": "not (R)"},
                   "__le__": {"__ge__": "not (R) or a == b", "__lt__": "(R) and a != b", "__gt__": "not (R)"}, "__ge__": {"__le__": "not (R) or a == b", "__gt__": "(R) and a != b", "__lt__": "not (R)"}}[root]
            c.body += [f for n, text in how.items() if n not in have for f in stmts(f"def {n}(a, b):\n return {text.replace('R', r[root])}", c)]

    # ----- decorators written in the program -----
    def decorators(self):
        """Apply a simple decorator at compile time: its body is copied for the function it decorates."""
        funs = {f.name: f for f in self.module.body if isinstance(f, ast.FunctionDef)}
        head = lambda x: x.func if isinstance(x, ast.Call) else x
        mine = lambda x: isinstance(head(x), ast.Name) and head(x).id in funs or isinstance(head(x), ast.Attribute) and self.returns_itself(x, funs)
        body, self.applied = [], set()
        for s in self.module.body:
            if isinstance(s, ast.ClassDef):
                before, after, inside = [], [], []
                for m in s.body:
                    if not isinstance(m, ast.FunctionDef) or not m.decorator_list or not all(mine(x) for x in m.decorator_list):
                        inside.append(m)
                        continue
                    out = [m]
                    for x in reversed(m.decorator_list):
                        if self.returns_itself(x, funs):
                            a = m.args
                            ps = [f"{p.arg}_" for p in a.args]
                            f = stmts(f"lambda {', '.join(ps + (['*' + a.vararg.arg + '_'] if a.vararg else []))}: {ps[0]}.{m.name}({', '.join(ps[1:] + (['*' + a.vararg.arg + '_'] if a.vararg else []))})", x)[0].value
                            f.args.defaults, f.called = copy.deepcopy(a.defaults), f"{s.name}.{m.name}"
                            if a.defaults or a.vararg:
                                f.optional, f.rest, f.args.defaults = f.args.defaults, bool(a.vararg), []
                                if a.vararg:
                                    f.args.args.append(f.args.vararg)
                                    f.args.vararg = None
                            after.append(self.registration(x, f))
                        else:
                            self.applied.add(head(x).id)
                            out = self.decorate(funs[head(x).id], x, out, m, s.name)
                    m.decorator_list = []
                    before += [y for y in out if not isinstance(y, ast.FunctionDef)]
                    inside += [y for y in out if isinstance(y, ast.FunctionDef)]
                s.body = inside
                for x in reversed(s.decorator_list):
                    if mine(x) and self.returns_itself(x, funs):
                        s.decorator_list.remove(x)
                        after += self.written_out(x, s.name, funs) or [self.registration(x, at(ast.Name(s.name, ast.Load()), x))]
                body += [*before, s, *self.attributes(s, after)]
                continue
            if not isinstance(s, ast.FunctionDef) or not s.decorator_list or not all(mine(x) for x in s.decorator_list):
                body.append(s)
                continue
            out = [s]
            for x in reversed(s.decorator_list):
                try:
                    if isinstance(head(x), ast.Attribute) or s.name.endswith("$plain"):
                        raise Refused(x.lineno, "")
                    out = self.decorate(funs[head(x).id], x, out, s)
                    self.applied.add(head(x).id)
                except Refused as e:
                    if not self.returns_itself(x, funs):
                        # The name holds whatever the decorator returns.
                        if not s.name.endswith("$plain"):
                            if len(out) > 1:
                                raise
                            s.name += "$plain"
                            out.append(at(ast.Assign([ast.Name(s.name[:-6], ast.Store())], ast.Name(s.name, ast.Load())), s))
                        last = out[-1]
                        last.value = at(ast.Call(x, [last.value], []), x)
                        continue
                    out += self.written_out(x, s.name, funs) or [self.registration(x, at(ast.Name(s.name, ast.Load()), x))]
            s.decorator_list = []
            body += out
        for home in [n for s in body for n in ast.walk(s) if isinstance(getattr(n, "body", None), list) and not isinstance(n, ast.ClassDef)]:
            # A decorated function inside another function.
            for f in [f for f in home.body if isinstance(f, ast.FunctionDef) and f.decorator_list and all(isinstance(head(x), ast.Name) and mine(x) and not self.returns_itself(x, funs) for x in f.decorator_list)]:
                out = [f]
                for x in reversed(f.decorator_list):
                    out = self.decorate(funs[head(x).id], x, out, f)
                    self.applied.add(head(x).id)
                f.decorator_list = []
                i = home.body.index(f)
                home.body[i:i + 1] = out
        # A decorator that is only used as one has been copied and is no longer needed.
        hidden = set()  # in a function that has a variable of that name
        for f in ast.walk(self.module):
            if isinstance(f, ast.FunctionDef):
                own = {a.arg for a in ast.walk(f.args) if isinstance(a, ast.arg)} | {n.id for n in ast.walk(f) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
                hidden |= {id(n) for n in ast.walk(f) if isinstance(n, ast.Name) and n.id in own & self.applied and not any(isinstance(g, ast.Global) for g in ast.walk(f))}
        used = {x.id for s in body if not isinstance(s, ast.FunctionDef) or s.name not in self.applied for x in ast.walk(s) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load) and id(x) not in hidden}
        self.module.body = [s for s in body if not (isinstance(s, ast.FunctionDef) and s.name in self.applied and s.name not in used)]

    def returns_itself(self, x, funs):
        """Whether a decorator only records the function, such as @app.command("add"), and returns it unchanged."""
        f = x.func if isinstance(x, ast.Call) else x
        if isinstance(f, ast.Name):
            ds = [funs[f.id]] if f.id in funs else []
        else:
            ds = [m for c in self.order for m in c.body if isinstance(m, ast.FunctionDef) and m.name == f.attr]
        if not ds:
            return False
        for d in ds:
            plain = d
            if isinstance(x, ast.Call):
                inner = {s.name: s for s in d.body if isinstance(s, ast.FunctionDef)}
                last = d.body[-1]
                if not (isinstance(last, ast.Return) and isinstance(last.value, ast.Name) and last.value.id in inner):
                    return False
                plain = inner[last.value.id]
            ps = [a.arg for a in plain.args.args]
            if plain is d and isinstance(f, ast.Attribute):
                ps = ps[1:]
            returns = [r for s in plain.body for r in ast.walk(s) if isinstance(r, ast.Return)]
            if not ps or not returns or any(not isinstance(r.value, ast.Name) or r.value.id != ps[0] for r in returns) or not isinstance(plain.body[-1], ast.Return) or any(isinstance(n, ast.Name) and n.id == ps[0] and not isinstance(n.ctx, ast.Load) for n in ast.walk(plain)):
                return False
        return True

    def written_out(self, x, name, funs):
        """The body of a class decorator such as @register or @register("key"), with the class in place of its parameter."""
        call = isinstance(x, ast.Call)
        f = x.func if call else x
        d = funs.get(f.id) if isinstance(f, ast.Name) else None
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
            # A static method of a class, as in @Shape.register("circle").
            d = next((m for c in self.order if c.name == f.value.id for m in c.body if isinstance(m, ast.FunctionDef) and m.name == f.attr and [ast.unparse(q) for q in m.decorator_list] == ["staticmethod"]), None)
        if d is None or d.decorator_list and isinstance(f, ast.Name) or d.args.vararg or d.args.kwarg or d.args.kwonlyargs:
            return None
        put, body = {}, d.body
        if call:
            names = [p.arg for p in d.args.args]
            put = dict(zip(names[len(names) - len(d.args.defaults):], d.args.defaults)) | dict(zip(names, x.args)) | {k.arg: k.value for k in x.keywords}
            if len(x.args) > len(names) or set(put) != set(names) or not all(isinstance(a, (ast.Constant, ast.Name)) for a in put.values()):
                return None
            body = [s for s in body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
            if len(body) != 2 or not isinstance(body[0], ast.FunctionDef) or body[0].decorator_list:
                return None
            d = body[0]
            body = d.body
        if len(d.args.args) != 1:
            return None
        put[d.args.args[0].arg] = ast.Name(name, ast.Load())
        body = [s for s in body[:-1] if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        if any(isinstance(n, (ast.Return, ast.FunctionDef, ast.Lambda, ast.Global, ast.Nonlocal, ast.comprehension)) or isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) and n.id in put for s in body for n in ast.walk(s)):
            return None
        for n in [n for s in body for n in ast.walk(s) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)]:
            put.setdefault(n.id, None)
        for k, v in put.items():
            if v is None:  # a variable of the decorator
                put[k] = ast.Name(self.d.fresh(k), ast.Load())

        class Put(ast.NodeTransformer):
            def visit_Name(self, n):
                if n.id not in put:
                    return n
                x = copy.deepcopy(put[n.id])
                if isinstance(x, ast.Name):
                    x.ctx = n.ctx
                return at(x, n)
        if isinstance(f, ast.Name):
            self.applied.add(f.id)
        return [at(Put().visit(copy.deepcopy(s)), x) for s in body]

    def attributes(self, c, after):
        """C.name = "text" right after class C, as a decorator writes it, belongs in the class."""
        have = {t.id for s in c.body for t in (s.targets if isinstance(s, ast.Assign) else [s.target] if isinstance(s, ast.AnnAssign) and s.value else []) if isinstance(t, ast.Name)} | {s.name for s in c.body if isinstance(s, ast.FunctionDef)}
        rest = []
        for s in after:
            t = s.targets[0] if isinstance(s, ast.Assign) and len(s.targets) == 1 else None
            if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == c.name and isinstance(s.value, ast.Constant) and t.attr not in have:
                have.add(t.attr)
                c.body.append(at(ast.Assign([ast.Name(t.attr, ast.Store())], s.value), s))
            else:
                rest.append(s)
        return rest

    def registration(self, x, value):
        return at(ast.Expr(ast.Call(x, [value], [])), x)

    def decorate(self, d, x, out, f, owner=None):
        d = copy.deepcopy(d)
        lift = []
        if not hasattr(f, "called_"):
            f.called_ = f.title_ = f.name  # f itself gets another name when it is decorated for the first time
        name = f.called_
        self.d.n += 1
        tag = f"${self.d.n}"
        if isinstance(x, ast.Call):
            inner = [s for s in d.body if isinstance(s, ast.FunctionDef)]
            ps, given = [p.arg for p in d.args.args + d.args.kwonlyargs], {}
            given = dict(zip(ps[len(d.args.args) - len(d.args.defaults):], d.args.defaults)) | {p.arg: v for p, v in zip(d.args.kwonlyargs, d.args.kw_defaults) if v}
            given |= dict(zip(ps, x.args)) | {k.arg: k.value for k in x.keywords}
            if len(inner) != 1 or set(given) != set(ps) or d.args.vararg or d.args.kwarg or not (isinstance(d.body[-1], ast.Return) and ast.unparse(d.body[-1].value) == inner[0].name):
                raise Refused(x.lineno, "this decorator is not supported yet")
            lift = [at(ast.Assign([ast.Name(p.arg, ast.Store())], v), x) for p in d.args.args + d.args.kwonlyargs for v in [copy.deepcopy(given[p.arg])]] + [s for s in d.body[:-1] if s is not inner[0]]
            d = inner[0]
        inner = [s for s in d.body if isinstance(s, ast.FunctionDef)]
        if len(d.args.args) != 1 or len(inner) > 1 or not isinstance(d.body[-1], ast.Return) or not isinstance(d.body[-1].value, ast.Name) or any(isinstance(n, (ast.Return, ast.Nonlocal)) for s in d.body[:-1] if s not in inner for n in ast.walk(s)):
            raise Refused(x.lineno, "this decorator is not supported yet")
        p = d.args.args[0].arg
        if d.body[-1].value.id != (inner[0].name if inner else p):
            raise Refused(x.lineno, "this decorator is not supported yet")
        place = d.body.index(inner[0]) if inner else 0
        late = [s for s in d.body[place + 1:-1]] if inner else []
        lift += [s for s in d.body[:-1] if s not in inner and s not in late]
        if owner is not None and late:
            raise Refused(x.lineno, "this method decorator is not supported yet")
        shared = {x for s in d.body if isinstance(s, ast.Global) for x in s.names}
        lift, late = ([s for s in ss if not isinstance(s, ast.Global)] for ss in (lift, late))
        for s in late:
            for n in ast.walk(s):
                # The wrapper gets the name of the function.
                if isinstance(n, ast.Name) and n.id == inner[0].name:
                    n.id = name
        names = {n.id for s in lift + late for n in ast.walk(s) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} - shared
        target = next(s for s in out if isinstance(s, ast.FunctionDef) and s.name == name)
        ps = [a.arg for a in f.args.posonlyargs + f.args.args + f.args.kwonlyargs]
        raw, title = name, f.title_
        new = []
        if inner:
            g = inner[0]
            g.name_ = g.name
            raw = f"{name}$raw{self.d.n}"
            va, kw = g.args.vararg, g.args.kwarg
            keeps = getattr(f, "keeps_args", False)
            if keeps:
                va = None
            handed = {id(k.value) for n in ast.walk(g) if isinstance(n, ast.Call) for k in n.keywords if k.arg is None}
            if kw and f.args.vararg and not any(n.keywords for n in ast.walk(self.module) if isinstance(n, ast.Call) and (n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", None)) == name) and all(id(n) in handed for n in ast.walk(g) if isinstance(n, ast.Name) and n.id == kw.arg):
                # Nothing is ever given by name, so the wrapper has nothing to hand on.
                for n in ast.walk(g):
                    if isinstance(n, ast.Call):
                        n.keywords = [k for k in n.keywords if k.arg is not None or not (isinstance(k.value, ast.Name) and k.value.id == kw.arg)]
                g.args.kwarg = kw = None
            if (va or kw) and (f.args.vararg and (kw or not va or only_star(g, va.arg)) or f.args.kwarg or len(g.args.args) > len(ps) or g.args.kwonlyargs):
                raise Refused(x.lineno, "this decorator is not supported yet")
            for p_ in (va, kw):
                if p_:  # it may be named like a parameter of the function
                    for n in ast.walk(g):
                        if isinstance(n, ast.Name) and n.id == p_.arg:
                            n.id += "$all"
                    p_.arg += "$all"
            lead = {a.arg: v for a, v in zip(g.args.args, ps)} if va or kw else {}
            only = [a.arg for a in f.args.kwonlyargs]
            rest = [v for v in ps[len(lead):] if v not in only]
            local = {n.id for n in ast.walk(g) if isinstance(n, ast.Name)} & set(ps) - set(lead) - (set() if va or kw else {a.arg for a in g.args.args})
            for n in ast.walk(g):
                # The names of the wrapper must not meet the parameters of the function.
                if isinstance(n, ast.Name) and (n.id in lead or n.id in local):
                    n.id = lead.get(n.id, n.id + "_w")
            if any(isinstance(n, ast.Name) and n.id == a.arg and not isinstance(n.ctx, ast.Load) for a in (va, kw) if a for n in ast.walk(g)):
                raise Refused(x.lineno, "this decorator is not supported yet")
            calls = [n for n in ast.walk(self.module) if isinstance(n, ast.Call) and (n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", None)) == name]
            plain = all(not n.keywords and len(n.args) + (owner is not None) == len(ps) and not any(isinstance(y, ast.Starred) for y in n.args) for n in calls) and not only

            class Args(ast.NodeTransformer):
                def visit_Call(self, n):
                    n.args = [y for q in n.args for y in ([at(ast.Name(v, ast.Load()), n) for v in rest] + ([at(ast.Starred(ast.Name(f.args.vararg.arg, ast.Load()), ast.Load()), n)] if f.args.vararg else []) if va and isinstance(q, ast.Starred) and ast.unparse(q.value) == va.arg else [q])]
                    n.keywords = [y for q in n.keywords for y in ([at(ast.keyword(v, ast.Name(v, ast.Load())), n) for v in only] if kw and q.arg is None and ast.unparse(q.value) == kw.arg else [q])]
                    self.generic_visit(n)
                    return n

                def visit_Name(self, n):
                    if (va and n.id == va.arg or kw and n.id == kw.arg) and not plain:
                        # Which arguments are given by name depends on the call.
                        raise Refused(n.lineno, "this use of the arguments of a decorated function is not supported yet")
                    if va and n.id == va.arg:
                        return at(ast.Tuple([ast.Name(v, ast.Load()) for v in rest], ast.Load()), n)
                    if kw and n.id == kw.arg:
                        return at(ast.Dict([], []), n)
                    return n

                def visit_Attribute(self, n):
                    if n.attr == "__name__" and isinstance(n.value, ast.Name) and n.value.id == p:
                        return at(ast.Constant(f.title_), n)
                    self.generic_visit(n)
                    return n
            if not (va or kw or keeps) and [a.arg for a in g.args.args] != ps and len(g.args.args) != len(ps):
                raise Refused(x.lineno, "this decorator is not supported yet")
            g.body = [Args().visit(s) for s in g.body]
            if va or kw:
                g.args = copy.deepcopy(f.args)
            heads = {id(n.func) for n in calls}
            stored = any(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load) and id(n) not in heads for s in [*self.module.body, *lift, *late] for n in ast.walk(s))
            if va and not f.args.vararg and stored and any(isinstance(h, ast.ExceptHandler) and (h.type is None or {k.id for k in ast.walk(h.type) if isinstance(k, ast.Name)} & {"TypeError", "Exception", "BaseException"}) for h in ast.walk(g)):
                # A call with a wrong number of arguments fails inside the wrapper, which handles it.
                raise Refused(x.lineno, "a decorator that handles calls with a wrong number of arguments is not supported yet")
            changed = {v for n in ast.walk(g) if isinstance(n, ast.Nonlocal) for v in n.names}
            g.body = [s for s in g.body if not isinstance(s, ast.Nonlocal)]
            if changed:
                g.body.insert(0, at(ast.Global(sorted(changed)), g))
            g.name, g.decorator_list = name, []
            if not hasattr(g, "wraps"):
                f.title_ = inner[0].name_
            if hasattr(g, "wraps"):
                g._fields = tuple(x for x in g._fields if x != "wraps")
                del g.wraps
            target.name = raw
            new = [g]
        for s in lift + new + late:
            for n in ast.walk(s):
                if isinstance(n, ast.Name):
                    n.id = raw if n.id == p else n.id + tag if n.id in names else n.id
                elif isinstance(n, ast.Attribute) and n.attr == "__name__" and isinstance(n.value, ast.Name) and n.value.id in (p, raw):
                    n.__class__, n.value, n.kind = ast.Constant, title, None
                    n._fields = ast.Constant._fields
                elif isinstance(n, ast.Global):
                    n.names = [v + tag if v in names else v for v in n.names]
        if owner is not None:
            # In a class, the function that was decorated is a method under another name.
            for s in new:
                for n in ast.walk(s):
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == raw and n.args:
                        n.func, n.args = at(ast.Attribute(n.args[0], raw, ast.Load()), n), n.args[1:]
                if any(isinstance(n, ast.Name) and n.id == raw for n in ast.walk(s)):
                    raise Refused(x.lineno, "this decorator is not supported yet")
        types_.shown[f"{owner}${name}" if owner else name] = f.title_
        return out + lift + new + late
