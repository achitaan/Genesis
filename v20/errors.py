"""Exception classes that carry data, or that are used as values.

The class that is raised stays a plain exception with a message. Its data lives in an ordinary object of the class
NAME$data, which a handler finds in a variable that every raise of that family sets first.
"""
import ast
import copy

from types_ import Refused


def family(cs):
    """The exception classes whose data must be kept: whole families, since a handler may catch any member."""
    names = {c.name for c in cs.errs}
    base = {c.name: c.bases[0].id for c in cs.errs}
    group = lambda n: group(base[n]) if base[n] in names else n
    plain = lambda c: not c.decorator_list and all(isinstance(s, ast.Pass) for s in c.body)
    thrown = {id(x) for n in ast.walk(cs.module) if isinstance(n, ast.Raise) for x in (n.exc, getattr(n.exc, "func", None))}
    made = {n.func.id for n in ast.walk(cs.module) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in names and id(n) not in thrown}
    rich = {group(c.name) for c in cs.errs if not plain(c)} | {group(n) for n in made}
    return [c for c in cs.errs if group(c.name) in rich], base


class Errors:
    def __init__(self, cs):
        from classes import at, is_super, me, stmts
        self.at, self.is_super, self.me, self.stmts = at, is_super, me, stmts
        self.cs, self.module = cs, cs.module
        self.rich, self.base = family(cs)
        self.names = {c.name for c in self.rich}
        attrs = {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute)}
        self.shown = any(isinstance(n, ast.FormattedValue) and n.conversion == 114 or isinstance(n, ast.Name) and n.id == "repr" for n in ast.walk(self.module))
        self.args = "args" in attrs
        self.groups = {}

    def chain(self, n):
        while n in self.names:
            yield n
            n = self.base[n]

    def builtin(self, n):
        while n in self.base:
            if getattr(self.cs.by[n], "keyed", False):
                return "KeyError"
            n = self.base[n]
        return n

    def builtin_only(self, n):
        while n in self.base:
            n = self.base[n]
        return n

    def run(self):
        if not self.rich:
            return
        self.up = {d: c for c in self.rich for d in [c.name]}
        for c in self.rich:
            self.data(c)
        self.sites()

    def keep(self, me, args, old, c):
        """Statements that set what BaseException.__init__ would."""
        one = len(args) == 1
        whole = args[0] if one else self.at(ast.Tuple(args, ast.Load()), old)
        if one and self.builtin(c.name) != "KeyError" and any(getattr(self.cs.by[n], "keyed", False) and c.name in self.chain(n) for n in self.names):
            # str() of a KeyError shows the message in quotes, and some class below this one is a KeyError too.
            text = self.stmts(f"{me}.message_ = native_told_repr(M) if {me}.keyed_() else native_told(M)", old, M=whole)
        else:
            text = self.stmts(f"{me}.message_ = {'native_told_repr' if not one or self.builtin(c.name) == 'KeyError' else 'native_told'}(M)" if args else f"{me}.message_ = ''", old, M=whole)
        if self.shown:
            text += self.stmts(f"{me}.shown_ = " + ("'(' + native_told_repr(M) + ')'" if one else "native_told_repr(M)" if args else "'()'"), old, M=whole)
        up = c.name
        while up in self.base:
            up = self.base[up]
        if up == "SyntaxError" and args and any(isinstance(n, ast.Attribute) and n.attr == "msg" for n in ast.walk(self.module)):
            text += self.stmts(f"{me}.msg = M", old, M=args[0])
        if self.args:
            text += self.stmts(f"{me}.args = T", old, T=self.at(ast.Tuple(list(args), ast.Load()), old))
        return text

    def given(self, me, rest, c):
        """The text of what BaseException.__init__ does with all arguments in the variable rest."""
        told = "native_told_repr" if self.builtin(c.name) == "KeyError" else "native_told"
        text = f"{me}.message_ = {told}({rest}[0]) if len({rest}) == 1 else native_told_repr({rest}) if {rest} else ''"
        if self.shown:
            text += f"\n{me}.shown_ = '(' + native_told_repr({rest}[0]) + ')' if len({rest}) == 1 else native_told_repr({rest})"
        return text + (f"\n{me}.args = {rest}" if self.args else "")

    def data(self, c):
        cs, at, stmts, me = self.cs, self.at, self.stmts, self.me
        up = self.base[c.name] if self.base[c.name] in self.names else None
        d = copy.copy(c)
        d.name, d.body = c.name + "$data", [s for s in c.body if not isinstance(s, ast.Pass)]
        d.bases = [at(ast.Name(up + "$data", ast.Load()), c)] if up else []
        have = {s.name: s for s in d.body if isinstance(s, ast.FunctionDef)}
        fields = [s.target.id for s in d.body if isinstance(s, ast.AnnAssign)]
        this = self
        init = have.get("__init__")
        if init is not None:
            rest = init.args.vararg and init.args.vararg.arg
            whole = lambda v: rest and len(v.args) == 1 and not v.keywords and ast.unparse(v.args[0]) == f"*{rest}"  # super().__init__(*lines)
            if rest and not up and any(isinstance(n, ast.Name) and n.id == rest for n in ast.walk(init)) and not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "__init__" and whole(n) for n in ast.walk(init)):
                raise Refused(c.lineno, "this exception class is not supported yet")
            found = []

            class Up(ast.NodeTransformer):
                def visit_Expr(self, n):
                    v = n.value
                    if isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr == "__init__":
                        plain = isinstance(v.func.value, ast.Name) and v.func.value.id in ("Exception", "BaseException", this.builtin(c.name))
                        if plain:
                            v.args = v.args[1:]
                        if plain or this.is_super(v.func.value):
                            found.append(n)
                            if up and not plain:
                                return n
                            if whole(v):
                                return stmts(this.given(me(init), rest, c), n)
                            if v.keywords or any(isinstance(x, ast.Starred) for x in v.args):
                                raise Refused(n.lineno, "this exception message is not supported yet")
                            return this.keep(me(init), v.args, n, c)
                    return n
            Up().visit(init)
            if not found:
                ps = [at(ast.Name(a.arg, ast.Load()), init) for a in init.args.args[1:]]
                init.body = self.keep(me(init), ps, init, c) + init.body
        elif d.decorator_list and fields:
            # A dataclass keeps no message, so work it out from the fields.
            for a in self.keep("self", [stmts(f"self.{f}", c)[0].value for f in fields], c, c):
                d.body += stmts(f"@property\ndef {a.targets[0].attr}(self): return V", c, V=a.value)
        elif up and getattr(c, "keyed", False) and not getattr(cs.by[up], "keyed", False) and any(m in {s.name for s in cs.by[n + "$data"].body if isinstance(s, ast.FunctionDef) and not hasattr(s, "standard")} for n in self.chain(up) for m in ("__init__", "__str__")):
            pass  # the methods of the class above ask keyed_()
        elif not up or getattr(c, "keyed", False):
            line = {n for n in self.names if c.name in self.chain(n)}
            if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in line and len(n.args) > 1 for n in ast.walk(self.module)):
                d.body += stmts("def __init__(self, *given_):\n " + self.given("self", "given_", c).replace("\n", "\n "), c)
            else:
                d.body += stmts("def __init__(self, message_=''): pass", c)
                d.body[-1].body = self.keep("self", [at(ast.Name("message_", ast.Load()), c)], c, c)
            d.body[-1].standard = True
        if any(getattr(cs.by[n], "keyed", False) for n in self.names) and (not up or getattr(c, "keyed", False)):
            d.body += stmts(f"def keyed_(self): return {self.builtin(c.name) == 'KeyError'}", c)
        if not up:
            class Text(ast.NodeTransformer):
                def visit_Call(self, n):
                    self.generic_visit(n)
                    f = n.func
                    if isinstance(f, ast.Attribute) and f.attr == "__str__" and (this.is_super(f.value) or isinstance(f.value, ast.Name) and f.value.id in ("Exception", "BaseException")):
                        return stmts("self.message_", n)[0].value
                    return n
            for s in d.body:
                Text().visit(s)
            if "__str__" not in have:
                d.body += stmts("def __str__(self): return self.message_", c)
                d.body[-1].standard = True
            if self.shown and "__repr__" not in have:
                d.body += stmts("def __repr__(self): return type(self).__name__ + self.shown_", c)
        c.body, c.decorator_list = [at(ast.Pass(), c)], []
        cs.by[d.name], cs.subs[d.name] = d, [d.name]
        if up:
            cs.inherit(d, cs.by[up + "$data"])
        cs.ordering(d)
        i = self.module.body.index(c)
        self.module.body.insert(i + 1, d)
        cs.order.append(d)
        cs.done.append(d)

    def sites(self):
        at, stmts, this, names = self.at, self.stmts, self, self.names
        d = self.cs.d
        # Which families the handlers ask for.
        for h in [n for n in ast.walk(self.module) if isinstance(n, ast.ExceptHandler)]:
            ts = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type] if h.type else []
            mine = tuple(sorted(t.id for t in ts if isinstance(t, ast.Name) and t.id in names))
            if mine and (h.name or any(isinstance(n, ast.Raise) and n.exc is None for s in h.body for n in ast.walk(s))):
                self.groups.setdefault(mine, "|".join(mine).replace("|", "_or_") + "$last")
        in_group = lambda n: [v for g, v in self.groups.items() if set(this.chain(n)) & set(g)]
        used = set()

        def above(c):
            """The built-in classes that a class of the program is based on."""
            from infer import PARENT
            out = set()
            for b in {self.builtin(c), self.builtin_only(c)}:
                while b is not None:
                    out.add(b)
                    b = PARENT.get(b)
            return out

        class Sites(ast.NodeTransformer):
            objects, plain = (), ()

            def visit_FunctionDef(self, f):
                old = self.objects, self.plain
                self.objects = tuple(x for x in self.objects if x is not None)
                self.generic_visit(f)
                self.objects, self.plain = old
                set_ = {x.id for x in ast.walk(f) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store) and x.id.endswith("$last")}
                if set_:
                    f.body.insert(0, at(ast.Global(sorted(set_)), f))
                return f

            def visit_ClassDef(self, c):
                if c.name not in names:
                    self.generic_visit(c)
                return c

            def visit_Name(self, n):
                return at(ast.Name(n.id + "$data", n.ctx), n) if n.id in names else n

            def visit_Call(self, n):
                if isinstance(n.func, ast.Name) and n.func.id == "isinstance" and len(n.args) == 2 and isinstance(n.args[0], ast.Name) and n.args[0].id in self.plain:
                    return n
                if isinstance(n.func, ast.Name) and n.func.id == "isinstance" and len(n.args) == 2 and isinstance(n.args[0], ast.Name) and n.args[0].id in self.objects:
                    # A class of the program stands for the built-in classes above it.
                    from infer import PARENT
                    ks = n.args[1].elts if isinstance(n.args[1], ast.Tuple) else [n.args[1]]
                    if any(isinstance(k, ast.Name) and k.id in PARENT.keys() | {"BaseException"} for k in ks):
                        out = []
                        for k in ks:
                            if isinstance(k, ast.Name) and k.id in PARENT.keys() | {"BaseException"}:
                                out += [c for c in names if k.id in above(c)]
                            else:
                                out.append(ast.unparse(k))
                        if not out:
                            return at(ast.Constant(False), n)
                        n.args[1] = stmts("(" + "".join(x + ", " for x in dict.fromkeys(out)) + ")", n)[0].value
                self.generic_visit(n)
                return n

            def visit_Raise(self, r):
                x = r.exc.func if isinstance(r.exc, ast.Call) else r.exc
                if r.exc is None:
                    if self.objects and self.objects[-1] is not None:
                        used.add("note")
                        return [*stmts("errors$note(X)", r, X=at(ast.Name(self.objects[-1], ast.Load()), r)), r]
                    return r
                r.cause = None
                if isinstance(x, ast.Name) and x.id in names:
                    call = r.exc if isinstance(r.exc, ast.Call) else at(ast.Call(x, [], []), r)
                    make = self.visit(at(ast.Call(at(ast.Name(x.id, ast.Load()), r), call.args, call.keywords), r))
                    t = d.fresh("raised")
                    out = [at(ast.Assign([ast.Name(t, ast.Store())], make), r)]
                    out += [y for v in in_group(x.id) for y in stmts(f"{v} = {t}", r)]
                    r.exc = at(ast.Call(ast.Name(x.id, ast.Load()), [stmts(f"native_told({t})", r)[0].value], []), r)
                    return [*out, r]
                if isinstance(r.exc, ast.Name) and r.exc.id in self.plain:
                    r.exc = None
                    return r
                if isinstance(x, ast.Name) and (x.id in this.cs.kinds or x.id in ERRORS):
                    self.generic_visit(r)
                    return r
                used.add("raise")
                self.generic_visit(r)
                return [*stmts("errors$raise(X)", r, X=r.exc), *stmts("raise RuntimeError('unreachable')", r)]

            def visit_Try(self, t):
                out = []
                for h in t.handlers:
                    ts = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type] if h.type else []
                    rich = [x for x in ts if isinstance(x, ast.Name) and x.id in names]
                    other = [x for x in ts if x not in rich]
                    if rich and other and h.name:
                        g = copy.deepcopy(h)
                        h.type = at(ast.Tuple(rich, ast.Load()), h)
                        g.type = at(ast.Tuple(other, ast.Load()), h)
                        out += [h, g]
                    else:
                        out.append(h)
                t.handlers = out
                part = lambda ss: [y for s in ss for y in (lambda q: q if isinstance(q, list) else [q])(self.visit(s))]
                t.body, t.orelse, t.finalbody = part(t.body), part(t.orelse), part(t.finalbody)
                for h in t.handlers:
                    ts = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type] if h.type else []
                    mine = tuple(sorted(x.id for x in ts if isinstance(x, ast.Name) and x.id in names))
                    old = self.objects, self.plain
                    if mine and len(mine) == len(ts) and mine in this.groups:
                        name = h.name or d.fresh("caught")
                        h.name = None
                        self.objects, self.plain = (*self.objects, name), tuple(x for x in self.plain if x != name)
                        for n in [n for s in h.body for n in ast.walk(s)]:
                            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == name:
                                n.own = True
                        h.body = stmts(f"{name} = {this.groups[mine]}", h) + part(h.body)
                    else:
                        self.objects = (*(x for x in self.objects if x != h.name), None)
                        self.plain = (*self.plain, h.name) if h.name else self.plain
                        h.body = part(h.body)
                    self.objects, self.plain = old
                return t
        Sites().visit(self.module)
        i = 1 + max(i for i, s in enumerate(self.module.body) if isinstance(s, ast.ClassDef) and s.name in {n + "$data" for n in names})
        old = self.rich[0]
        first = next((k for k, x in enumerate(self.module.body) if not isinstance(x, (ast.Import, ast.ImportFrom, ast.Expr))), 0)
        start, extra = [y for v in self.groups.values() for y in stmts(f"{v} = None", old)], []
        if used:
            text = "def errors$note(x):\n pass\n"
            for g, v in self.groups.items():
                subs = [n for n in names if set(self.chain(n)) & set(g)]
                text += f" if isinstance(x, ({', '.join(n + '$data' for n in subs)},)): {v} = x\n"
            f = stmts(text, old)
            if self.groups:
                f[0].body.insert(0, at(ast.Global(sorted(self.groups.values())), old))
            extra += f
        if "raise" in used:
            text = "def errors$raise(x):\n errors$note(x)\n"
            for n in names:
                text += f" if isinstance(x, ({n}$data,)): raise {n}(native_told(x))\n"
            text += " if x is None: raise TypeError('exceptions must derive from BaseException')\n native_stop('raising this value is not supported by the experiment')\n"
            f = stmts(text, old)
            for t in ast.walk(f[0]):
                if isinstance(t, ast.If):
                    t.test.exact = True  # not a derived class, which has a test of its own
            extra += f
        self.module.body[i:i] = extra
        self.module.body[first:first] = start


from classes import ERRORS  # noqa: E402
