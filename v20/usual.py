"""Common steps of scripts that mean little to a compiled program, or that have a plainer form with the same meaning.

- settings of the interpreter that change nothing here: sys.dont_write_bytecode, csv.field_size_limit()
- the encoding of file names, which is always UTF-8 here
- f(*NAME) and f(**NAME) with a constant of the program
- several names given at once in the body of a class
- a regular expression put together from constants
"""
import ast
import copy
import re

SAME = {"sys.getfilesystemencoding": "utf-8", "sys.getfilesystemencodeerrors": "surrogateescape", "sys.getdefaultencoding": "utf-8"}
PATTERNS = {f"re.{f}" for f in ("compile", "match", "fullmatch", "search", "findall", "finditer", "split", "sub", "subn")}
FILE_NAMES = {"os.fsencode": "encode", "os.fsdecode": "decode"}


def constant(n):
    return isinstance(n, ast.Constant) or isinstance(n, ast.UnaryOp) and isinstance(n.operand, ast.Constant)


class Usual(ast.NodeTransformer):
    def __init__(self, module):
        self.module, self.mods, self.froms = module, {}, {}
        for s in ast.walk(module):
            if isinstance(s, ast.Import):
                self.mods.update({a.asname or a.name.split(".")[0]: a.name if a.asname else a.name.split(".")[0] for a in s.names})
            elif isinstance(s, ast.ImportFrom) and not s.level:
                self.froms.update({a.asname or a.name: f"{s.module}.{a.name}" for a in s.names})
        stored = {}
        for n in ast.walk(module):
            for name in [n.id] if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) else [n.arg] if isinstance(n, ast.arg) else [n.name] if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.ExceptHandler)) and n.name else n.names if isinstance(n, (ast.Global, ast.Nonlocal)) else ():
                stored[name] = stored.get(name, 0) + 1
        self.stored = stored
        # Constants of the program that are given once and cannot change.
        self.fixed = {}
        for s in module.body:
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and stored[s.targets[0].id] == 1:
                v = s.value
                if isinstance(v, ast.Tuple) and all(map(constant, v.elts)):
                    self.fixed[s.targets[0].id] = v
                elif isinstance(v, ast.Dict) and v.keys and all(isinstance(k, ast.Constant) and isinstance(k.value, str) and k.value.isidentifier() for k in v.keys) and all(map(constant, v.values)) and self.only_spread(s.targets[0].id):
                    self.fixed[s.targets[0].id] = v

        self.texts = {s.targets[0].id: s.value for s in module.body if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and stored[s.targets[0].id] == 1}

    def known(self, n, busy=()):
        """The value of an expression made of constant texts, whole numbers and lists of these. LookupError if it is something else."""
        value = lambda x: self.known(x, busy)
        if isinstance(n, ast.Constant) and type(n.value) in (str, int):
            return n.value
        if isinstance(n, ast.Name) and n.id in self.texts and n.id not in busy:
            x = self.known(self.texts[n.id], (*busy, n.id))
            if isinstance(x, list):  # the program may change it
                raise LookupError
            return x
        if isinstance(n, (ast.List, ast.Tuple)):
            return (list if isinstance(n, ast.List) else tuple)(map(value, n.elts))
        if isinstance(n, ast.JoinedStr):
            return "".join(str(value(x.value)) if isinstance(x, ast.FormattedValue) and x.conversion == -1 and x.format_spec is None else value(x) for x in n.values)
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Mult, ast.Mod)):
            a, b = value(n.left), value(n.right)
            if isinstance(n.op, ast.Mult) and max([x for x in (a, b) if type(x) is int], default=0) > 1000 or isinstance(n.op, ast.Mod) and not isinstance(a, str):
                raise LookupError
            return a + b if isinstance(n.op, ast.Add) else a * b if isinstance(n.op, ast.Mult) else a % b
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("join", "format") and not any(isinstance(a, ast.Starred) for a in n.args) and not any(k.arg is None for k in n.keywords):
            x = value(n.func.value)
            if isinstance(x, str):
                return getattr(x, n.func.attr)(*map(value, n.args), **{k.arg: value(k.value) for k in n.keywords})
        if isinstance(n, ast.Call) and self.full(n.func) == "re.escape" and len(n.args) == 1 and not n.keywords:
            return re.escape(value(n.args[0]))
        raise LookupError

    def only_spread(self, name):
        """A dictionary that is used in no other way than **NAME stays as it is."""
        uses = sum(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Load) for n in ast.walk(self.module))
        return uses == sum(k.arg is None and isinstance(k.value, ast.Name) and k.value.id == name for n in ast.walk(self.module) if isinstance(n, ast.Call) for k in n.keywords)

    def full(self, n):
        if isinstance(n, ast.Name):
            return self.froms.get(n.id) if n.id not in self.stored else None
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id not in self.stored:
            return f"{self.mods.get(n.value.id)}.{n.attr}"
        return None

    def run(self):
        self.visit(self.module)

    def at(self, new, old):
        for n in ast.walk(new):
            if "lineno" in n._attributes and not hasattr(n, "lineno"):
                ast.copy_location(n, old)
        return new

    def visit_Assign(self, s):
        if len(s.targets) == 1 and self.full(s.targets[0]) == "sys.dont_write_bytecode" and constant(s.value):
            return self.at(ast.Pass(), s)
        return self.generic_visit(s)

    def visit_Expr(self, s):
        v = s.value
        if isinstance(v, ast.Call) and self.full(v.func) == "csv.field_size_limit" and len(v.args) == 1 and not v.keywords and not any(isinstance(n, ast.Call) and not (isinstance(n.func, ast.Name) and n.func.id in ("len", "max", "min", "int")) for n in ast.walk(v.args[0])):
            return self.at(ast.Pass(), s)
        return self.generic_visit(s)

    def visit_ClassDef(self, c):
        body = []
        for s in c.body:
            t = s.targets[0] if isinstance(s, ast.Assign) and len(s.targets) == 1 else None
            if isinstance(t, ast.Tuple) and all(isinstance(x, ast.Name) for x in t.elts):
                v = s.value
                if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == "range" and "range" not in self.stored and not v.keywords and all(isinstance(a, ast.Constant) and type(a.value) is int for a in v.args) and 1 <= len(v.args) <= 3:
                    try:
                        values = [ast.Constant(i) for i in range(*(a.value for a in v.args))[:len(t.elts) + 1]]
                    except ValueError:
                        values = []
                else:
                    values = v.elts if isinstance(v, ast.Tuple) and all(map(constant, v.elts)) else []
                if len(values) == len(t.elts):
                    body += [self.at(ast.Assign([x], y), s) for x, y in zip(t.elts, values)]
                    continue
            body.append(s)
        c.body = body
        return self.generic_visit(c)

    def visit_Call(self, n):
        m = self.full(n.func)
        if m in SAME and not n.args and not n.keywords:
            return self.at(ast.Constant(SAME[m]), n)
        if m in FILE_NAMES and len(n.args) == 1 and not n.keywords and not isinstance(n.args[0], ast.Starred):
            return self.at(self.name_call(m, self.visit(n.args[0])), n)
        if m in PATTERNS and n.args and not isinstance(n.args[0], (ast.Constant, ast.Name, ast.Starred)):
            try:
                pattern = self.known(n.args[0])
            except (LookupError, TypeError, ValueError):
                pattern = None
            if isinstance(pattern, str):
                n.args[0] = self.at(ast.Constant(pattern), n.args[0])
        args = []
        for a in n.args:
            v = self.fixed.get(a.value.id) if isinstance(a, ast.Starred) and isinstance(a.value, ast.Name) else None
            args += [self.at(copy.deepcopy(x), a) for x in v.elts] if isinstance(v, ast.Tuple) else [a]
        n.args, keywords = args, []
        for k in n.keywords:
            v = self.fixed.get(k.value.id) if k.arg is None and isinstance(k.value, ast.Name) else None
            keywords += [self.at(ast.keyword(x.value, copy.deepcopy(y)), n) for x, y in zip(v.keys, v.values)] if isinstance(v, ast.Dict) else [k]
        n.keywords = keywords
        # The function itself is no value here, so only its parts are visited.
        if m not in FILE_NAMES:
            n.func = self.visit(n.func)
        n.args = [self.visit(a) for a in n.args]
        for k in n.keywords:
            k.value = self.visit(k.value)
        return n

    def name_call(self, m, x):
        return ast.Call(ast.Attribute(x, FILE_NAMES[m], ast.Load()), [ast.Constant("utf-8"), ast.Constant("surrogateescape")], [])

    def handed_on(self, n):
        m = self.full(n)
        if m in FILE_NAMES and isinstance(n.ctx, ast.Load):
            return self.at(ast.Lambda(ast.arguments([], [ast.arg("name_")], None, [], [], None, []), self.name_call(m, ast.Name("name_", ast.Load()))), n)
        return None

    def visit_Attribute(self, n):
        return self.handed_on(n) or self.generic_visit(n)

    def visit_Name(self, n):
        return self.handed_on(n) or n
