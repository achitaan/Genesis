"""Gives a local variable or parameter another name when it hides a function, class or import of the program.

Later passes recognise calls by name, so each such name must mean one thing in the whole program."""
import ast
import itertools

from types_ import Refused

SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
COMPS = SCOPES[3:]


def names_of(n):
    """The names that node n itself binds, with the field that holds each."""
    if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load):
        yield n.id
    elif isinstance(n, (ast.FunctionDef, ast.ClassDef)):
        yield n.name
    elif isinstance(n, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and n.name:
        yield n.name
    elif isinstance(n, ast.MatchMapping) and n.rest:
        yield n.rest
    elif isinstance(n, (ast.Import, ast.ImportFrom)):
        yield from ((a.asname or a.name).split(".")[0] for a in n.names)


def bound(scope):
    """The names local to a function, lambda or comprehension."""
    out, outer = set(), set()
    if isinstance(scope, COMPS):
        for g in scope.generators:
            out |= {n.id for n in ast.walk(g.target) if isinstance(n, ast.Name)}
        return out
    a = scope.args
    out |= {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg] if x is not None}

    def go(n):
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            outer.update(n.names)
        out.update(names_of(n))
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            for d in n.decorator_list:
                go(d)
        elif isinstance(n, COMPS):
            for w in ast.walk(n):  # := binds in the function around the comprehension
                if isinstance(w, ast.NamedExpr):
                    out.add(w.target.id)
        elif not isinstance(n, ast.Lambda):
            for c in ast.iter_child_nodes(n):
                go(c)
    for s in scope.body if isinstance(scope.body, list) else [scope.body]:
        go(s)
    return out - outer


def unshadow(module):
    top = {x for s in module.body for x in names_of(s) if isinstance(s, (ast.FunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom))}
    if not top:
        return
    every = {n.id for n in ast.walk(module) if isinstance(n, ast.Name)} | {n.arg for n in ast.walk(module) if isinstance(n, ast.arg)} | {x for n in ast.walk(module) for x in names_of(n)}
    keys = {n.arg for n in ast.walk(module) if isinstance(n, ast.keyword)}
    shown = any(isinstance(n, ast.Attribute) and n.attr in ("__name__", "__qualname__") for n in ast.walk(module)) or any(isinstance(n, ast.Name) and n.id in ("locals", "vars", "eval", "exec") for n in ast.walk(module))
    fresh = {}

    def other(name):
        if name not in fresh:
            fresh[name] = next(x for x in (f"{name}_{'v' * i}" for i in itertools.count(1)) if x not in every)
        return fresh[name]

    def visit(n, env):
        """Rename in n. env gives the new names of the scopes around it."""
        get = lambda x: env.get(x, x)
        if isinstance(n, ast.Name):
            n.id = get(n.id)
            return
        if isinstance(n, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and n.name:
            n.name = get(n.name)
        elif isinstance(n, ast.MatchMapping) and n.rest:
            n.rest = get(n.rest)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            n.names = [get(x) for x in n.names]
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                if a.asname:
                    a.asname = get(a.asname)
                elif get(a.name) != a.name:
                    a.asname = get(a.name)
        if isinstance(n, ast.ClassDef):
            n.name = get(n.name)
            for c in [*n.decorator_list, *n.bases, *n.keywords]:
                visit(c, env)
            own = {x for s in n.body for y in ([s] if isinstance(s, (ast.FunctionDef, ast.ClassDef)) else ast.walk(s)) for x in names_of(y)}
            inner = {k: v for k, v in env.items() if k not in own}
            for s in n.body:
                # A method sees the names around the class, not those in it.
                if isinstance(s, ast.FunctionDef):
                    visit(s, env | {s.name: s.name}) if s.name not in env else method(s, env)
                else:
                    visit(s, inner)
            return
        if isinstance(n, SCOPES):
            if isinstance(n, ast.FunctionDef):
                n.name = get(n.name)
            scope(n, env)
            return
        for c in ast.iter_child_nodes(n):
            visit(c, env)

    def method(s, env):
        name = s.name
        visit(s, env)
        s.name = name

    def scope(n, env):
        mine = bound(n)
        inner = {k: v for k, v in env.items() if k not in mine}
        for x in mine & top:
            local_def = shown and not isinstance(n, (ast.Lambda, *COMPS)) and any(isinstance(s, (ast.FunctionDef, ast.ClassDef)) and s.name == x for s in ast.walk(n))
            if x not in kept and not local_def:
                inner[x] = other(x)
        if isinstance(n, COMPS):
            for i, g in enumerate(n.generators):
                visit(g.iter, env if i == 0 else inner)
                visit(g.target, inner)
                for c in g.ifs:
                    visit(c, inner)
            for f in ("elt", "key", "value"):
                if getattr(n, f, None) is not None:
                    visit(getattr(n, f), inner)
            return
        a = n.args
        for d in [*a.defaults, *(d for d in a.kw_defaults if d is not None)]:
            visit(d, env)
        for x in [*a.posonlyargs, *a.args, *a.kwonlyargs, a.vararg, a.kwarg]:
            if x is not None:
                x.arg = inner.get(x.arg, x.arg)
                if x.annotation is not None:
                    visit(x.annotation, env)
        if isinstance(n, ast.FunctionDef):
            for d in n.decorator_list:
                visit(d, env)
            if n.returns is not None:
                visit(n.returns, env)
        for s in n.body if isinstance(n.body, list) else [n.body]:
            visit(s, inner)

    # A parameter that calls name as in f(key=...) keeps its name. There the function itself gets another one.
    kept = {a.arg for n in ast.walk(module) if isinstance(n, (ast.FunctionDef, ast.Lambda)) for a in ast.walk(n.args) if isinstance(a, ast.arg)} & keys & top
    for s in module.body:
        if isinstance(s, (ast.FunctionDef, ast.ClassDef)) and s.name in kept and (shown or isinstance(s, ast.ClassDef)):
            raise Refused(s.lineno, f"a parameter with the same name as {s.name} is not supported here yet")
    visit(module, {x: other(x) for x in kept})
