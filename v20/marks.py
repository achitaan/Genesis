"""Attributes that a program sets on its functions, such as inner.calls = 0 in a decorator, become variables."""
import ast
import copy

from shims import shown_doc

DEF = (ast.FunctionDef, ast.AsyncFunctionDef)


def own(f):
    """The nodes of f without those of functions inside it."""
    todo = list(f.body)
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (*DEF, ast.Lambda, ast.ClassDef)):
            todo += ast.iter_child_nodes(n)


def on(n, f):
    return isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == f and not n.attr.startswith("__")


class Marks:
    def __init__(self, module):
        self.module = module
        self.top = {s.name: s for s in module.body if isinstance(s, DEF)}
        taken = [n.id for n in ast.walk(module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)] + [n.arg for n in ast.walk(module) if isinstance(n, ast.arg)]
        names = [n.name for n in ast.walk(module) if isinstance(n, (*DEF, ast.ClassDef))]
        self.sure = {n for n in names if names.count(n) == 1 and n not in taken}

    def swap(self, root, f, attrs, name, word):
        """Every f.x inside root becomes the variable name(x), declared with word (Global or Nonlocal) where it is stored."""
        for g in [n for n in ast.walk(root) if isinstance(n, DEF)]:
            kept = {n.attr for n in own(g) if on(n, f) and n.attr in attrs and not isinstance(n.ctx, ast.Load)}
            home = word is ast.Nonlocal and any(isinstance(s, DEF) and s.name == f for s in own(g))
            if kept and not home:
                g.body.insert(0, ast.copy_location(word([name(x) for x in sorted(kept)]), g))
        for n in ast.walk(root):
            if on(n, f) and n.attr in attrs:
                x = name(n.attr)
                n.__class__, n._fields = ast.Name, ast.Name._fields
                n.id = x

    def run(self):
        stored = {}
        # These are also read from functions that are only known at run time: Extras.noted_functions.
        noted = {h[0][5:] for h in getattr(self.module, "hints", ()) if h[0].startswith("note:")}
        for n in ast.walk(self.module):
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in self.sure and not isinstance(n.ctx, ast.Load) and not n.attr.startswith("__"):
                if n.attr not in noted:
                    stored.setdefault(n.value.id, set()).add(n.attr)
        if not stored:
            return
        functions = {n.name for n in ast.walk(self.module) if isinstance(n, DEF)}
        for f in [f for f in stored if f in functions]:
            home = next((d for d in self.top.values() if d.name != f and any(isinstance(n, DEF) and n.name == f for n in ast.walk(d))), None)
            if f in self.top:
                self.swap(self.module, f, stored[f], lambda x: f"{f}_{x}_fn", ast.Global)
            elif home and home.name in self.sure:
                self.decorator(home, f, stored[f])

    def docs(self):
        """f.__doc__ of a known function, also inside a decorator, is a constant."""
        if not any(isinstance(n, ast.Attribute) and n.attr == "__doc__" for n in ast.walk(self.module)):
            return

        def put(root, name, f):
            for n in ast.walk(root):
                if isinstance(n, ast.Attribute) and n.attr == "__doc__" and isinstance(n.value, ast.Name) and n.value.id == name:
                    n.__class__, n._fields, n.value, n.kind = ast.Constant, ast.Constant._fields, shown_doc(f), None
        for d in list(self.top.values()):
            inner = [s for s in d.body if isinstance(s, DEF)]
            for call, home in [(False, d)] + [(True, s) for s in inner]:
                ps = [a.arg for a in home.args.args]
                if len(ps) != 1 or d.name not in self.sure or not any(isinstance(n, ast.Attribute) and n.attr == "__doc__" and isinstance(n.value, ast.Name) and n.value.id == ps[0] for n in ast.walk(home)):
                    continue
                for g in list(self.module.body):
                    if not isinstance(g, DEF):
                        continue
                    uses = [x.func if call else x for x in g.decorator_list if isinstance(x, ast.Call) == call and isinstance(x.func if call else x, ast.Name) and (x.func if call else x).id == d.name]
                    if len(uses) != 1:
                        continue
                    new = copy.deepcopy(d)
                    new.name = uses[0].id = f"{d.name}_with_{g.name}"
                    put(new, ps[0], g)
                    self.module.body.insert(self.module.body.index(g), new)
                if not any(isinstance(n, ast.Name) and n.id == d.name for n in ast.walk(self.module)):
                    self.module.body.remove(d)
        for f in [*self.top.values(), *(c for c in self.module.body if isinstance(c, ast.ClassDef))]:
            if f.name in self.sure:
                put(self.module, f.name, f)

    def decorator(self, d, f, attrs):
        """Each function that d decorates gets a copy of d, so that its attributes are variables of the module."""
        for g in list(self.module.body):
            if not isinstance(g, DEF) or g.name not in self.sure:
                continue
            uses = [n for x in g.decorator_list for n in [x.func if isinstance(x, ast.Call) else x] if isinstance(n, ast.Name) and n.id == d.name]
            if len(uses) != 1:
                continue
            new = copy.deepcopy(d)
            new.name = uses[0].id = f"{d.name}_for_{g.name}"
            name = lambda x: f"{g.name}_{x}_fn"
            self.swap(new, f, attrs, name, ast.Global)
            self.swap(self.module, g.name, attrs, name, ast.Global)
            self.module.body.insert(self.module.body.index(g), new)
        if any(isinstance(n, ast.Name) and n.id == d.name for n in ast.walk(self.module)):
            self.swap(d, f, attrs, lambda x: f"{f}_{x}_fn", ast.Nonlocal)
        else:
            self.module.body.remove(d)


