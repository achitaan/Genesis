"""Generators that receive values with send() or give a result to 'yield from'.

    x = yield v      becomes   yield v; x = box.value
    return r         becomes   box.result = r; return
    def f(a): ..     becomes   the generator function, and f(a) that gives an object with send() and close()
"""
import ast
import copy

from library import placed
from types_ import Refused

TEXT = '''
class Box_:
    def __init__(self):
        self.value = None
        self.result = None
class Generator_:
    def __init__(self, box_, it_): self.box_, self.it_, self.begun_, self.closed_ = box_, it_, False, False
    def __iter__(self): return self
    def __next__(self):
        if self.closed_: raise StopIteration
        self.begun_, self.box_.value = True, None
        return next(self.it_)
    def send(self, value):
        if self.closed_: raise StopIteration
        if not self.begun_ and value is not None: raise TypeError("can't send non-None value to a just-started generator")
        self.begun_, self.box_.value = True, value
        return next(self.it_)
    def close(self): self.closed_ = True
'''
DELEGATE = '''
G = X
while True:
    try: Y = G.send(box_.value)
    except StopIteration: break
    yield Y
'''
SIMPLE = '''
G = X
for Y in G: yield Y
'''


def own(f):
    """The nodes of a function without those of the functions inside it."""
    todo = list(f.body)
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Lambda)):
            todo += ast.iter_child_nodes(n)


def called(x):
    return getattr(x.func, "id", getattr(x.func, "attr", None)) if isinstance(x, ast.Call) else None


