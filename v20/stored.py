"""Marks the expressions whose value is stored in a collection or an object, where an iterator can outlive the variables that it uses."""
import ast

INTO = {"append", "appendleft", "insert", "add", "setdefault", "put", "put_nowait"}


def mark(module, classes):
    """classes: the names of classes whose fields come straight from the arguments."""
    names = lambda t: isinstance(t, ast.Name)

    def kept(x):
        if isinstance(x, ast.IfExp):
            kept(x.body), kept(x.orelse)
        elif isinstance(x, ast.BoolOp):
            for y in x.values:
                kept(y)
        elif isinstance(x, (ast.GeneratorExp, ast.Call, ast.Name)):
            x.stored = True
    inline = set()
    for n in ast.walk(module):
        if isinstance(n, ast.Assign) and isinstance(n.value, (ast.Tuple, ast.List)) and all(isinstance(t, (ast.Tuple, ast.List)) and len(t.elts) == len(n.value.elts) and all(map(names, t.elts)) for t in n.targets):
            inline.add(id(n.value))  # a, b = iter(x), iter(y)
    for n in ast.walk(module):
        if isinstance(n, (ast.List, ast.Tuple, ast.Set)) and isinstance(getattr(n, "ctx", ast.Load()), ast.Load) and id(n) not in inline:
            for x in n.elts:
                kept(x)
        elif isinstance(n, ast.Dict):
            for x in n.values:
                kept(x)
        elif isinstance(n, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
            kept(n.elt)
        elif isinstance(n, ast.DictComp):
            kept(n.value)
        elif isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
            if any(isinstance(t, (ast.Attribute, ast.Subscript)) for t in (n.targets if isinstance(n, ast.Assign) else [n.target])):
                kept(n.value)
        elif isinstance(n, ast.Call):
            if isinstance(n.func, ast.Attribute) and n.func.attr in INTO or isinstance(n.func, ast.Name) and n.func.id in classes:
                for x in [*n.args, *(k.value for k in n.keywords)]:
                    kept(x)
        if isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            # Its variables end with each item.
            own = {x.id for c in n.generators for x in ast.walk(c.target) if isinstance(x, ast.Name)}
            for g in ast.walk(n):
                if isinstance(g, ast.GeneratorExp) and g is not n and own & {x.id for x in ast.walk(g) if isinstance(x, ast.Name)} - {x.id for x in ast.walk(g.generators[0].iter) if isinstance(x, ast.Name)}:
                    g.nested = True


VIEWS = {"values", "keys", "items"}


def views(module):
    """Marks d.values() where it is kept or read more than once: there an iterator would run out."""
    up = {id(c): n for n in ast.walk(module) for c in ast.iter_child_nodes(n)}
    funs = {}
    for n in ast.walk(module):
        if isinstance(n, ast.FunctionDef):
            owner = up.get(id(n))
            funs.setdefault(owner.name if n.name == "__init__" and isinstance(owner, ast.ClassDef) else n.name, []).append((n, isinstance(owner, ast.ClassDef) and "staticmethod" not in map(ast.unparse, n.decorator_list)))
    classes = {n.name for n in ast.walk(module) if isinstance(n, ast.ClassDef)}

    def once(x):
        """Whether the value of x is read right there, and only once."""
        p = up.get(id(x))
        if isinstance(p, ast.IfExp):
            return p.test is not x and once(p)
        if isinstance(p, ast.keyword):
            call = up.get(id(p))
            return isinstance(call, ast.Call) and passed(call, p.arg)
        if isinstance(p, ast.Call):
            return p.func is x or passed(p, p.args.index(x))
        return not isinstance(p, (ast.Return, ast.Yield, ast.Assign, ast.AnnAssign, ast.NamedExpr, ast.List, ast.Tuple, ast.Set, ast.Dict, ast.Lambda, ast.BoolOp)) and not (isinstance(p, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)))

    def passed(call, which):
        name = getattr(call.func, "id", getattr(call.func, "attr", None))
        if name in classes and name not in funs:
            return False
        for f, bound in funs.get(name, ()):
            ps = [a.arg for a in f.args.posonlyargs + f.args.args][bound:]
            k = which if isinstance(which, str) else ps[which] if which < len(ps) else None
            uses = [n for n in ast.walk(f) if isinstance(n, ast.Name) and n.id == k and isinstance(n.ctx, ast.Load)]
            if len(uses) != 1:
                return False
            y, n = uses[0], uses[0]
            while n is not f and n is not None:
                m = up.get(id(n))
                if isinstance(m, (ast.While, ast.Lambda)) or isinstance(m, ast.For) and n is not m.iter or isinstance(m, ast.FunctionDef) and m is not f or isinstance(m, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) and n is not m.generators[0]:
                    return False
                n = m
            p = up.get(id(y))
            if not (isinstance(p, (ast.For, ast.comprehension, ast.Starred, ast.YieldFrom)) or isinstance(p, ast.Call) and y in p.args and not isinstance(p.func, ast.Attribute) and p.func.id not in classes and p.func.id not in funs):
                return False
        return bool(funs.get(name)) or isinstance(call.func, ast.Attribute) and name not in INTO or isinstance(call.func, ast.Name) and name in dir(__import__("builtins"))
    for n in ast.walk(module):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in VIEWS and not n.args and not n.keywords and not once(n):
            n.kept_view = True
