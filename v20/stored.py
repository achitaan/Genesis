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
