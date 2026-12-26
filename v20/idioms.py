"""Common Python idioms written out in plainer Python, before anything else looks at the program.

This covers functools.singledispatch, tables made from globals(), and fnmatch.
"""
import ast
import copy

from classes import at, stmts

FNMATCH = """
def f(name, pat):
    items = []
    i = 0
    n = len(pat)
    while i < n:
        c = pat[i]
        i += 1
        if c == '*':
            if not items or items[-1][0] != 0: items.append((0, '', False))
        elif c == '?': items.append((1, '', False))
        elif c == '[':
            j = i
            if j < n and pat[j] == '!': j += 1
            if j < n and pat[j] == ']': j += 1
            while j < n and pat[j] != ']': j += 1
            if j >= n: items.append((2, '[', False))
            else:
                part = pat[i:j]
                i = j + 1
                no = part[0] == '!'
                if no: part = part[1:]
                items.append((3, part, no))
        else: items.append((2, c, False))
    def one(kind, text, no, c):
        if kind == 1: return True
        if kind == 2: return c == text
        k = 0
        hit = False
        while k < len(text):
            if k + 2 < len(text) and text[k + 1] == '-':
                if text[k] <= c <= text[k + 2]: hit = True
                k += 3
            else:
                if text[k] == c: hit = True
                k += 1
        return hit != no
    s = 0
    p = 0
    star = -1
    back = 0
    while s < len(name):
        if p < len(items) and items[p][0] != 0 and one(items[p][0], items[p][1], items[p][2], name[s]):
            s += 1
            p += 1
        elif p < len(items) and items[p][0] == 0:
            star = p
            back = s
            p += 1
        elif star >= 0:
            back += 1
            s = back
            p = star + 1
        else: return False
    while p < len(items) and items[p][0] == 0: p += 1
    return p == len(items)
"""

# The compiler's own names of library classes that isinstance() can ask for.
LIBRARY = {"datetime.date": "date$", "datetime.datetime": "datetime$", "datetime.timedelta": "timedelta$", "decimal.Decimal": "Decimal", "fractions.Fraction": "Fraction"}


def proxies(tree):
    """MappingProxyType(d) shows d itself; it is left alone where the program might test that writing to it fails."""
    names = {a.asname or a.name for s in ast.walk(tree) if isinstance(s, ast.ImportFrom) and s.module == "types" for a in s.names if a.name == "MappingProxyType"}
    mine = lambda f: isinstance(f, ast.Name) and f.id in names or ast.unparse(f) == "types.MappingProxyType"
    if any(isinstance(n, ast.ExceptHandler) and (n.type is None or any(isinstance(x, ast.Name) and x.id in ("TypeError", "Exception", "BaseException") for x in ast.walk(n.type))) for n in ast.walk(tree)):
        return

    class Do(ast.NodeTransformer):
        def visit_Call(self, n):
            self.generic_visit(n)
            return n.args[0] if mine(n.func) and len(n.args) == 1 else n

        def visit_Name(self, n):
            return at(ast.Name("dict", n.ctx), n) if mine(n) else n

        def visit_Attribute(self, n):
            self.generic_visit(n)
            return at(ast.Name("dict", n.ctx), n) if mine(n) else n

        def visit_ImportFrom(self, n):
            if n.module == "types":
                n.names = [a for a in n.names if a.name != "MappingProxyType"]
            return n if n.names else None
    Do().visit(tree)