def generators(module):
    sends = any(isinstance(n, ast.Attribute) and n.attr == "send" for n in ast.walk(module))
    funs = {}
    for f in ast.walk(module):
        if isinstance(f, ast.FunctionDef):
            nodes = list(own(f))
            if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in nodes):
                funs[f] = nodes
    if any(h[0] == "send() on any generator" for h in getattr(module, "hints", ())):
        none = [n for n in ast.walk(module) if isinstance(n, ast.Call) and ast.unparse(n) in ("iter(())", "iter([])")]
        if none:
            f = placed(ast.parse("def no_items_():\n for x_ in ():\n  yield x_").body[0], none[0])
            module.body.insert(next((i for i, s in enumerate(module.body) if isinstance(s, (ast.FunctionDef, ast.ClassDef))), 0), f)
            funs[f] = list(own(f))
            for n in none:
                n.func, n.args = placed(ast.Name("no_items_", ast.Load()), n), []
        picked = {f: nodes for f, nodes in funs.items() if not f.decorator_list}  # one name holds generators of several kinds
    else:
        picked = {}
    used = lambda nodes, kind: {id(s.value) for n in nodes for s in [n] if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Return)) and isinstance(n.value, kind)}
    names = {f.name for f in picked}
    while True:
        before = len(picked)
        for f, nodes in funs.items():
            plain = {id(n.value) for n in nodes if isinstance(n, ast.Expr)}
            if f not in picked and (sends and any(isinstance(n, ast.Yield) and id(n) not in plain for n in nodes)
                                    or any(isinstance(n, ast.Return) and n.value is not None and not (isinstance(n.value, ast.Constant) and n.value.value is None) for n in nodes)
                                    or any(isinstance(n, ast.YieldFrom) and (id(n) not in plain or called(n.value) in names) for n in nodes)):
                picked[f] = nodes
                names.add(f.name)
        if len(picked) == before:
            break
    if not picked:
        return
    closes = any(isinstance(n, ast.Attribute) and n.attr in ("close", "throw") for n in ast.walk(module))
    count = 0

    def cut(body, f):
        """The statements of a generator with every use of a yielded value written out."""
        nonlocal count
        out = []
        for s in body:
            if isinstance(s, (ast.FunctionDef, ast.ClassDef)):
                out.append(s)
                continue
            for name in ("body", "orelse", "finalbody"):
                if getattr(s, name, None):
                    setattr(s, name, cut(getattr(s, name), f))
            for h in [*getattr(s, "handlers", ()), *getattr(s, "cases", ())]:
                h.body = cut(h.body, f)
            if isinstance(s, ast.While) and any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(s.test)):
                if s.orelse:
                    raise Refused(s.lineno, "this use of the value of yield is not supported yet")
                s.body = cut(lines("if X: pass\nelse: break", s, X=s.test), f) + s.body
                s.test = ast.copy_location(ast.Constant(True), s)
            v = getattr(s, "value", None)
            # total += (yield x) + 1, print((yield)): the yield first, where nothing else runs before it.
            if isinstance(s, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Expr, ast.Return, ast.If)) and not isinstance(v, (ast.Yield, ast.YieldFrom)):
                part = "test" if isinstance(s, ast.If) else "value"
                inside = [n for n in ast.walk(getattr(s, part)) if isinstance(n, (ast.Yield, ast.YieldFrom))] if getattr(s, part, None) is not None else []
                if inside:
                    y = inside[0]
                    seen = [n for n in ast.walk(getattr(s, part)) if isinstance(n, (ast.Call, ast.Attribute, ast.Subscript, ast.Name, ast.BoolOp, ast.IfExp, ast.comprehension)) and not any(n is m for m in ast.walk(y))]
                    first = [n for n in seen if (n.lineno, n.col_offset) < (y.lineno, y.col_offset) and not any(m is y for m in ast.walk(n))] if len(inside) == 1 else [y]
                    if any(isinstance(n, (ast.Call, ast.Attribute, ast.Subscript)) or isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in dir(__builtins__) and n.id not in __builtins__ for n in first) or any(isinstance(n, (ast.BoolOp, ast.IfExp, ast.comprehension)) for n in seen):
                        raise Refused(s.lineno, "this use of the value of yield is not supported yet")
                    count += 1
                    t = f"got{count}_"

                    class Put(ast.NodeTransformer):
                        def generic_visit(self, n):
                            return ast.copy_location(ast.Name(t, ast.Load()), n) if n is y else super().generic_visit(n)
                    setattr(s, part, Put().visit(getattr(s, part)))
                    out += cut([ast.copy_location(ast.Assign([ast.copy_location(ast.Name(t, ast.Store()), s)], y), s), s], f)
                    continue
            if isinstance(s, ast.Return) and isinstance(v, (ast.Yield, ast.YieldFrom)):
                count += 1
                t = f"got{count}_"
                out += cut([ast.copy_location(ast.Assign([ast.copy_location(ast.Name(t, ast.Store()), s)], v), s), ast.copy_location(ast.Return(ast.copy_location(ast.Name(t, ast.Load()), s)), s)], f)
                continue
            if isinstance(s, ast.Return) and v is not None:
                out += lines("box_.result = X\nreturn", s, X=v)
            elif isinstance(v, ast.Yield) and not isinstance(s, ast.Expr):
                out.append(ast.copy_location(ast.Expr(v), s))
                s.value = lines("box_.value", s)[0].value
                out.append(s)
            elif isinstance(v, ast.YieldFrom) and (called(v.value) in names or not isinstance(s, ast.Expr)):
                count += 1
                g, y = f"inner{count}_", f"item{count}_"
                known = called(v.value) in names
                if not known and not isinstance(s, ast.Expr):
                    raise Refused(s.lineno, "the value of this 'yield from' is not supported yet")
                if sends:
                    out += lines("box_.value = None", s)
                out += lines(DELEGATE if sends else SIMPLE, s, X=v.value, G=g, Y=y)
                if not isinstance(s, ast.Expr):
                    s.value = lines(f"{g}.box_.result", s)[0].value
                    out.append(s)
            else:
                out.append(s)
        return out

    def lines(text, at, X=None, **names_):
        body = ast.parse(text).body

        class Put(ast.NodeTransformer):
            def visit_Name(self, n):
                if n.id == "X" and X is not None:
                    return X
                n.id = names_.get(n.id, n.id)
                return n
        return [placed(Put().visit(s), at) for s in body]

    kinds = []
    for home in list(ast.walk(module)):
        body = getattr(home, "body", None)
        if not isinstance(body, list):
            continue
        for f in list(body):
            if f not in picked:
                continue
            if closes and any(isinstance(t, (ast.Try, ast.With)) and any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(t)) for t in picked[f]):
                raise Refused(f.lineno, "close() and throw() on a generator with 'try' or 'with' around a yield are not supported yet")
            if f.args.vararg or f.args.kwarg or f.args.kwonlyargs or any(d for d in f.decorator_list if ast.unparse(d) not in ("staticmethod",)):
                raise Refused(f.lineno, "these parameters or decorators of a generator that gives a result are not supported yet")
            k = len(kinds) + 1
            kinds.append(k)
            work = copy.copy(f)
            work.name, work.args = f"{f.name}_run{k}_", copy.deepcopy(f.args)
            method = isinstance(home, ast.ClassDef) and not f.decorator_list
            work.args.args.insert(1 if method else 0, placed(ast.arg("box_"), f))
            work.args.defaults, work.returns = [], None
            work.body = cut(f.body, f)
            ps = [a.arg for a in f.args.posonlyargs + f.args.args]
            head = f"{ps[0]}.{work.name}" if method else f"{home.name}.{work.name}" if isinstance(home, ast.ClassDef) else work.name
            f.body = lines(f"box_ = Box_{k}_()\nreturn Generator_{k}_(box_, {head}({', '.join(['box_'] + ps[method:])}))", f)
            f.returns = None
            body.insert(body.index(f), work)
    results = []
    for t in ast.walk(module):
        for h in list(getattr(t, "handlers", ())):
            reads = [n for s in h.body for n in ast.walk(s) if isinstance(n, ast.Attribute) and n.attr == "value" and isinstance(n.value, ast.Name) and n.value.id == h.name]
            if reads and h.type is not None and ast.unparse(h.type) == "StopIteration":
                # except StopIteration as e: e.value is the result of the generator.
                results = kinds
                for k in kinds:
                    one = copy.deepcopy(h)
                    one.type.id = f"Result_{k}_"
                    t.handlers.insert(t.handlers.index(h), one)

                class NoValue(ast.NodeTransformer):
                    def visit_Attribute(self, n):
                        self.generic_visit(n)
                        return ast.copy_location(ast.Constant(None), n) if n in reads else n
                h.body = [NoValue().visit(s) for s in h.body]
    for k in reversed(kinds):
        text = TEXT
        if k in results:
            text = text.replace("return next(self.it_)", f"try: return next(self.it_)\n        except StopIteration: raise Result_{k}_(self.box_.result) from None")
            text += "class Result_(StopIteration):\n    def __init__(self, value):\n        super().__init__(value)\n        self.value = value\n"
        for c in reversed(ast.parse(text).body):
            c.name += f"{k}_"
            at = next((i for i, s in enumerate(module.body) if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) and not (isinstance(s, ast.ImportFrom) and s.module == "__future__")), 0)
            module.body.insert(at, placed(c, module.body[at]))
