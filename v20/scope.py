"""Name resolution. Independent assignments to one name become separate variables."""
import ast
import itertools

from types_ import Refused, T

UNDEF = "undefined"


class Var:
    ids = itertools.count()

    def __init__(self, name, owner):
        self.name, self.owner, self.id = name, owner, next(Var.ids)
        self.t = T()
        self.captured = self.flag = self.local = self.boxed = False
        self.writes = 0
        self.writers = set()

    @property
    def c(self):
        return f"v{self.id}_{self.name}" if self.name.isascii() else f"v{self.id}"


class Def:
    def __init__(self, name, scope):
        self.name, self.scope, self.up, self.var = name, scope, None, None

    def find(self):
        d = self
        while d.up:
            d = d.up
        return d


def union(a, b):
    a, b = a.find(), b.find()
    if a is not b:
        a.up = b
    return b


class Fun:
    """A function, lambda, method or the module body."""
    ids = itertools.count()

    def __init__(self, node, name, parent):
        self.node, self.name, self.parent, self.id = node, name, parent, next(Fun.ids)
        self.vars, self.params, self.ret = [], [], T()
        self.assigns, self.effects, self.calls, self.uses = set(), set(), set(), set()
        self.reach = set()  # the functions it calls, for errors that go on without a throw
        self.direct = set()  # the functions called by name, not through a value
        self.live = self.recursive = self.gen = False
        self.cls = None
        self.body = node.body if isinstance(node.body, list) else None
        self.defaults = []

    @property
    def c(self):
        return f"f{self.id}_{self.name}"


def targets(node):
    """Names bound directly by one scope, without entering nested scopes."""
    bound, glob, nonl = set(), set(), set()

    def args(a):
        for x in a.posonlyargs + a.args + a.kwonlyargs + [y for y in (a.vararg, a.kwarg) if y]:
            bound.add(x.arg)

    def go(n, comp=frozenset()):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            bound.add(n.name)
            return
        if isinstance(n, ast.Lambda):
            return
        if isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            for w in ast.walk(n):
                if isinstance(w, ast.NamedExpr):
                    bound.add(w.target.id)
            return
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            bound.add(n.id)
        if isinstance(n, ast.ExceptHandler) and n.name:
            bound.add(n.name)
        if isinstance(n, ast.Global):
            glob.update(n.names)
        if isinstance(n, ast.Nonlocal):
            nonl.update(n.names)
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                bound.add((a.asname or a.name).split(".")[0])
        for c in ast.iter_child_nodes(n):
            go(c)

    if hasattr(node, "args"):
        args(node.args)
    for s in node.body if isinstance(node.body, list) else [node.body]:
        go(s)
    return bound - glob - nonl, glob, nonl


class Scope:
    def __init__(self, fun, up):
        self.fun, self.up = fun, up
        self.bound, self.glob, self.nonl = targets(fun.node)
        self.captured, self.shared, self.comps = set(), {}, []

    def lookup(self, name):
        """The scope that owns a name used here, or None for a builtin."""
        if name in self.bound:
            return self
        s = self.up
        if name in self.glob:
            while s and s.up:
                s = s.up
            s = s or self
            s.bound.add(name)
            return s
        while s:
            if name in s.bound and not (name in s.glob or name in s.nonl):
                return s
            s = s.up
        return None