def partials(tree):
    """report = partial(print, "line", 3), where report is only called: each call names print and the values, kept from here."""
    names = {a.asname or a.name for s in ast.walk(tree) if isinstance(s, ast.ImportFrom) and s.module == "functools" for a in s.names if a.name == "partial"}
    modules = {a.asname or a.name for s in ast.walk(tree) if isinstance(s, ast.Import) for a in s.names}
    stores = [n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)] + [n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)] + [n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
    calls = {id(n.func): n for n in ast.walk(tree) if isinstance(n, ast.Call)}
    for body in [b for n in ast.walk(tree) for f in ("body", "orelse", "finalbody") if isinstance(b := getattr(n, f, None), list)]:
        for s in body[:]:
            if not (isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and isinstance(p := s.value, ast.Call) and p.args and (isinstance(p.func, ast.Name) and p.func.id in names or ast.unparse(p.func) == "functools.partial")):
                continue
            k, f = s.targets[0].id, p.args[0]
            uses = [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == k and isinstance(n.ctx, ast.Load)]
            f, whole = (f.value, f) if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in modules else (f, f)
            if stores.count(k) != 1 or not isinstance(f, ast.Name) or stores.count(f.id) > 1 or any(id(n) not in calls for n in uses) or any(isinstance(a, ast.Starred) for a in p.args) or any(w.arg is None for w in p.keywords):
                continue
            if any(isinstance(n, ast.Name) and n.id == f.id and not isinstance(n.ctx, ast.Load) or isinstance(n, ast.arg) and n.arg == f.id for n in ast.walk(tree)):
                continue
            new = []

            def keep(x, i):
                if isinstance(x, ast.Constant):
                    return x
                new.append(at(ast.Assign([ast.Name(f"{k}{i}$", ast.Store())], x), s))
                return at(ast.Name(f"{k}{i}$", ast.Load()), x)
            args = [keep(x, i) for i, x in enumerate(p.args[1:])]
            named = [ast.keyword(w.arg, keep(w.value, f"_{w.arg}")) for w in p.keywords]
            for n in uses:
                c = calls[id(n)]
                c.func = at(copy.deepcopy(whole), n)
                c.args = [at(copy.deepcopy(x), n) for x in args] + c.args
                c.keywords = [at(copy.deepcopy(w), n) for w in named if w.arg not in {v.arg for v in c.keywords}] + c.keywords
            i = next(i for i, x in enumerate(body) if x is s)
            body[i : i + 1] = new or [at(ast.Pass(), s)]


def plain_classes(tree):
    """class Symbol(str): an object that holds the text and is used as text, like a member of a StrEnum."""
    tree.plain_classes = {"str": [], "int": []}
    for c in tree.body:
        if not (isinstance(c, ast.ClassDef) and len(c.bases) == 1 and isinstance(c.bases[0], ast.Name) and c.bases[0].id in ("str", "int") and not c.keywords and not c.decorator_list):
            continue
        kind = c.bases[0].id
        methods = [s for s in c.body if isinstance(s, ast.FunctionDef)]
        others = [s for s in c.body if s not in methods and not isinstance(s, ast.Pass) and not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) and not (isinstance(s, ast.Assign) and ast.unparse(s.targets[0]) == "__slots__")]
        names = {m.name for m in methods}
        if others or names & {"__init__", "__new__"} or any(m.decorator_list for m in methods) or any(isinstance(b, ast.Name) and b.id == c.name for d in tree.body if isinstance(d, ast.ClassDef) for b in d.bases):
            continue

        class Do(ast.NodeTransformer):
            """self stands for the text, except where one of the class's own methods is used."""
            def visit_Attribute(self, n):
                if isinstance(n.value, ast.Name) and n.value.id == this and n.attr in names:
                    return n
                return self.generic_visit(n)

            def visit_Name(self, n):
                return at(ast.Attribute(n, "value", ast.Load()), n) if n.id == this and isinstance(n.ctx, ast.Load) else n
        for m in methods:
            this = m.args.args[0].arg if m.args.args else ""
            m.body = [Do().visit(s) for s in m.body]
        other = f"(o.value if isinstance(o, {c.name}) else o)"
        both = {"__eq__": "==", "__lt__": "<", "__le__": "<=", "__gt__": ">", "__ge__": ">="}
        text = f"def __init__(self, value{'' if kind == 'str' else '=0'}):\n self.value = {kind}(value)\ndef __hash__(self): return self.value\ndef __str__(self): return str(self.value)\ndef __repr__(self): return repr(self.value)\n"
        text += "".join(f"def {m}(self, o): return self.value {op} {other}\n" for m, op in both.items())
        ops = {"add": "+", "mul": "*"} if kind == "str" else {"add": "+", "sub": "-", "mul": "*", "floordiv": "//", "mod": "%", "truediv": "/"}
        for m, op in ops.items():
            text += f"def __{m}__(self, o): return self.value {op} {other}\ndef __r{m}__(self, o): return o {op} self.value\n"
        c.body = methods + [m for m in stmts(text, c) if m.name not in names]
        c.bases, c.plain = [], kind
        tree.plain_classes[kind].append(c.name)