def causes(module):
    """error.__cause__ in the handler of a class that only the program itself raises: what the last raise named after from."""
    asked = [n for n in ast.walk(module) if isinstance(n, ast.Attribute) and n.attr == "__cause__"]
    if not asked:
        return
    mine = {c.name for c in ast.walk(module) if isinstance(c, ast.ClassDef)}
    handlers = [h for h in ast.walk(module) if isinstance(h, ast.ExceptHandler) and h.name]
    done, caught = set(), {}
    for h in handlers:
        inside = [n for n in asked if isinstance(n.value, ast.Name) and n.value.id == h.name and any(n is x for s in h.body for x in ast.walk(s))]
        kinds = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type]
        if inside and all(isinstance(k, ast.Name) and k.id in mine for k in kinds):
            caught[id(h)] = h
            done |= {id(n) for n in inside}
    if any(id(n) not in done for n in asked):
        return
    count = 0

    class Do(ast.NodeTransformer):
        held = {}

        def visit_Raise(self, r):
            if r.exc is None:
                return r
            again = isinstance(r.exc, ast.Name) and r.exc.id in self.held
            v = ast.Name(self.held[r.exc.id], ast.Load()) if again and r.cause is None else r.cause or ast.Constant(None)
            fix = lambda n: ast.fix_missing_locations(ast.copy_location(n, r))
            return [fix(ast.Assign([ast.Subscript(ast.Name("cause_of_", ast.Load()), ast.Constant(0), ast.Store())], v)), r]

        def visit_ExceptHandler(self, h):
            nonlocal count
            keep = self.held
            if id(h) in caught:
                count += 1
                v = f"cause_{count}_"
                self.held = {**keep, h.name: v}
            self.generic_visit(h)
            if id(h) in caught:
                for s in h.body:
                    for n in ast.walk(s):
                        if any(n is a for a in asked) and n.value.id == h.name:
                            n.__class__, n._fields, n.id = ast.Name, ast.Name._fields, v
                h.body.insert(0, ast.fix_missing_locations(ast.copy_location(ast.Assign([ast.Name(v, ast.Store())], ast.Subscript(ast.Name("cause_of_", ast.Load()), ast.Constant(0), ast.Load())), h)))
            self.held = keep
            return h
    Do().visit(module)
    first = next((i for i, s in enumerate(module.body) if not isinstance(s, (ast.Import, ast.ImportFrom)) and not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))), 0)
    module.body.insert(first, ast.fix_missing_locations(ast.copy_location(ast.parse("cause_of_ = [None]").body[0], module.body[0])))