class Resolver:
    """Reaching definitions over the syntax tree, then one Var per web of definitions."""

    def __init__(self, module):
        self.funs, self.defs = {}, []
        self.main = Fun(module, "main", None)
        self.funs[module] = self.main
        self.scopes = {module: Scope(self.main, None)}
        self.scan(module, self.scopes[module])
        # A variable of the module may be assigned only inside functions.
        self.scopes[module].bound |= {x for s in self.scopes.values() for x in s.glob}
        self.capture()
        self.scope = None
        for node, scope in list(self.scopes.items()):
            self.function(node, scope)
        for d in self.defs:
            r = d.find()
            if r.var is None:
                r.var = Var(r.name, r.scope.fun)
                r.var.captured = r.name in r.scope.captured and r is r.scope.shared.get(r.name, Def("", None)).find()
                r.scope.fun.vars.append(r.var)
        for f in self.funs.values():
            f.params = [d.find().var for d in f.param_defs]

    def scan(self, node, scope):
        for c in ast.iter_child_nodes(node):
            if isinstance(c, (ast.FunctionDef, ast.Lambda)):
                f = Fun(c, getattr(c, "name", "lambda"), scope.fun)
                if isinstance(node, ast.ClassDef):
                    f.cls = node.name
                self.funs[c] = f
                self.scopes[c] = Scope(f, scope)
                for d in c.args.defaults + [k for k in c.args.kw_defaults if k]:
                    self.scan(ast.Expression(d), scope)
                inner = ast.Module(c.body if isinstance(c.body, list) else [c.body], [])
                self.scan(inner, self.scopes[c])
            else:
                self.scan(c, scope)

    def capture(self):
        # Names read or written from a nested scope, or by a generator that runs later, keep one variable.
        def names(node, scope, comp, lazy):
            if isinstance(node, (ast.FunctionDef, ast.Lambda)) and node in self.scopes:
                inner = self.scopes[node]
                for d in node.args.defaults + [k for k in node.args.kw_defaults if k]:
                    names(d, scope, comp, lazy)
                for d in getattr(node, "optional", ()):  # filled in by code elsewhere
                    names(d, scope, comp, True)
                for s in node.body if isinstance(node.body, list) else [node.body]:
                    names(s, inner, comp, lazy)
                return
            if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                mine = {n.id for g in node.generators for n in ast.walk(g.target) if isinstance(n, ast.Name)}
                late = lazy or (isinstance(node, ast.GeneratorExp) and not getattr(node, "eager", False))
                names(node.generators[0].iter, scope, comp, lazy)
                for i, g in enumerate(node.generators):
                    if i:
                        names(g.iter, scope, comp | mine, late)
                    for x in g.ifs:
                        names(x, scope, comp | mine, late)
                for x in [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]:
                    names(x, scope, comp | mine, late)
                return
            if isinstance(node, ast.Name) and node.id not in comp:
                s = scope.lookup(node.id)
                if s and (s is not scope or lazy):
                    s.captured.add(node.id)
            for n in getattr(node, "names", []) if isinstance(node, (ast.Global, ast.Nonlocal)) else []:
                s = scope.lookup(n)
                if s:
                    s.captured.add(n)
            for c in ast.iter_child_nodes(node):
                if isinstance(c, ast.GeneratorExp) and isinstance(node, (ast.Call, ast.Starred, ast.For)):
                    c.eager = True
                names(c, scope, comp, lazy)

        module = next(iter(self.scopes))
        for s in module.body:
            names(s, self.scopes[module], frozenset(), False)

    # ----- reaching definitions -----
    def new(self, node, name, scope):
        if not hasattr(node, "d"):
            node.d = Def(name, scope)
            self.defs.append(node.d)
            if name in scope.captured:
                node.d = union(node.d, scope.shared.setdefault(name, node.d))
        return node.d

    def store(self, node, name, env):
        for s in reversed(self.comps):
            if name in s:
                s[name] = frozenset([self.new(node, name + "_", self.scope)])
                return
        owner = self.scope.lookup(name) or self.scope
        d = self.new(node, name, owner)
        if owner is self.scope:
            env[name] = frozenset([d])

    def load(self, node, name, env):
        node.unbound = False
        for s in reversed(self.comps):
            if name in s:
                ds = s[name]
                node.d = next(iter(ds))
                return
        owner = self.scope.lookup(name)
        node.d = None
        if owner is None:
            return
        if name in owner.captured or owner is not self.scope:
            if name not in owner.shared:
                owner.shared[name] = Def(name, owner)
                self.defs.append(owner.shared[name])
            node.d = owner.shared[name]
            node.unbound = owner is self.scope and UNDEF in env.get(name, {UNDEF})
            node.outer = owner is not self.scope
            return
        ds = env.get(name, frozenset([UNDEF]))
        real = [d for d in ds if d is not UNDEF]
        if not real:
            if not hasattr(node, "ever"):
                node.ever = False
            node.unbound = True
            return
        node.unbound = UNDEF in ds
        node.d = real[0]
        for d in real[1:]:
            union(d, real[0])

    def function(self, node, scope):
        self.scope, self.comps, self.loops, self.tries = scope, list(scope.comps), [], []
        env, scope.fun.param_defs = {}, []
        if hasattr(node, "args"):
            a = node.args
            node.rest = getattr(node, "rest", False) or a.vararg is not None
            for x in [*a.posonlyargs, *a.args, *([a.vararg] if a.vararg else []), *a.kwonlyargs, *([a.kwarg] if a.kwarg else [])]:
                self.store(x, x.arg, env)
                scope.fun.param_defs.append(x.d)
        if isinstance(node.body, list):
            self.block(node.body, env)
        else:
            self.expr(node.body, env)

    @staticmethod
    def join(*envs):
        envs = [e for e in envs if e is not None]
        if not envs:
            return None
        out = {}
        for k in set().union(*envs):
            out[k] = frozenset().union(*(e.get(k, frozenset([UNDEF])) for e in envs))
        return out

    def block(self, body, env):
        for s in body:
            if env is None:
                env = {}
                # Unreachable code still needs resolved names.
                self.stmt(s, env)
                env = None
            else:
                env = self.stmt(s, env)
            if self.tries and env is not None:
                self.tries[-1].append(dict(env))
        return env

    def bind(self, t, env):
        if isinstance(t, ast.Name):
            self.store(t, t.id, env)
        elif isinstance(t, (ast.Tuple, ast.List)):
            for x in t.elts:
                self.bind(x, env)
        elif isinstance(t, ast.Starred):
            self.bind(t.value, env)
        else:
            self.expr(t, env)

    def loop(self, env, step):
        """Run step until the state at the loop head stops changing."""
        while True:
            self.loops.append(([], []))
            out = step(dict(env))
            brk, cont = self.loops.pop()
            new = self.join(env, out, *cont)
            if new == env:
                return env, brk
            env = new

    def stmt(self, s, env):
        if isinstance(s, ast.Assign):
            self.expr(s.value, env)
            for t in s.targets:
                self.bind(t, env)
        elif isinstance(s, ast.AnnAssign):
            if s.value:
                self.expr(s.value, env)
                self.bind(s.target, env)
        elif isinstance(s, ast.AugAssign):
            if isinstance(s.target, ast.Name):
                if not hasattr(s, "read"):
                    s.read = ast.copy_location(ast.Name(s.target.id, ast.Load()), s.target)
                self.load(s.read, s.target.id, env)
                self.expr(s.value, env)
                self.store(s.target, s.target.id, env)
                if s.read.d is not None:
                    union(s.read.d, s.target.d)
            else:
                self.expr(s.target, env)
                self.expr(s.value, env)
        elif isinstance(s, (ast.For,)):
            self.expr(s.iter, env)

            def step(e):
                self.bind(s.target, e)
                return self.block(s.body, e)
            head, brk = self.loop(env, step)
            after = self.block(s.orelse, dict(head)) if s.orelse else head
            return self.join(after, *brk)
        elif isinstance(s, ast.While):
            always = isinstance(s.test, ast.Constant) and bool(s.test.value)

            def step(e):
                self.expr(s.test, e)
                return self.block(s.body, e)
            head, brk = self.loop(env, step)
            head = dict(head)
            self.expr(s.test, head)
            after = None if always else self.block(s.orelse, head) if s.orelse else head
            return self.join(after, *brk)
        elif isinstance(s, ast.If):
            self.expr(s.test, env)
            return self.join(self.block(s.body, dict(env)), self.block(s.orelse, dict(env)))
        elif isinstance(s, ast.Break):
            self.loops[-1][0].append(env)
            return None
        elif isinstance(s, ast.Continue):
            self.loops[-1][1].append(env)
            return None
        elif isinstance(s, (ast.Return, ast.Raise)):
            for c in ast.iter_child_nodes(s):
                self.expr(c, env)
            return None
        elif isinstance(s, ast.Try):
            self.tries.append([dict(env)])
            body = self.block(s.body, dict(env))
            seen = self.tries.pop()
            outs = [self.block(s.orelse, body) if s.orelse and body is not None else body]
            for h in s.handlers:
                e = self.join(*seen)
                if h.name:
                    self.store(h, h.name, e)
                outs.append(self.block(h.body, e))
            env = self.join(*outs)
            if s.finalbody:
                raise Refused(s.lineno, "finally is not supported yet")
            return env
        elif isinstance(s, ast.FunctionDef):
            for d in s.args.defaults + [k for k in s.args.kw_defaults if k]:
                self.expr(d, env)
            if hasattr(s, "wraps"):
                self.expr(s.wraps, env)
            self.store(s, s.name, env)
        elif isinstance(s, ast.ClassDef):
            for b in s.body:
                if isinstance(b, ast.AnnAssign) and b.value is not None:
                    self.expr(b.value, env)
                elif isinstance(b, ast.FunctionDef):
                    for d in b.args.defaults + [k for k in b.args.kw_defaults if k]:
                        self.expr(d, env)
            self.store(s, s.name, env)
        elif isinstance(s, (ast.Import, ast.ImportFrom)):
            for a in s.names:
                self.store(a, (a.asname or a.name).split(".")[0], env)
        elif isinstance(s, ast.Delete):
            for t in s.targets:
                if isinstance(t, ast.Name):
                    self.load(t, t.id, env)
                    env[t.id] = frozenset([UNDEF])
                else:
                    self.expr(t, env)
        elif isinstance(s, (ast.Expr, ast.Assert)):
            for c in ast.iter_child_nodes(s):
                self.expr(c, env)
        elif not isinstance(s, (ast.Pass, ast.Global, ast.Nonlocal)):
            raise Refused(s.lineno, f"{type(s).__name__.lower()} statements are not supported yet")
        return env

    def expr(self, e, env):
        if isinstance(e, ast.Name):
            self.load(e, e.id, env)
        elif isinstance(e, ast.NamedExpr):
            self.expr(e.value, env)
            comps, self.comps = self.comps, []
            self.store(e.target, e.target.id, env)
            self.comps = comps
        elif isinstance(e, ast.Lambda):
            for d in [*e.args.defaults, *[k for k in e.args.kw_defaults if k], *getattr(e, "optional", ())]:
                self.expr(d, env)
            self.scopes[e].comps = [dict(c) for c in self.comps]
        elif isinstance(e, ast.BoolOp):
            self.expr(e.values[0], env)
            for v in e.values[1:]:
                new = dict(env)
                self.expr(v, new)
                self.update(env, self.join(env, new))
        elif isinstance(e, ast.IfExp):
            self.expr(e.test, env)
            a, b = dict(env), dict(env)
            self.expr(e.body, a), self.expr(e.orelse, b)
            self.update(env, self.join(a, b))
        elif isinstance(e, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            self.expr(e.generators[0].iter, env)
            inner = {n.id: frozenset() for g in e.generators for n in ast.walk(g.target) if isinstance(n, ast.Name)}
            new = dict(env)

            def step(x):
                self.comps.append(dict(inner))
                for i, g in enumerate(e.generators):
                    if i:
                        self.expr(g.iter, x)
                    self.bind(g.target, x)
                    for c in g.ifs:
                        self.expr(c, x)
                for c in [e.key, e.value] if isinstance(e, ast.DictComp) else [e.elt]:
                    self.expr(c, x)
                self.comps.pop()
                return x
            self.loops.append(([], []))
            new, _ = self.loop(new, step)
            self.loops.pop()
            self.update(env, new)
        elif isinstance(e, (ast.Await, ast.YieldFrom)):
            raise Refused(e.lineno, "this use of await or yield from is not supported yet")
        elif isinstance(e, ast.Yield):
            self.scope.fun.gen = True
            if e.value is not None:
                self.expr(e.value, env)
        else:
            for c in ast.iter_child_nodes(e):
                if isinstance(c, ast.keyword):
                    self.expr(c.value, env)
                elif isinstance(c, ast.expr):
                    self.expr(c, env)

    @staticmethod
    def update(env, new):
        env.clear()
        env.update(new)