class Idioms:
    def __init__(self, module):
        self.module, self.mods, self.froms = module, {}, {}
        for s in ast.walk(module):
            if isinstance(s, ast.Import):
                self.mods.update({a.asname or a.name: a.name for a in s.names})
            elif isinstance(s, ast.ImportFrom):
                self.froms.update({a.asname or a.name: f"{s.module}.{a.name}" for a in s.names})

    def full(self, n):
        if isinstance(n, ast.Name):
            return self.froms.get(n.id)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in self.mods:
            return f"{self.mods[n.value.id]}.{n.attr}"
        return None

    def run(self):
        self.single_dispatch(self.module, False)
        for c in self.module.body:
            if isinstance(c, ast.ClassDef):
                self.single_dispatch(c, True)
        self.global_tables()
        self.fnmatch()
        proxies(self.module)
        plain_classes(self.module)
        partials(self.module)

    def drop(self, module):
        """Remove the import of a module that is no longer used."""
        for s in self.module.body[:]:
            if isinstance(s, ast.Import):
                s.names = [a for a in s.names if a.name != module]
            if isinstance(s, ast.ImportFrom) and s.module == module or isinstance(s, ast.Import) and not s.names:
                self.module.body.remove(s)

    # ----- functools.singledispatch and singledispatchmethod -----
    def single_dispatch(self, scope, method):
        """The function chosen by the class of its first argument becomes a chain of isinstance tests."""
        want = "functools.singledispatchmethod" if method else "functools.singledispatch"
        classes = {c.name: c for c in self.module.body if isinstance(c, ast.ClassDef)}

        def bases(n):
            c = classes.get(n)
            return {n} | {x for b in (c.bases if c else []) if isinstance(b, ast.Name) for x in bases(b.id)} | ({"int"} if n == "bool" else set())
        for f in [s for s in scope.body if isinstance(s, ast.FunctionDef) and [self.full(d) for d in s.decorator_list] == [want]]:
            found, gone = [], []
            for s in scope.body:
                if not isinstance(s, ast.FunctionDef):
                    continue
                kinds, plain = [], True
                for d in s.decorator_list:
                    head = d.func if isinstance(d, ast.Call) else d
                    if not (isinstance(head, ast.Attribute) and head.attr == "register" and isinstance(head.value, ast.Name) and head.value.id == f.name):
                        plain = False
                    elif isinstance(d, ast.Call):
                        kinds += d.args
                    else:
                        ps = s.args.posonlyargs + s.args.args
                        kinds.append(ps[method].annotation if len(ps) > method else None)
                if not s.decorator_list or not plain:
                    continue
                kinds = [ast.Name("NoneType", ast.Load()) if k is not None and ast.unparse(k) in ("type(None)", "None", "types.NoneType") else k for k in kinds]
                kinds = [k for x in kinds for k in (x.elts if isinstance(x, ast.Tuple) else self.parts(x))]
                if not all(isinstance(k, ast.Name) for k in kinds):
                    return
                found.append((s, [k.id for k in kinds]))
                gone.append(s)
            if not found:
                continue
            ps = [a.arg for a in f.args.posonlyargs + f.args.args]
            if f.args.vararg or f.args.kwarg or f.args.kwonlyargs or len(ps) <= method:
                return
            f.decorator_list, body = [], []
            tests = []
            for i, (s, kinds) in enumerate(found):
                s.name, s.decorator_list = f"{f.name}_for_{'_'.join(kinds).lower()}_{i}", []
                tests += [(k, s) for k in kinds]
            # The most specific class comes first, and a later function replaces an earlier one for the same class.
            tests = {k: s for k, s in tests}
            for k in sorted(tests, key=lambda k: -len(bases(k)) - (k == "bool") * 0.5):
                call = f"{ps[0] + '.' if method else ''}{tests[k].name}({', '.join(ps[method:])})"
                test = stmts(f"if {ps[method]} is None: return {call}" if k == "NoneType" else f"if isinstance({ps[method]}, {k}): return {call}", f)
                if k != "NoneType":
                    test[0].test.args[1].id = LIBRARY.get(self.full(test[0].test.args[1]), k)
                body += test
            f.body = body + f.body
            at_ = scope.body.index(f)
            for s in gone:
                scope.body.remove(s)
            scope.body[at_:at_] = gone

    @staticmethod
    def parts(x):
        """The classes in an annotation such as int | str, or Union text in quotes."""
        if isinstance(x, ast.Constant) and isinstance(x.value, str):
            x = ast.copy_location(ast.parse(x.value, mode="eval").body, x)
        if isinstance(x, ast.BinOp) and isinstance(x.op, ast.BitOr):
            return Idioms.parts(x.left) + Idioms.parts(x.right)
        return [x]

    # ----- globals() -----
    def global_tables(self):
        """{n: f for n, f in globals().items() if n.startswith("cmd_")}: the names are known, so the table is written out."""
        for i, s in enumerate(self.module.body):
            names = {}
            for t in self.module.body[:i]:
                if isinstance(t, (ast.FunctionDef, ast.ClassDef)):
                    names[t.name] = t
            for n in ast.walk(s) if not isinstance(s, (ast.FunctionDef, ast.ClassDef)) else ():
                if isinstance(n, ast.DictComp) and len(n.generators) == 1:
                    self.table(n, names)
        class Do(ast.NodeTransformer):
            def visit_Subscript(self, n):
                self.generic_visit(n)
                if ast.unparse(n.value) == "globals()" and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str) and n.slice.value.isidentifier():
                    return ast.copy_location(ast.Name(n.slice.value, n.ctx), n)
                return n
        Do().visit(self.module)

    def table(self, n, names):
        g = n.generators[0]
        source = ast.unparse(g.iter).removeprefix("list(").removesuffix(")").removeprefix("dict(").removesuffix(".copy()")
        if source.rstrip(")") + ")" not in ("globals().items()", "vars().items()") or not (isinstance(g.target, ast.Tuple) and len(g.target.elts) == 2 and all(isinstance(x, ast.Name) for x in g.target.elts)):
            return
        key, value = (x.id for x in g.target.elts)
        code = [compile(ast.Expression(ast.fix_missing_locations(copy.deepcopy(x))), "", "eval") for x in (*g.ifs, n.key)]
        keys, values = [], []
        for name, f in names.items():
            known = {key: name, "callable": callable, "len": len, "isinstance": lambda *a: True, "str": str, value: lambda: None, "__builtins__": {}}
            try:
                if not all(eval(c, known) for c in code[:-1]):
                    continue
                k = eval(code[-1], known)
            except Exception:
                return
            if not isinstance(k, str):
                return

            class Put(ast.NodeTransformer):
                def visit_Name(self, x):
                    return ast.copy_location(ast.Name(name, ast.Load()), x) if x.id == value else ast.copy_location(ast.Constant(name), x) if x.id == key else x
            keys.append(ast.copy_location(ast.Constant(k), n))
            values.append(Put().visit(copy.deepcopy(n.value)))
        if keys:
            n.__class__, n._fields, n.keys, n.values = ast.Dict, ast.Dict._fields, keys, values

    # ----- fnmatch -----
    def fnmatch(self):
        this, used = self, []

        class Do(ast.NodeTransformer):
            def visit_Call(self, n):
                self.generic_visit(n)
                m = this.full(n.func)
                if m in ("fnmatch.fnmatch", "fnmatch.fnmatchcase") and len(n.args) == 2:
                    used.append(n)
                    n.func = at(ast.Name("fnmatch_", ast.Load()), n)
                elif m == "fnmatch.filter" and len(n.args) == 2:
                    used.append(n)
                    return stmts("[x_ for x_ in XS if fnmatch_(x_, P)]", n, XS=n.args[0], P=n.args[1])[0].value
                return n
        Do().visit(self.module)
        if not used:
            return
        f = stmts(FNMATCH.strip().replace("def f", "def fnmatch_"), self.module.body[0])
        i = next(i for i, s in enumerate(self.module.body) if not isinstance(s, (ast.Import, ast.ImportFrom)) and not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)))
        self.module.body[i:i] = f
        if not any((this.full(x) or "").startswith("fnmatch.") for x in ast.walk(self.module) if isinstance(x, ast.expr)):
            self.drop("fnmatch")


def signatures(tree):
    """len(inspect.signature(f).parameters) of a function in the module, once decorators have been written out."""
    funs = {f.name: f for f in tree.module.body if isinstance(f, ast.FunctionDef)}

    class Do(ast.NodeTransformer):
        def visit_Call(self, n):
            self.generic_visit(n)
            if ast.unparse(n.func) == "len" and len(n.args) == 1 and isinstance(x := n.args[0], ast.Attribute) and x.attr == "parameters" and isinstance(x.value, ast.Call) and tree.d.full(x.value.func) == "inspect.signature":
                f = x.value.args[0]
                if isinstance(f, ast.Name) and f.id in funs:
                    a = funs[f.id].args
                    return at(ast.Constant(len(a.posonlyargs + a.args + a.kwonlyargs) + bool(a.vararg) + bool(a.kwarg)), n)
            return n
    Do().visit(tree.module)
    if not any((tree.d.full(x) or "").startswith("inspect.") for x in ast.walk(tree.module) if isinstance(x, (ast.Name, ast.Attribute)) and isinstance(x.ctx, ast.Load)):
        for s in tree.module.body[:]:
            if isinstance(s, ast.Import):
                s.names = [a for a in s.names if a.name != "inspect"]
            if isinstance(s, ast.ImportFrom) and s.module == "inspect" or isinstance(s, ast.Import) and not s.names:
                tree.module.body.remove(s)
