"""Source rewrites that need no types: with statements, property setters, bound methods, iterator classes, keyword arguments."""
import ast
import collections
import copy
import csv
import datetime
import decimal
import fractions
import io
import random
import re

from classes import at, is_super, me, stmts
from types_ import place, Refused

LEAVING = (ast.Return, ast.Break, ast.Continue)
LIBRARY = (datetime.date, datetime.datetime, datetime.time, datetime.timedelta, datetime.tzinfo, re.Pattern, re.Match, random.Random, decimal.Decimal,
           fractions.Fraction, collections.OrderedDict, io.StringIO, io.BytesIO, csv.DictWriter, csv.DictReader)


def inside(body):
    """Nodes of some statements, without nested functions."""
    todo = list(body)
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.Lambda, ast.ClassDef)):
            todo += ast.iter_child_nodes(n)


def leaves(body):
    """Whether control can leave these statements by return, break or continue."""
    for s in body:
        if isinstance(s, LEAVING):
            return True
        if isinstance(s, (ast.For, ast.While)):
            if any(isinstance(n, ast.Return) for n in inside(s.body)) or leaves(s.orelse):
                return True
        elif isinstance(s, (ast.If, ast.With, ast.Try, ast.Match)):
            parts = [getattr(s, f, []) for f in ("body", "orelse", "finalbody")] + [h.body for h in getattr(s, "handlers", [])] + [c.body for c in getattr(s, "cases", [])]
            if any(leaves(p) for p in parts):
                return True
    return False


def contain(body, fresh, old):
    """Run body so that return, break and continue only end it. Returns (statements, what to do afterwards)."""
    if not leaves(body):
        return body, []
    how, val = fresh("how"), fresh("result")
    used = set()

    def put(ss, loop):
        out = []
        for s in ss:
            if isinstance(s, ast.Return):
                used.add(1)
                if s.value is not None:
                    used.add(0)
                    out.append(at(ast.Assign([ast.Name(val, ast.Store())], s.value), s))
                out += stmts(f"{how} = 1\nbreak", s)
                break
            if isinstance(s, (ast.Break, ast.Continue)) and not loop:
                k = 2 if isinstance(s, ast.Break) else 3
                used.add(k)
                out += stmts(f"{how} = {k}\nbreak", s)
                break
            if isinstance(s, (ast.For, ast.While)):
                back = any(isinstance(n, ast.Return) for n in inside(s.body))
                s.body, s.orelse = put(s.body, True), put(s.orelse, loop)
                out.append(s)
                if back:
                    out += stmts(f"if {how}: break", s)
                continue
            for f in ("body", "orelse", "finalbody"):
                if isinstance(getattr(s, f, None), list) and not isinstance(s, (ast.FunctionDef, ast.ClassDef)):
                    setattr(s, f, put(getattr(s, f), loop))
            for h in [*getattr(s, "handlers", []), *getattr(s, "cases", [])]:
                h.body = put(h.body, loop)
            out.append(s)
        return out
    new = put(body, False)
    loop = stmts("while True:\n pass", old)[0]
    loop.body = new + stmts("break", old)
    after = []
    if 1 in used:
        after += stmts(f"if {how} == 1: return {val if 0 in used else ''}", old)
    if 2 in used:
        after += stmts(f"if {how} == 2: break", old)
    if 3 in used:
        after += stmts(f"if {how} == 3: continue", old)
    return stmts(f"{how} = 0", old) + [loop], after


# Methods of builtin values that are passed around, with the arguments they then usually get.
BOUND = {k: "a_" for k in ("fullmatch", "match", "search", "findall", "remove", "discard", "pop", "index", "count", "startswith", "endswith", "join")} | {"get": "a_, b_=None"} | {k: "" for k in ("clear", "popleft", "copy", "upper", "lower", "strip", "split", "keys", "values", "items", "isdigit", "isalpha")}

# Methods taken from their class, such as frozenset.union, with the arguments after the first.
UNBOUND = ({k: "a_" for k in ("union", "difference", "intersection", "symmetric_difference", "issubset", "issuperset", "isdisjoint", "add", "discard", "remove", "update", "append", "extend", "index", "count",
                              "startswith", "endswith", "find", "join", "removeprefix", "removesuffix", "partition", "rpartition", "zfill", "ljust", "rjust", "center")}
           | {k: "a_=None" for k in ("strip", "lstrip", "rstrip", "split")}
           | {k: "" for k in ("copy", "clear", "upper", "lower", "title", "capitalize", "swapcase", "casefold", "isdigit", "isalpha", "isalnum", "isspace", "isupper", "islower", "keys", "values", "items", "splitlines")})


# The end of Python's message about an unknown keyword argument: the parameter whose name is closest, if one is close.
# Python's words for a call with too few or too many values.
ARITY = '''
def arity_(name, needed, most, own, given):
    n = len(needed)
    if given < n:
        lost = [repr(p) for p in needed[given:]]
        raise TypeError(name + '() missing ' + str(len(lost)) + ' required positional argument' + ('s' if len(lost) > 1 else '') + ': ' + (lost[0] if len(lost) == 1 else ' and '.join(lost) if len(lost) == 2 else ', '.join(lost[:-1]) + ', and ' + lost[-1]))
    raise TypeError(name + '() takes ' + ('' if n == most else f'from {n + own} to ') + f'{most + own} positional argument' + ('' if most + own == 1 else 's') + f' but {given + own}' + (' was given' if given + own == 1 else ' were given'))
'''
DID_YOU_MEAN = '''
def did_you_mean_(name, params):
    best, least = "", 1000
    for p in params:
        most = min((len(name) + len(p) + 3) * 2 // 6, least - 1)
        row = [2 * i for i in range(len(p) + 1)]
        for i, a in enumerate(name):
            new = [2 * i + 2]
            for j, b in enumerate(p):
                cost = 0 if a == b else 1 if a.lower() == b.lower() else 2
                new.append(min(row[j] + cost, row[j + 1] + 2, new[j] + 2))
            row = new
        if row[len(p)] <= most:
            best, least = p, row[len(p)]
    return f". Did you mean '{best}'?" if best else ""
'''


class Rewrites:
    def __init__(self, d):
        self.d, self.module = d, d.module
        self.classes = [s for s in self.module.body if isinstance(s, ast.ClassDef)]

    def run(self):
        self.keyword_only()
        self.several_bases()
        self.stars()
        from extras import Extras
        self.d.extras = Extras(self)
        self.d.extras.run()
        self.guards()
        self.named_tuples()
        self.typed_dicts()
        found = [f for f in ast.walk(self.module) if isinstance(f, ast.FunctionDef) and any(self.d.full(x) == "contextlib.contextmanager" for x in f.decorator_list)]
        named = [f.name for f in ast.walk(self.module) if isinstance(f, ast.FunctionDef)]
        methods = {id(f) for c in ast.walk(self.module) if isinstance(c, ast.ClassDef) for f in c.body}
        self.managers = {f.name: f for f in found if named.count(f.name) == 1 and len(f.decorator_list) == 1}
        self.on_object = {f.name for f in self.managers.values() if id(f) in methods}
        if any(isinstance(n, ast.With) for n in ast.walk(self.module)):
            self.withs()
        for x in ast.walk(self.module) if self.managers else ():
            if isinstance(getattr(x, "body", None), list):
                x.body = [s for s in x.body if not (isinstance(s, ast.FunctionDef) and s.name in self.managers)] or [ast.copy_location(ast.Pass(), x.body[0])] * (x is not self.module)
        for c in self.classes:
            self.iterator(c)
            self.cached(c)
        self.setters()
        self.threads()
        self.raised_calls()
        self.by_name()
        self.dispatch()
        self.streams()
        self.unbound()
        self.special()
        self.getattrs()
        self.patterns()
        self.bound_methods()
        self.forwarded()
        self.kwargs()
        self.spread()
        self.setattrs()
        self.held_views()
        self.lifted_generators()
        self.kept_generators()
        self.returned_generators()
        self.passed_generators()
        self.small_calls()
        self.either_iterator()
        self.bytes_of()

    def keyword_only(self):
        """Dataclass fields that can only be given by name: after _: KW_ONLY, with field(kw_only=True), or all of them."""
        for c in self.classes:
            deco = next((x for x in c.decorator_list if ast.unparse(x).split("(")[0].split(".")[-1] == "dataclass"), None)
            if deco is None:
                continue
            on = isinstance(deco, ast.Call) and any(k.arg == "kw_only" and getattr(k.value, "value", False) for k in deco.keywords)
            if isinstance(deco, ast.Call):
                deco.keywords = [k for k in deco.keywords if k.arg != "kw_only"]
            for s in list(c.body):
                if not isinstance(s, ast.AnnAssign):
                    continue
                if self.d.full(s.annotation) == "dataclasses.KW_ONLY":
                    on = True
                    c.body.remove(s)
                    continue
                s.kwonly = on
                if isinstance(s.value, ast.Call) and ast.unparse(s.value.func).split(".")[-1] == "field":
                    for k in [k for k in s.value.keywords if k.arg == "kw_only"]:
                        s.kwonly = bool(getattr(k.value, "value", True))
                        s.value.keywords.remove(k)
                    if not s.value.keywords and not s.value.args:
                        s.value = None

    def several_bases(self):
        """class C(A, B): where Python looks through A and B in an order that single inheritance does not give, or a method of A goes
        on to B with super(), C gets copies of the classes above it, each based on the next."""
        from classes import DROP, at, is_super, stmts
        by = {}
        for c in list(self.classes):
            users = [b.id for b in c.bases if isinstance(b, ast.Name) and b.id in by]
            plain = all(isinstance(b, ast.Name) and b.id in by or (self.d.full(b.value if isinstance(b, ast.Subscript) else b) or ast.unparse(b)) in DROP for b in c.bases)
            if plain:
                by[c.name] = c
            if not plain or len(users) < 2:
                continue
            up = lambda k: getattr(by[k], "users", None) or [b.id for b in by[k].bases if isinstance(b, ast.Name) and b.id in by]

            def order(k, bases):
                lists, out = [order(b, up(b)) for b in bases] + [list(bases)], [k]
                while lists := [x for x in lists if x]:
                    first = next((x[0] for x in lists if not any(x[0] in y[1:] for y in lists)), None)
                    if first is None:
                        raise Refused(c.lineno, "these base classes have no common order")
                    out.append(first)
                    lists = [[y for y in x if y != first] for x in lists]
                return out
            line, parts = order(c.name, users)[1:], [order(u, up(u)) for u in users]
            shared = any(set(p) & set(q) for i, p in enumerate(parts) for q in parts[:i])
            if not shared and not any(isinstance(n, ast.Attribute) and is_super(n.value) for p in parts[:-1] for k in p for n in ast.walk(by[k])):
                continue
            below, new = None, []
            for k in reversed(line):
                x = copy.deepcopy(by[k])
                x.name, x.bases = f"{k}${c.name}", [at(ast.Name(below, ast.Load()), c)] if below else []
                data = any("dataclass" in ast.unparse(d) for d in x.decorator_list)
                for i, s in enumerate(x.body):
                    t = s.targets[0] if isinstance(s, ast.Assign) else s.target if isinstance(s, ast.AnnAssign) and s.value is not None and (not data or "ClassVar" in ast.unparse(s.annotation)) else None
                    if isinstance(t, ast.Name) and t.id != "__slots__":
                        x.body[i] = stmts(f"{t.id} = {k}.{t.id}", s)[0]
                        x.body[i].shares = k
                x.body = [s for s in x.body if getattr(s, "name", "") != "__init_subclass__"] or [at(ast.Pass(), c)]
                x.keywords = []
                new.append(x)
                below = x.name
            c.abc = any((self.d.full(b) or "").split(".")[-1] == "ABC" for k in [c.name, *line] for b in by[k].bases)
            c.users, c.line, c.bases = users, line, [at(ast.Name(below, ast.Load()), c)]
            i = self.module.body.index(c)
            self.module.body[i:i] = new
            i = self.classes.index(c)
            self.classes[i:i] = new

    def stars(self):
        import importlib
        for s in self.module.body:
            if isinstance(s, ast.ImportFrom) and s.names[0].name == "*" and s.module in ("itertools", "collections", "math", "functools", "typing", "heapq", "bisect", "string", "decimal", "fractions", "dataclasses", "enum"):
                m = importlib.import_module(s.module)
                used = {n.id for n in ast.walk(self.module) if isinstance(n, ast.Name)}
                names = [n for n in getattr(m, "__all__", None) or [x for x in dir(m) if x[0] != "_"] if n in used]
                self.d.froms.pop("*", None)
                for n in names:
                    self.d.froms[n] = f"{s.module}.{n}"
                s.names = [ast.alias(n) for n in names] or [ast.alias(next(x for x in dir(m) if x[0] != "_"))]

    def guards(self):
        """A function that only raises when its argument is false, such as require(x): test the argument in place."""
        found = {}
        for f in self.module.body:
            if not isinstance(f, ast.FunctionDef) or f.decorator_list or f.args.vararg or f.args.kwarg or f.args.kwonlyargs:
                continue
            body = [s for s in f.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
            if len(body) == 1 and isinstance(body[0], ast.If) and not body[0].orelse and len(body[0].body) == 1 and isinstance(body[0].body[0], ast.Raise) and isinstance(body[0].body[0].exc, ast.Call):
                ps = [a.arg for a in f.args.args]
                test = body[0].test
                bare = test.operand if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) else test
                if isinstance(bare, ast.Name) and bare.id in ps and sum(isinstance(n, ast.Name) and n.id == bare.id for n in ast.walk(f)) == 1:
                    found[f.name] = f, body[0], ps, bare.id
        names = {n.id for n in ast.walk(self.module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {n.arg for n in ast.walk(self.module) if isinstance(n, ast.arg)}
        count = {}
        for n in ast.walk(self.module):
            if isinstance(n, ast.FunctionDef):
                count[n.name] = count.get(n.name, 0) + 1
        found = {k: v for k, v in found.items() if k not in names and count[k] == 1}

        class Do(ast.NodeTransformer):
            def visit_Expr(self, s):
                n = s.value
                if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in found) or any(isinstance(a, ast.Starred) for a in n.args) or any(k.arg is None for k in n.keywords):
                    return s
                f, test, ps, cond = found[n.func.id]
                low = dict(zip(ps[len(ps) - len(f.args.defaults):], f.args.defaults))
                given = {**low, **dict(zip(ps, n.args)), **{k.arg: k.value for k in n.keywords}}
                simple = lambda x: isinstance(x, (ast.Constant, ast.Name)) or isinstance(x, ast.Attribute) and simple(x.value)
                if set(given) != set(ps) or len(n.args) > len(ps) or not all(simple(v) for p, v in given.items() if p != cond):
                    return s

                class Put(ast.NodeTransformer):
                    def visit_Name(self, x):
                        return at(copy.deepcopy(given[x.id]), n) if x.id in given else x
                return at(Put().visit(copy.deepcopy(test)), s)
        Do().visit(self.module)
        # Functions that nothing calls any more would only add steps to check.
        for k, (f, *_) in found.items():
            if not any(isinstance(n, ast.Name) and n.id == k for n in ast.walk(self.module)):
                self.module.body.remove(f)

    def bytes_of(self):
        """int.from_bytes(bytes(xs), "big") and for b in n.to_bytes(4, "big")."""
        this = self
        order = lambda n: next((x.value for x in [*n.args[1:2], *(k.value for k in n.keywords if k.arg == "byteorder")] if isinstance(x, ast.Constant)), "big")

        class Do(ast.NodeTransformer):
            def visit_Call(self, n):
                self.generic_visit(n)
                if ast.unparse(n.func) == "int.from_bytes" and n.args and isinstance(n.args[0], ast.Call) and ast.unparse(n.args[0].func) == "bytes" and len(n.args[0].args) == 1 and not any(k.arg == "signed" for k in n.keywords):
                    f = this.d.fresh("from_bytes")
                    step = "n_ = n_ * 256 + b_" if order(n) == "big" else "n_, k_ = n_ + b_ * k_, k_ * 256"
                    this.d.extra += stmts(f"def {f}(xs_):\n n_ = 0\n k_ = 1\n for b_ in list(xs_):\n  if not 0 <= b_ < 256: raise ValueError('bytes must be in range(0, 256)')\n  {step}\n return n_", n)
                    return at(ast.Call(ast.Name(f, ast.Load()), [n.args[0].args[0]], []), n)
                return n

            def loop(self, n):
                self.generic_visit(n)
                x = n.iter
                if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr == "to_bytes" and x.args and not any(k.arg != "byteorder" for k in x.keywords):
                    f = this.d.fresh("to_bytes")
                    this.d.extra += stmts(f"def {f}(n_, size_):\n if n_ < 0: raise OverflowError(\"can't convert negative int to unsigned\")\n if n_ >= 256 ** size_: raise OverflowError('int too big to convert')\n return [n_ // 256 ** i_ % 256 for i_ in range(size_)]" + ("[::-1]" if order(x) == "big" else ""), x)
                    n.iter = at(ast.Call(ast.Name(f, ast.Load()), [x.func.value, x.args[0]], []), x)
                return n

            visit_For = visit_comprehension = loop
        Do().visit(self.module)

    def named_tuples(self):
        """namedtuple("P", "x y"), assigned or as a base class, becomes a class with annotated fields."""
        def fields(call, at_):
            kw = {k.arg: k.value for k in call.keywords}
            if len(call.args) != 2 or set(kw) - {"defaults"} or not isinstance(kw.get("defaults", ast.Tuple([])), (ast.Tuple, ast.List)):
                raise Refused(at_.lineno, "this use of namedtuple is not supported yet")
            a = call.args[1]
            names = a.value.replace(",", " ").split() if isinstance(a, ast.Constant) else [x.value for x in a.elts]
            low = kw["defaults"].elts if "defaults" in kw else []
            low = [None] * (len(names) - len(low)) + low
            return [at(ast.AnnAssign(ast.Name(f, ast.Store()), ast.Name("str", ast.Load()), d, 1), at_) for f, d in zip(names, low)]
        make = lambda x: isinstance(x, ast.Call) and self.d.full(x.func) == "collections.namedtuple"
        objects = getattr(self.module, "tuple_objects", False)
        for i, s in enumerate(self.module.body):
            if isinstance(s, ast.ClassDef) and len(s.bases) == 1 and make(s.bases[0]):
                s.body = fields(s.bases[0], s) + s.body
                s.bases = [at(ast.Name("$namedtuple", ast.Load()), s)]
            elif isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and make(s.value) and (s.value.keywords or objects):
                c = at(ast.ClassDef(s.targets[0].id, [ast.Name("$namedtuple", ast.Load())], [], fields(s.value, s), [], type_params=[]), s)
                self.module.body[i] = c
                self.classes.append(c)
        if objects:
            for n in ast.walk(self.module):
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "_replace" and not n.args:
                    n.args, n.func = [n.func.value], stmts("dataclasses.replace", n)[0].value
            self.d.mods.setdefault("dataclasses", "dataclasses")
            self.module.body.insert(0, stmts("import dataclasses", self.module.body[0])[0])
        asked = {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute)}
        for c in self.classes if objects else ():
            if len(c.bases) == 1 and (ast.unparse(c.bases[0]) == "$namedtuple" or self.d.full(c.bases[0]) == "typing.NamedTuple"):
                names = [s.target.id for s in c.body if isinstance(s, ast.AnnAssign)]
                have = {s.name for s in c.body if isinstance(s, ast.FunctionDef)}
                c.bases, c.decorator_list = [], [stmts("dataclass(frozen=True, order=True)", c)[0].value]
                if "__iter__" in have or "__len__" in have or not names:
                    raise Refused(c.lineno, "this named tuple is not supported yet")
                orders = {"__lt__": "<", "__gt__": ">", "__le__": "<=", "__ge__": ">="}
                if have & {*orders}:
                    # The others still compare the fields, as they do for a tuple.
                    c.body += [f for m, op in orders.items() if m not in have for f in stmts(f"def {m}(self, o): return self.astuple_() {op} o.astuple_()", c)]
                c.body += stmts(f"def astuple_(self): return ({''.join(f'self.{n}, ' for n in names)})\ndef __iter__(self):\n" + "".join(f" yield self.{n}\n" for n in names) + f"def __len__(self): return {len(names)}" + (f"\ndef _asdict(self): return {{{', '.join(f'{n!r}: self.{n}' for n in names)}}}\n_fields = ({''.join(f'{n!r}, ' for n in names)})" if asked & {"_asdict", "_fields"} else ""), c)

    def forwarded(self):
        """def f(x, **more) that only passes more on: a copy of f for each set of keywords that its callers use."""
        homes = [(n.body, n if isinstance(n, ast.ClassDef) else None, f) for n in ast.walk(self.module) if isinstance(getattr(n, "body", None), list) for f in n.body]
        for body, c, f in homes:
            if not isinstance(f, ast.FunctionDef) or not f.args.kwarg or any(ast.unparse(x) not in ("classmethod", "staticmethod") for x in f.decorator_list):
                continue
            k = f.args.kwarg.arg
            passed = [(n, w) for n in ast.walk(f) if isinstance(n, ast.Call) for w in n.keywords if w.arg is None and isinstance(w.value, ast.Name) and w.value.id == k]
            if f.name == "__init__" and c in self.classes and not any(isinstance(n, ast.Name) and n.id == k for n in ast.walk(f)) and not self.other_names():
                f.args.kwarg = None  # ignored, and nothing is ever given
                continue
            if not passed or sum(isinstance(n, ast.Name) and n.id == k for n in ast.walk(f)) != len(passed):
                continue
            if f.name == "__init__":
                self.passed_up(c, f, passed)
                continue
            uses = [n for n in ast.walk(self.module) if (isinstance(n, ast.Attribute) and n.attr == f.name if c is not None else isinstance(n, ast.Name) and n.id == f.name)]
            same = [g for g in ast.walk(self.module) if isinstance(g, ast.FunctionDef) and g.name == f.name]
            if c is not None and f.decorator_list:
                # A method that is called through its class: the same name in another class is something else.
                kinds = {x.name for x in self.classes} - {x.name for x in self.classes if any(ast.unparse(b) == c.name for b in x.bases)} - {c.name}
                uses = [u for u in uses if not (isinstance(u.value, ast.Name) and u.value.id in kinds)]
                same = [g for g in same if not any(g in x.body for x in self.classes if x.name in kinds)]
            calls = [n for n in ast.walk(self.module) if isinstance(n, ast.Call) and any(n.func is u for u in uses)]
            if len(calls) != len(uses) or any(w.arg is None for n in calls for w in n.keywords) or len(same) != 1:
                continue
            known = {a.arg for a in f.args.args + f.args.kwonlyargs}
            sets = {}
            for n in calls:
                sets.setdefault(tuple(w.arg for w in n.keywords if w.arg not in known), []).append(n)
            if len(sets) > 8 or any(n is m for n in calls for m in ast.walk(f)):
                continue
            new = []
            for i, (names, ns) in enumerate(sets.items()):
                g = copy.deepcopy(f)
                g.args.kwarg = None
                clash = {n.id for n in ast.walk(g) if isinstance(n, ast.Name)} & set(names)
                swap = {x: x + "__" if x in clash else x for x in names}
                g.args.kwonlyargs += [at(ast.arg(swap[x]), f) for x in names]
                g.args.kw_defaults += [None for _ in names]
                for n in ast.walk(g):
                    if isinstance(n, ast.Call):
                        n.keywords = [z for y in n.keywords for z in ([at(ast.keyword(x, ast.Name(swap[x], ast.Load())), n) for x in names] if y.arg is None and isinstance(y.value, ast.Name) and y.value.id == k else [y])]
                if i:
                    g.name = f"{f.name}_{i}_"
                for n in ns:
                    for w in n.keywords:
                        w.arg = swap.get(w.arg, w.arg)
                    if i and isinstance(n.func, ast.Name):
                        n.func.id = g.name
                    elif i:
                        n.func.attr = g.name
                new.append(g)
            i = body.index(f)
            body[i:i + 1] = new or [f]

    def other_names(self):
        """Whether a class is called with a keyword that names no parameter or field of any class, or with **."""
        known = {a.arg for c in self.classes for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__init__" for a in m.args.args + m.args.kwonlyargs}
        known |= {s.target.id for c in self.classes for s in c.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
        names = {c.name for c in self.classes} | {"cls"}
        return any(k.arg not in known for n in ast.walk(self.module) if isinstance(n, ast.Call) and (isinstance(n.func, ast.Name) and n.func.id in names or isinstance(n.func, ast.Call) and ast.unparse(n.func.func) == "type") for k in n.keywords)

    def passed_up(self, c, f, passed):
        """def __init__(self, x, **more): super().__init__(x, **more) takes the parameters of the base class by name."""
        from classes import DROP, is_super
        by = {k.name: k for k in self.classes}
        if len(passed) == 1 and c in self.classes and all((self.d.full(b.value if isinstance(b, ast.Subscript) else b) or ast.unparse(b)) in DROP for b in c.bases) and isinstance(passed[0][0].func, ast.Attribute) and is_super(passed[0][0].func.value) and not self.other_names():
            # Passed on to object, which takes nothing.
            f.args.kwarg = None
            passed[0][0].keywords.remove(passed[0][1])
            return
        if len(passed) != 1 or not c.bases or not isinstance(c.bases[0], ast.Name) or c.bases[0].id not in by or not isinstance(passed[0][0].func, ast.Attribute) or not is_super(passed[0][0].func.value):
            return
        b, init = by[c.bases[0].id], None
        while init is None:
            init = next((m for m in b.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"), None)
            if init is None and (not b.bases or not isinstance(b.bases[0], ast.Name) or b.bases[0].id not in by):
                break
            b = b if init is not None else by[b.bases[0].id]
        if init is not None:
            if init.args.vararg or init.args.kwarg:
                return
            ps, low = init.args.args[1:], init.args.defaults
            params = [*zip([p.arg for p in ps], [None] * (len(ps) - len(low)) + low), *zip([p.arg for p in init.args.kwonlyargs], init.args.kw_defaults)]
        else:
            params = [(s.target.id, s.value) for s in b.body if isinstance(s, ast.AnnAssign) and "ClassVar" not in ast.unparse(s.annotation)]
        call, w = passed[0]
        mine = {a.arg for a in f.args.args + f.args.kwonlyargs}
        params = [(p, d) for i, (p, d) in enumerate(params) if i >= len(call.args) and p not in {y.arg for y in call.keywords} and p not in mine]
        if any(d is not None and not isinstance(d, ast.Constant) and not (isinstance(d, ast.Attribute) and isinstance(d.value, ast.Name) and d.value.id in by) for _, d in params):
            return
        f.args.kwarg = None
        for p, d in params:
            f.args.kwonlyargs.append(at(ast.arg(p), f))
            f.args.kw_defaults.append(copy.deepcopy(d))
        call.keywords = [y for y in call.keywords if y is not w] + [at(ast.keyword(p, ast.Name(p, ast.Load())), call) for p, _ in params]

    def held_views(self):
        """orders = levels[p].values(): keep the dictionary, and take the view again at each use."""
        # A method of the program with such a name may do anything, so its call stays where it is.
        own = {m.name for c in ast.walk(self.module) if isinstance(c, ast.ClassDef) for m in ast.walk(c) if isinstance(m, ast.FunctionDef)} | {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
        for f in [n for n in ast.walk(self.module) if isinstance(n, ast.FunctionDef)]:
            names = [n for n in ast.walk(f) if isinstance(n, ast.Name)]
            args = {a.arg for a in ast.walk(f) if isinstance(a, ast.arg)}
            for s in list(inside(f.body)):
                if not (isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and isinstance(s.value, ast.Call) and isinstance(s.value.func, ast.Attribute) and s.value.func.attr in {"values", "keys", "items"} - own and not s.value.args and not s.value.keywords):
                    continue
                k = s.targets[0].id
                if k in args or sum(n.id == k and not isinstance(n.ctx, ast.Load) for n in names) != 1 or any(isinstance(c, ast.ClassDef) for c in ast.walk(f)):
                    continue
                m = s.value.func.attr
                held = self.d.fresh("held")
                s.value, s.targets[0].id = s.value.func.value, held

                class Put(ast.NodeTransformer):
                    def visit_Name(self, n):
                        return stmts(f"{held}.{m}()", n)[0].value if n.id == k else n
                for i, x in enumerate(f.body):
                    f.body[i] = Put().visit(x)

    def kept_generators(self):
        """An iterator that is stored, such as H(x * k for x in xs): it gets copies of the variables that it uses."""
        if not any(h[0] == "keeping an iterator" for h in getattr(self.module, "hints", ())):
            return
        funs = [n for n in ast.walk(self.module) if isinstance(n, ast.FunctionDef)]
        eager = {"list", "tuple", "set", "frozenset", "sum", "min", "max", "any", "all", "sorted", "dict", "join", "Counter", "next", "deque", "print", "update", "extend"}
        for f in funs:
            nodes = list(inside(f.body))
            stores = [n.id for n in nodes if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)] + [a.arg for a in ast.walk(f.args) if isinstance(a, ast.arg)]
            looped = {id(x) for n in nodes if isinstance(n, (ast.For, ast.While, ast.ListComp, ast.SetComp, ast.DictComp)) for x in ast.walk(n)}
            moving = {n.id for n in nodes if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load) and id(n) in looped} | {v for v in stores if stores.count(v) > 1}
            moving |= {v for n in nodes if isinstance(n, (ast.Nonlocal, ast.Global)) for v in n.names}
            outer = [v for g in funs if g is not f and any(x is f for x in ast.walk(g)) for v in [n.id for n in inside(g.body) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)] + [a.arg for a in ast.walk(g.args) if isinstance(a, ast.arg)] + [s.name for s in inside(g.body) if isinstance(s, ast.FunctionDef)] if v not in stores]
            stores += outer
            moving |= {v for v in outer if outer.count(v) > 1}
            used_now = {id(a) for n in nodes if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", None)) in eager for a in n.args}
            used_now |= {id(n.iter) for n in nodes if isinstance(n, (ast.For, ast.comprehension))} | {id(n.value) for n in nodes if isinstance(n, (ast.Starred, ast.YieldFrom, ast.Return))}
            this = self

            class Lift(ast.NodeTransformer):
                def visit_FunctionDef(self, n):
                    return n
                visit_ClassDef = visit_Lambda = visit_FunctionDef

                def visit_Call(self, n):
                    self.generic_visit(n)
                    if id(n) in used_now or not (isinstance(n.func, ast.Name) and n.func.id in ("map", "filter") and len(n.args) == 2 and isinstance(n.args[0], ast.Lambda) and len(n.args[0].args.args) == 1):
                        return n
                    lam, x = n.args[0], n.args[0].args.args[0].arg
                    text = f"(X for {x} in Y)" if n.func.id == "map" else f"({x} for {x} in Y if X)"
                    return self.visit_GeneratorExp(stmts(text, n, X=lam.body, Y=n.args[1])[0].value)

                def visit_GeneratorExp(self, g):
                    self.generic_visit(g)
                    if id(g) in used_now or any(isinstance(n, (ast.NamedExpr, ast.Lambda)) for n in ast.walk(g)):
                        return g
                    source, first = g.generators[0].iter, g.generators[0]
                    bound = {n.id for c in g.generators for n in ast.walk(c.target) if isinstance(n, ast.Name)}
                    first.iter = at(ast.Name("source_", ast.Load()), source)
                    free = sorted({n.id for n in ast.walk(g) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)} & set(stores) - bound)
                    if set(free) & moving:
                        first.iter = source
                        return g
                    name = this.d.fresh("generator")
                    make = stmts(f"def {name}({', '.join(['source_'] + free)}):\n pass", g)[0]
                    inner = [at(ast.Expr(ast.Yield(g.elt)), g)]
                    for c in reversed(g.generators):
                        for t in reversed(c.ifs):
                            inner = [at(ast.If(t, inner, []), g)]
                        inner = [at(ast.For(c.target, c.iter, inner, [], None), g)]
                    make.body = inner
                    this.module.body.insert(0, make)
                    return at(ast.Call(ast.Name(name, ast.Load()), [source, *(ast.Name(v, ast.Load()) for v in free)], []), g)
            f.body = [Lift().visit(s) for s in f.body]

    def lifted_generators(self):
        """return visit(x), where visit is a generator inside this function: it moves out and gets the variables that it uses."""
        back = {h[2] for h in getattr(self.module, "hints", ()) if h[0] in ("returning an iterator", "keeping an iterator")}
        for f in [n for n in ast.walk(self.module) if isinstance(n, ast.FunctionDef)] if back else ():
            inner = {g.name: g for g in f.body if isinstance(g, ast.FunctionDef) and any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in inside(g.body))}
            asked = {n.func.id for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in inner and n.lineno in back}
            for name in sorted(asked):
                g = inner[name]
                everywhere = [n for n in ast.walk(f) if isinstance(n, ast.Name)]
                if any(n.id == name and not any(isinstance(c, ast.Call) and c.func is n for c in ast.walk(f)) for n in everywhere) or any(isinstance(n, (ast.Nonlocal, ast.Global, ast.FunctionDef, ast.Lambda)) for n in ast.walk(g) if n is not g) or g.args.vararg or g.args.kwarg or g.decorator_list:
                    continue
                own = {a.arg for a in ast.walk(g.args) if isinstance(a, ast.arg)} | {n.id for n in ast.walk(g) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
                binds = [a.arg for a in ast.walk(f.args) if isinstance(a, ast.arg)] + [n.id for n in inside(f.body) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)] + [s.name for s in inside(f.body) if isinstance(s, (ast.FunctionDef, ast.ClassDef))]
                free = sorted({n.id for n in ast.walk(g) if isinstance(n, ast.Name)} & set(binds) - own - {name})
                if any(binds.count(v) != 1 for v in free) or any(isinstance(s, ast.FunctionDef) and s.name in free for s in inside(f.body)):
                    continue
                new = self.d.fresh(name)
                for c in ast.walk(f):
                    if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == name:
                        c.func.id = new
                        c.args = [at(ast.Name(v, ast.Load()), c) for v in free] + c.args
                g.name = new
                g.args.args = [at(ast.arg(v), g) for v in free] + g.args.args
                f.body.remove(g)
                self.module.body.insert(next(i for i, s in enumerate(self.module.body) if any(n is f for n in ast.walk(s))), g)

    def returned_generators(self):
        """return (e for x in xs): xs is computed now, and a generator function does the rest."""
        def names(f):
            return [a.arg for a in ast.walk(f.args) if isinstance(a, ast.arg)] + [n.id for n in inside(f.body) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)] + [s.name for s in inside(f.body) if isinstance(s, ast.FunctionDef)]

        around, funs = {}, [n for n in ast.walk(self.module) if isinstance(n, ast.FunctionDef)]
        for f in funs:
            for g in ast.walk(f):
                if g is not f and isinstance(g, ast.FunctionDef):
                    around.setdefault(g, []).append(f)
        shared = {v for n in ast.walk(self.module) if isinstance(n, ast.Nonlocal) for v in n.names}
        for f in funs:
            mine = {a.arg for a in f.args.args + f.args.kwonlyargs} | {n.id for n in inside(f.body) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | {s.name for s in inside(f.body) if isinstance(s, ast.FunctionDef)}
            for g in around.get(f, ()):  # variables of the functions around it that are set once
                own = names(g)
                mine |= {v for v in own if own.count(v) == 1} - shared
            if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in inside(f.body)):
                continue
            for i in range(len(f.body) - 1, 0, -1):  # m = merge(..), return takewhile(.., m): one expression
                p, s = f.body[i - 1 : i + 1]
                if isinstance(s, ast.Return) and isinstance(s.value, ast.Call) and any(h[0] == "returning an iterator" and h[2] == s.value.lineno for h in getattr(self.module, "hints", ())) and isinstance(p, ast.Assign) and isinstance(p.value, ast.Call):
                    v = p.targets[0]
                    k = [k for k, a in enumerate(s.value.args) if isinstance(a, ast.Name) and isinstance(v, ast.Name) and a.id == v.id]
                    if k and sum(isinstance(n, ast.Name) and n.id == v.id for n in ast.walk(f)) == 2 and all(isinstance(a, (ast.Lambda, ast.Constant)) for a in s.value.args[: k[0]]):
                        s.value.args[k[0]] = p.value
                        del f.body[i - 1]
            for s in inside(f.body):
                if isinstance(s, ast.Return) and isinstance(s.value, ast.Call) and any(h[0] == "returning an iterator" and h[2] == s.value.lineno for h in getattr(self.module, "hints", ())):
                    if any(isinstance(a, ast.Lambda) for a in s.value.args) and not s.value.keywords:  # the function keeps variables: they become parameters
                        call = s.value
                        name, given, free = self.d.fresh("generator"), [], set()
                        for i, a in enumerate(call.args):
                            if isinstance(a, ast.Lambda):
                                own = {x.arg for x in a.args.args}
                                free |= {n.id for n in ast.walk(a) if isinstance(n, ast.Name)} & mine - own
                            else:
                                given.append(a.value if isinstance(a, ast.Starred) else a)
                                v = at(ast.Name(f"source{len(given)}_", ast.Load()), a)
                                call.args[i] = at(ast.Starred(v, ast.Load()), a) if isinstance(a, ast.Starred) else v
                        make = stmts(f"def {name}({', '.join([f'source{i + 1}_' for i in range(len(given))] + sorted(free))}):\n for x_ in ITER:\n  yield x_", s, ITER=call)[0]
                        self.module.body.insert(0, make)
                        s.value = at(ast.Call(ast.Name(name, ast.Load()), given + [ast.Name(v, ast.Load()) for v in sorted(free)], []), s)
                        continue
                    while isinstance(s.value, ast.Call) and isinstance(s.value.func, ast.Name) and s.value.func.id == "iter" and len(s.value.args) == 1:
                        s.value = s.value.args[0]
                    s.value = stmts("(x_ for x_ in ITER)", s, ITER=s.value)[0].value
                if isinstance(s, ast.Return) and isinstance(s.value, ast.GeneratorExp):
                    g = s.value
                    first = g.generators[0]
                    if any(isinstance(n, ast.NamedExpr) for n in ast.walk(g)):
                        continue
                    source, first.iter = first.iter, at(ast.Name("source_", ast.Load()), first.iter)
                    if isinstance(source, ast.Call) and isinstance(source.func, ast.Attribute) and source.func.attr in ("items", "keys", "values") and not source.args and not source.keywords and not any(m.name == source.func.attr for m in funs):
                        # The generator gets the dictionary, not a view of it.
                        source, first.iter = source.func.value, at(ast.Call(at(ast.Attribute(first.iter, source.func.attr, ast.Load()), source), [], []), source)
                    bound = {n.id for c in g.generators for n in ast.walk(c.target) if isinstance(n, ast.Name)}
                    free = sorted({n.id for n in ast.walk(g) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)} & mine - bound)
                    name = self.d.fresh("generator")
                    text = f"def {name}({', '.join(['source_'] + free)}):\n"
                    make = stmts(text + " pass", s)[0]
                    inner = [at(ast.Expr(ast.Yield(g.elt)), s)]
                    for c in reversed(g.generators):
                        for t in reversed(c.ifs):
                            inner = [at(ast.If(t, inner, []), s)]
                        inner = [at(ast.For(c.target, c.iter, inner, [], None), s)]
                    make.body = inner
                    self.module.body.insert(0, make)
                    s.value = at(ast.Call(ast.Name(name, ast.Load()), [source, *(ast.Name(v, ast.Load()) for v in free)], []), s)

    def passed_generators(self):
        """g(e for x in xs for y in ys), where g is a function of the program: a generator function next to the call."""
        defs = {n.name for n in ast.walk(self.module) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        # These take one item at a time, so they need a generator that can wait.
        one_by_one = defs | {"zip", "enumerate", "islice", "chain", "takewhile", "dropwhile", "groupby", "accumulate", "pairwise", "zip_longest", "batched"}

        def lifted(s):
            """Function definitions to put before s, whose calls then replace the generators."""
            out = []

            def lift(g, n):
                name = self.d.fresh("generator")
                source, g.generators[0].iter = g.generators[0].iter, at(ast.Name("source_", ast.Load()), n)
                inner = [at(ast.Expr(ast.Yield(g.elt)), n)]
                for c in reversed(g.generators):
                    for t in reversed(c.ifs):
                        inner = [at(ast.If(t, inner, []), n)]
                    inner = [at(ast.For(c.target, c.iter, inner, [], None), n)]
                make = stmts(f"def {name}(source_):\n pass", n)[0]
                make.body = inner
                out.append(make)
                return at(ast.Call(ast.Name(name, ast.Load()), [source], []), n)
            simple = lambda g: isinstance(g, ast.GeneratorExp) and len(g.generators) > 1 and not any(isinstance(x, (ast.NamedExpr, ast.Await)) for x in ast.walk(g))
            if isinstance(s, ast.Assign) and simple(s.value):
                s.value = lift(s.value, s)
            if isinstance(s, ast.For) and simple(s.iter):
                s.iter = lift(s.iter, s)
            parts = [v for f, v in ast.iter_fields(s) if f not in ("body", "orelse", "finalbody", "handlers", "cases")]
            for n in [n for v in parts for x in (v if isinstance(v, list) else [v]) if isinstance(x, ast.AST) for n in ast.walk(x)]:
                if not isinstance(n, ast.Call) or (n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", None)) not in one_by_one:
                    continue
                for i, g in enumerate(n.args):
                    if not simple(g):
                        continue
                    # Names bound by a lambda or comprehension around the call are not visible before the statement.
                    around = {x.arg if isinstance(x, ast.arg) else x.id for y in ast.walk(s) if isinstance(y, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)) and y is not g and any(x is n for x in ast.walk(y)) for x in ast.walk(y) if isinstance(x, ast.arg) or isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)}
                    if around & {x.id for x in ast.walk(g) if isinstance(x, ast.Name)}:
                        continue
                    n.args[i] = lift(g, n)
            return out
        for f in [self.module, *(n for n in ast.walk(self.module) if isinstance(n, ast.stmt) and not isinstance(n, ast.ClassDef)), *(h for n in ast.walk(self.module) for h in getattr(n, "handlers", []) + getattr(n, "cases", []))]:
            for part in ("body", "orelse", "finalbody"):
                body = getattr(f, part, None)
                if isinstance(body, list):
                    setattr(f, part, [y for s in body for y in ([*lifted(s), s] if not isinstance(s, (ast.FunctionDef, ast.ClassDef, ast.While)) else [s])])

    def small_calls(self):
        this = self
        plain = lambda f: not (f.args.vararg or f.args.kwarg or f.args.kwonlyargs or f.args.defaults or f.decorator_list)
        counts = {f.name: len(f.args.args) for f in self.module.body if isinstance(f, ast.FunctionDef) and plain(f)}
        empty = {c.name for c in self.classes if not c.bases and not any(isinstance(s, (ast.AnnAssign, ast.Assign)) or getattr(s, "name", "") == "__init__" for s in c.body)}
        for c in self.classes:
            init = [s for s in c.body if isinstance(s, ast.FunctionDef) and s.name == "__init__"]
            if init and plain(init[0]):
                counts[c.name] = len(init[0].args.args) - 1
            elif not init and c.decorator_list and all(b in empty for b in map(ast.unparse, c.bases)) and all(s.value is None or "ClassVar" in ast.unparse(s.annotation) for s in c.body if isinstance(s, ast.AnnAssign)):
                counts[c.name] = sum(isinstance(s, ast.AnnAssign) for s in c.body)

        class Do(ast.NodeTransformer):
            def visit_BinOp(self, n):
                self.generic_visit(n)
                # "%d.%02d" % f(x), where f returns a tuple.
                if isinstance(n.op, ast.Mod) and isinstance(n.left, ast.Constant) and isinstance(n.left.value, str) and (isinstance(n.right, (ast.Call, ast.Name, ast.Attribute, ast.Subscript)) or isinstance(n.right, ast.BinOp) and isinstance(n.right.op, ast.Add) and (isinstance(n.right.left, ast.Tuple) or isinstance(n.right.right, ast.Tuple))):
                    count = n.left.value.replace("%%", "").count("%")
                    if count > 1 and "%(" not in n.left.value and "*" not in n.left.value:
                        f = this.d.fresh("format")
                        this.d.extra += stmts(f"def {f}(t_):\n if not isinstance(t_, tuple) or len(t_) < {count}: raise TypeError('not enough arguments for format string')\n if len(t_) > {count}: raise TypeError('not all arguments converted during string formatting')\n return {n.left.value!r} % ({', '.join(f't_[{i}]' for i in range(count))})", n)
                        return at(ast.Call(ast.Name(f, ast.Load()), [n.right], []), n)
                # "%s at %d,%d" % (name, *place)
                if isinstance(n.op, ast.Mod) and isinstance(n.left, ast.Constant) and isinstance(n.left.value, str) and isinstance(n.right, ast.Tuple) and sum(isinstance(x, ast.Starred) for x in n.right.elts) == 1:
                    items, count = n.right.elts, n.left.value.replace("%%", "").count("%")
                    rest = count - len(items) + 1
                    if rest > 0 and "%(" not in n.left.value and "*" not in n.left.value:
                        f, star = this.d.fresh("format"), next(i for i, x in enumerate(items) if isinstance(x, ast.Starred))
                        values = [v for i in range(len(items)) for v in ([f"x{i}_[{k}]" for k in range(rest)] if i == star else [f"x{i}_"])]
                        this.d.extra += stmts(f"def {f}({', '.join(f'x{i}_' for i in range(len(items)))}):\n if len(x{star}_) < {rest}: raise TypeError('not enough arguments for format string')\n if len(x{star}_) > {rest}: raise TypeError('not all arguments converted during string formatting')\n return {n.left.value!r} % ({', '.join(values)},)", n)
                        return at(ast.Call(ast.Name(f, ast.Load()), [x.value if isinstance(x, ast.Starred) else x for x in items], []), n)
                return n

            def visit_Call(self, n):
                self.generic_visit(n)
                if isinstance(n.func, ast.Name) and n.func.id in ("max", "min") and len(n.args) > 1 and any(isinstance(a, ast.Starred) for a in n.args):
                    n.args = [at(ast.List(n.args, ast.Load()), n)]
                    return n
                stars = [i for i, a in enumerate(n.args) if isinstance(a, ast.Starred)]
                if isinstance(n.func, ast.Name) and n.func.id == "zip" and len(n.args) > 1 and len(stars) == 1 and not n.keywords:
                    n.args = [at(ast.Starred(ast.List(n.args, ast.Load()), ast.Load()), n)]
                    return n
                if isinstance(n.func, ast.Name) and counts.get(n.func.id) and stars == [len(n.args) - 1] and not n.keywords and isinstance(n.args[-1].value, (ast.GeneratorExp, ast.ListComp)) and counts[n.func.id] >= len(n.args):
                    # Fill the remaining parameters from a list whose length is checked at run time.
                    f, first, rest = this.d.fresh("call"), len(n.args) - 1, counts[n.func.id] - len(n.args) + 1
                    ps = [f"x{i}_" for i in range(first)]
                    this.d.extra += stmts(f"def {f}({', '.join([*ps, 'rest_'])}):\n if len(rest_) != {rest}:\n  raise TypeError('wrong number of arguments')\n return {n.func.id}({', '.join([*ps, *(f'rest_[{i}]' for i in range(rest))])})", n)
                    g = n.args[-1].value
                    return at(ast.Call(ast.Name(f, ast.Load()), [*n.args[:-1], ast.ListComp(g.elt, g.generators)], []), n)
                busy = lambda x: any(isinstance(y, ast.Call) for y in ast.walk(x))
                if len(stars) == 1 and busy(n.args[stars[0]]) and any(busy(a) for a in n.args[:stars[0]]) and isinstance(n.func, ast.Attribute) and not isinstance(n.func.value, ast.Constant) and not (isinstance(n.func.value, ast.Name) and n.func.value.id in {c.name for c in this.classes}) and all(k.arg for k in n.keywords):
                    # Every argument is computed first, in order, by the call of a helper.
                    f = this.d.fresh("call")
                    ps = [f"x{i}_" for i in range(len(n.args))]
                    ks = [f"{k.arg}_k_" for k in n.keywords]
                    inner = ", ".join([("*" if i in stars else "") + p for i, p in enumerate(ps)] + [f"{k.arg}={v}" for k, v in zip(n.keywords, ks)])
                    this.d.extra += stmts(f"def {f}({', '.join(['o_', *ps, *ks])}):\n return o_.{n.func.attr}({inner})", n)
                    return at(ast.Call(ast.Name(f, ast.Load()), [n.func.value, *(a.value if isinstance(a, ast.Starred) else a for a in n.args), *(k.value for k in n.keywords)], []), n)
                return n
        Do().visit(self.module)

    def setattrs(self):
        """setattr(x, name, value) with a name computed by the program: one of the fields that the function names."""
        class Plain(ast.NodeTransformer):
            """object.__setattr__(x, "name", v), which also works on a frozen object."""
            def visit_Expr(self, n):
                c = n.value
                if isinstance(c, ast.Call) and ast.unparse(c.func) == "object.__setattr__" and len(c.args) == 3 and isinstance(c.args[1], ast.Constant) and str(c.args[1].value).isidentifier():
                    out = stmts("o_.f_ = v_", n)[0]
                    out.targets[0].value, out.targets[0].attr, out.targets[0].made, out.value = c.args[0], c.args[1].value, True, c.args[2]
                    return out
                return n
        Plain().visit(self.module)
        # Only names that some class of the program sets; any other name stops the program with an error.
        every = {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load)} | {s.target.id for c in self.classes for s in c.body if isinstance(s, ast.AnnAssign)}
        this = self
        direct = {id(n.value.func) for n in ast.walk(self.module) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call)}
        others = [n for n in ast.walk(self.module) if isinstance(n, ast.Name) and n.id == "setattr" and id(n) not in direct]
        if others:
            # Passed as a value, or called inside a lambda.
            for n in others:
                n.id = "setattr_"
            i = next((i for i, s in enumerate(self.module.body) if not isinstance(s, (ast.Import, ast.ImportFrom, ast.Expr))), 0)
            self.module.body[i:i] = stmts("def setattr_(o_, k_, v_):\n setattr(o_, k_, v_)", others[0])

        class Do(ast.NodeTransformer):
            f = None

            def visit_FunctionDef(self, f):
                old, self.f = self.f, f
                self.generic_visit(f)
                self.f = old
                return f

            def visit_Expr(self, s):
                n = s.value
                if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "setattr" and len(n.args) == 3):
                    return s
                if not isinstance(n.args[0], ast.Name):
                    o = this.d.fresh("object")
                    first = at(ast.Assign([ast.Name(o, ast.Store())], n.args[0]), s)
                    n.args[0] = at(ast.Name(o, ast.Load()), n)
                    rest = self.visit_Expr(s)
                    return [first, *(rest if isinstance(rest, list) else [rest])]
                x, key, value = n.args
                if isinstance(key, ast.Constant):
                    return at(ast.Assign([ast.Attribute(x, key.value, ast.Store())], value), s)
                made = [s.value for s in ast.walk(self.f or this.module) if isinstance(s, ast.Assign) and any(isinstance(t, ast.Name) and t.id == x.id for t in s.targets)]
                known = [c for c in this.classes if len(made) == 1 and isinstance(made[0], ast.Call) and isinstance(made[0].func, ast.Name) and made[0].func.id == c.name]
                fields = {s.target.id for c in known for s in c.body if isinstance(s, ast.AnnAssign)} or every
                given = self.f is not None and isinstance(key, ast.Name) and key.id in {a.arg for a in self.f.args.args}
                names = sorted({c.value for c in ast.walk(this.module if given or self.f is None else self.f) if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value in fields})
                before = []
                if isinstance(key, ast.IfExp) and isinstance(key.body, ast.Constant) and isinstance(key.orelse, ast.Constant):
                    names = sorted({key.body.value, key.orelse.value})
                    k = this.d.fresh("name")
                    before, key = [at(ast.Assign([ast.Name(k, ast.Store())], key), s)], at(ast.Name(k, ast.Load()), s)
                elif not isinstance(key, ast.Name):
                    k = this.d.fresh("name")
                    before, key = [at(ast.Assign([ast.Name(k, ast.Store())], key), s)], at(ast.Name(k, ast.Load()), s)
                if not names:
                    # The names come from elsewhere: any field of the class, when it is known, or one that some text names.
                    names = sorted(fields) if known else sorted({c.value for c in ast.walk(this.module) if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value in every})
                if not names or not isinstance(key, ast.Name):
                    raise Refused(s.lineno, "setattr with this name is not supported yet")
                v = this.d.fresh("value")
                out = stmts("native_stop('setattr is not supported yet for a name that the program computes')", s, K=key)
                for a in names:
                    test = stmts(f"if K == {a!r}: X.{a} = {v}\nelse: pass", s, K=key, X=x)[0]
                    test.orelse = out
                    out = [test]
                return [*before, at(ast.Assign([ast.Name(v, ast.Store())], value), s), *out]
        Do().visit(self.module)

    def either_iterator(self):
        """for x in (xs if c else reversed(xs)): both choices become iterators."""
        lazy = lambda x: isinstance(x, ast.GeneratorExp) or isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in ("reversed", "map", "filter", "zip", "enumerate")
        both = lambda x: isinstance(x, ast.IfExp) and (lazy(x.body) or lazy(x.orelse))
        homes = {id(n): f for f in ast.walk(self.module) if isinstance(f, ast.FunctionDef) for n in ast.walk(f)}
        for f in ast.walk(self.module):
            for part in ("body", "orelse", "finalbody"):
                body = getattr(f, part, None)
                if not isinstance(body, list):
                    continue
                for s, t in zip(list(body), body[1:]):
                    # A name that is only used by the loop that follows.
                    if isinstance(s, ast.Assign) and both(s.value) and isinstance(s.targets[0], ast.Name) and isinstance(t, ast.For) and isinstance(t.iter, ast.Name) and t.iter.id == s.targets[0].id and sum(isinstance(n, ast.Name) and n.id == t.iter.id for n in ast.walk(homes.get(id(s), self.module))) == 2:
                        t.iter = s.value
                        body.remove(s)
            if isinstance(f, ast.For) and isinstance(f.iter, ast.IfExp):
                for x in ("body", "orelse"):
                    setattr(f.iter, x, at(ast.Call(ast.Name("iter", ast.Load()), [getattr(f.iter, x)], []), f))

    def typed_dicts(self):
        gone = {c.name for c in self.classes if any(self.d.full(b) == "typing.TypedDict" for b in c.bases)}
        for c in self.classes:
            if any(isinstance(b, ast.Name) and b.id in gone for b in c.bases):
                gone.add(c.name)
        if not gone:
            return
        self.module.body = [s for s in self.module.body if not (isinstance(s, ast.ClassDef) and s.name in gone)]
        self.classes = [c for c in self.classes if c.name not in gone]
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in gone:
                n.func.id = "dict"

    # ----- with -----
    def withs(self):
        this = self

        class Do(ast.NodeTransformer):
            def visit_With(self, s):
                x, t = s.items[0].context_expr, s.items[0].optional_vars
                if len(s.items) > 1:
                    s.body = [at(ast.With(s.items[1:], s.body), s)]
                    s.items = s.items[:1]
                self.generic_visit(s)
                f = this.d.full(x.func) if isinstance(x, ast.Call) else None
                if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr in this.on_object:
                    return this.manager(s, at(ast.Call(ast.Name(x.func.attr, ast.Load()), [x.func.value, *x.args], x.keywords), x), t)
                if f == "contextlib.suppress":
                    kind = x.args[0] if len(x.args) == 1 else at(ast.Tuple(x.args, ast.Load()), x)
                    return at(ast.Try(s.body, [ast.ExceptHandler(kind, None, [ast.Pass()])], [], []), s)
                if f == "contextlib.redirect_stdout" and len(x.args) == 1 and not x.keywords:
                    if isinstance(x.args[0], ast.Name) and any(isinstance(n, ast.Name) and n.id == x.args[0].id for b in s.body for n in ast.walk(b)):
                        raise Refused(s.lineno, "reading the target of redirect_stdout inside the block is not supported yet")
                    to = this.d.fresh("target")
                    out = [at(ast.Assign([ast.Name(to, ast.Store())], x.args[0]), s)]
                    if t is not None:
                        out.append(at(ast.Assign([t], ast.Name(to, ast.Load())), s))
                    new = stmts(f"native_capture()\ntry:\n pass\nfinally:\n {to}.write(native_captured())", s)
                    new[1].body = s.body
                    return out + new
                if f == "decimal.localcontext" or f and f != "contextlib.nullcontext":
                    raise Refused(s.lineno, f"with {f} is not supported yet")
                if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in this.managers:
                    return this.manager(s, x, t)
                from desugar import own
                for n in own(s.body):
                    n.watched = isinstance(n, ast.Yield)
                cm = this.d.fresh("with")
                out = [at(ast.Assign([ast.Name(cm, ast.Store())], x), s)]
                out += [at(ast.Assign([t], stmts(f"{cm}.__enter__()", s)[0].value), s)] if t is not None else stmts(f"{cm}.__enter__()", s)
                body, after = contain(s.body, this.d.fresh, s)
                err = this.d.fresh("raised")
                new = stmts(f"try:\n pass\nexcept BaseException as {err}:\n if not {cm}.__exit__(None, {err}, None): raise\nelse:\n {cm}.__exit__(None, None, None)" if used else f"try:\n pass\nexcept BaseException:\n if not {cm}.__exit__(None, None, None): raise\nelse:\n {cm}.__exit__(None, None, None)", s)
                new[0].body = body
                return out + new + after

        used = False
        exits = [m for c in self.classes for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__exit__"]
        for m in exits:
            a = m.args
            if a.vararg:
                names = [f"a${i}" for i in range(3)]
                if any(isinstance(n, ast.Name) and n.id == a.vararg.arg for n in ast.walk(m)):
                    raise Refused(m.lineno, "using the arguments of __exit__ is not supported yet")
                a.args += [at(ast.arg(n), m) for n in names[:4 - len(a.args)]]
                a.vararg = None
            if any(isinstance(n, ast.Name) and n.id in [x.arg for x in a.args[1:]] for n in ast.walk(m)):
                self.exit_args(m)
                used = True
            if not any(isinstance(n, ast.Return) and n.value is not None for n in ast.walk(m)):
                m.body += stmts("return False", m.body[-1])
        Do().visit(self.module)

    def exit_args(self, m):
        """__exit__(self, kind, error, trace): the class is taken from the error, and the trace is not available."""
        kind, error, trace = (m.args.args[1:] + [None] * 3)[:3]
        if trace is None:
            raise Refused(m.lineno, "using the arguments of __exit__ is not supported yet")
        kind, error, trace = kind.arg, error.arg, trace.arg
        is_kind = lambda n: isinstance(n, ast.Name) and n.id == kind

        class Do(ast.NodeTransformer):
            def visit_Compare(self, n):
                if len(n.ops) == 1 and is_kind(n.left):
                    y = n.comparators[0]
                    if isinstance(y, ast.Constant) and y.value is None:
                        n.left = at(ast.Name(error, ast.Load()), n)
                    elif isinstance(n.ops[0], (ast.Is, ast.Eq)) and isinstance(y, ast.Name):
                        return stmts(f"{error} is not None and type({error}) is {y.id}", n)[0].value
                self.generic_visit(n)
                return n

            def visit_Call(self, n):
                if isinstance(n.func, ast.Name) and n.func.id == "issubclass" and len(n.args) == 2 and is_kind(n.args[0]):
                    n.func.id, n.args[0].id = "isinstance", error
                self.generic_visit(n)
                return n

            def visit_Attribute(self, n):
                if is_kind(n.value) and n.attr == "__name__":
                    return stmts(f"type({error}).__name__", n)[0].value
                self.generic_visit(n)
                return n

            def visit_BoolOp(self, n):
                n.values = [self.test(x) for x in n.values]
                self.generic_visit(n)
                return n

            def visit_If(self, n):
                n.test = self.test(n.test)
                self.generic_visit(n)
                return n

            visit_IfExp = visit_If

            def visit_UnaryOp(self, n):
                n.operand = self.test(n.operand) if isinstance(n.op, ast.Not) else n.operand
                self.generic_visit(n)
                return n

            def test(self, x):
                return stmts(f"{error} is not None", x)[0].value if is_kind(x) else x
        Do().visit(m)
        for n in ast.walk(m):
            if isinstance(n, ast.Name) and n.id in (kind, trace):
                raise Refused(n.lineno, f"this use of {n.id} in __exit__ is not supported yet")

    def manager(self, s, call, target):
        """The body of a @contextmanager function is copied around the with body."""
        f = copy.deepcopy(self.managers[call.func.id])
        yields = [n for n in inside(f.body) if isinstance(n, (ast.Yield, ast.YieldFrom))]
        places = [n for n in inside(f.body) if isinstance(n, ast.Expr) and n.value in yields]
        a = f.args
        if len(yields) != 1 or len(places) != 1 or any(isinstance(n, ast.Return) for n in inside(f.body)) or any(isinstance(x, ast.Starred) for x in call.args) or any(k.arg is None for k in call.keywords):
            raise Refused(s.lineno, "this context manager is not supported yet")
        # Which value each parameter gets, in the order of the call.
        plain = a.posonlyargs + a.args
        given = [(p.arg, v) for p, v in zip(plain, call.args)]
        if a.vararg:
            given.append((a.vararg.arg, at(ast.Tuple(call.args[len(plain):], ast.Load()), s)))
        named = {p.arg for p in a.args + a.kwonlyargs}
        given += [(k.arg, k.value) for k in call.keywords if k.arg in named]
        if a.kwarg:
            rest = [k for k in call.keywords if k.arg not in named]
            given.append((a.kwarg.arg, at(ast.Dict([ast.Constant(k.arg) for k in rest], [k.value for k in rest]), s)))
        have = [n for n, _ in given]
        low = dict(zip([p.arg for p in plain[len(plain) - len(a.defaults):]], a.defaults)) | {p.arg: d for p, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None}
        given += [(n, copy.deepcopy(d)) for n, d in low.items() if n not in have]
        params = [p.arg for p in [*plain, *a.kwonlyargs, *(x for x in (a.vararg, a.kwarg) if x)]]
        if sorted(n for n, _ in given) != sorted(params) or len(call.args) > len(plain) and not a.vararg:
            raise Refused(s.lineno, "this context manager does not take these arguments")
        names = set(params) | {n.id for n in inside(f.body) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
        names -= {x for n in inside(f.body) if isinstance(n, ast.Global) for x in n.names}
        new = {n: self.d.fresh(n) for n in names}
        for n in ast.walk(f):
            if isinstance(n, ast.Name) and n.id in new:
                n.id = new[n.id]
        body, after = contain(s.body, self.d.fresh, s)
        place = places[0]

        class Put(ast.NodeTransformer):
            def visit_Expr(self, e):
                if e is not place:
                    return e
                v = e.value.value or ast.Constant(None)
                return ([at(ast.Assign([target], v), s)] if target is not None else [at(ast.Expr(v), s)]) + body
        out = [at(ast.Assign([ast.Name(new[n], ast.Store())], v), s) for n, v in given]
        for x in f.body:
            r = Put().visit(x)
            out += r if isinstance(r, list) else [r]
        return out + after

    # ----- classes -----
    def iterator(self, c):
        """A class with __next__: iterating over it calls the method until StopIteration."""
        ms = {m.name: m for m in c.body if isinstance(m, ast.FunctionDef)}
        if "__next__" not in ms:
            return
        it = ms.get("__iter__")
        if it is not None and ast.unparse(it.body[-1]) == "return self":
            it.name = "iter$"
            if len(it.body) == 1:
                c.body.remove(it)
                start = ""
            else:
                it.body = it.body[:-1]
                start = " self.iter$()\n".replace("$", "_start")
                it.name = "iter_start"
            c.body += stmts(f"def __iter__(self):\n{start} while True:\n  try: v = self.__next__()\n  except StopIteration: return\n  yield v", c)

    def cached(self, c):
        for m in list(c.body):
            if isinstance(m, ast.FunctionDef) and [self.d.full(x) for x in m.decorator_list] == ["functools.cached_property"]:
                self.dropped(m.name)
                init = next((x for x in c.body if isinstance(x, ast.FunctionDef) and x.name == "__init__"), None)
                if init is None and any((self.d.full(x.func if isinstance(x, ast.Call) else x) or "") == "dataclasses.dataclass" for x in c.decorator_list):
                    # A field that the constructor, comparison and text of the object leave out.
                    n = m.name
                    m.name, m.decorator_list = n + "_make", []
                    c.body.insert(0, stmts(f"{n}_kept: object = X", c, X=at(ast.Call(ast.Name('field', ast.Load()), [], [ast.keyword(k, ast.Constant(v)) for k, v in (("default", None), ("init", False), ("repr", False), ("compare", False))]), c))[0])
                    c.body += stmts(f"@property\ndef {n}(self):\n if self.{n}_kept is None: self.{n}_kept = self.{n}_make()\n return self.{n}_kept\ndef {n}_drop(self): self.{n}_kept = None", m)
                    continue
                n = m.name
                m.name, m.decorator_list = n + "_make", []
                c.body += stmts(f"@property\ndef {n}(self):\n if not hasattr(self, '{n}_kept'): self.{n}_kept = self.{n}_make()\n return self.{n}_kept", m)
                if n in self.drops:
                    c.body += stmts(f"def {n}_drop(self):\n if hasattr(self, '{n}_kept'): del self.{n}_kept", m)

    def dropped(self, name):
        """x.__dict__.pop("name", None) and del x.name forget the value that a cached property holds."""
        def hit(s):
            if isinstance(s, ast.Expr) and isinstance(c := s.value, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "pop" and isinstance(d := c.func.value, ast.Attribute) and d.attr == "__dict__" and len(c.args) == 2 and isinstance(c.args[0], ast.Constant) and c.args[0].value == name:
                return d.value, False
            if isinstance(s, ast.Delete) and len(s.targets) == 1 and isinstance(t := s.targets[0], ast.Attribute) and t.attr == name:
                return t.value, True
        this = self

        class Do(ast.NodeTransformer):
            def visit(self, n):
                self.generic_visit(n)
                if found := hit(n):
                    x, must = found
                    this.drops |= {name}
                    out = [at(ast.Expr(ast.Call(ast.Attribute(x, name + "_drop", ast.Load()), [], [])), n)]
                    if must:
                        out[:0] = stmts(f"if not hasattr(X, '{name}_kept'): raise AttributeError({name!r})", n, X=copy.deepcopy(x))
                    return out
                return n
        Do().visit(self.module)

    def setters(self):
        names, gone = set(), set()
        for c in self.classes:
            for m in c.body:
                if isinstance(m, ast.FunctionDef) and len(m.decorator_list) == 1 and ast.unparse(m.decorator_list[0]) == f"{m.name}.setter":
                    names.add(m.name)
                    m.name, m.decorator_list = m.name + "_set", []
                elif isinstance(m, ast.FunctionDef) and len(m.decorator_list) == 1 and ast.unparse(m.decorator_list[0]) == f"{m.name}.deleter":
                    gone.add(m.name)
                    m.name, m.decorator_list = m.name + "_del", []
        if not names and not gone:
            return
        this = self

        class Do(ast.NodeTransformer):
            def visit_Assign(self, s):
                self.generic_visit(s)
                hit = [n for t in s.targets for n in ast.walk(t) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and n.attr in names]
                if not hit:
                    return s
                if hit != s.targets:
                    # self.name, x = pair: unpack into variables first.
                    late = []

                    class Take(ast.NodeTransformer):
                        def visit_Attribute(self, n):
                            if not any(n is h for h in hit):
                                return n
                            v = this.d.fresh("part")
                            late.append((n, v))
                            return at(ast.Name(v, ast.Store()), n)
                    s.targets = [Take().visit(t) for t in s.targets]
                    out = [s]
                    for n, v in late:
                        got = self.put(n, at(ast.Name(v, ast.Load()), n), s)
                        out += got if isinstance(got, list) else [got]
                    return out
                return self.put(hit[0], s.value, s)

            def visit_Delete(self, s):
                if not any(isinstance(t, ast.Attribute) and t.attr in gone for t in s.targets):
                    return s
                return [at(ast.Expr(ast.Call(ast.Attribute(t.value, t.attr + "_del", ast.Load()), [], [])) if isinstance(t, ast.Attribute) and t.attr in gone else ast.Delete([t]), s) for t in s.targets]

            def visit_AugAssign(self, s):
                self.generic_visit(s)
                t = s.target
                if not isinstance(t, ast.Attribute) or t.attr not in names:
                    return s
                if not isinstance(t.value, ast.Name):
                    raise Refused(s.lineno, "this assignment to a property is not supported yet")
                return self.put(t, ast.BinOp(ast.Attribute(copy.deepcopy(t.value), t.attr, ast.Load()), s.op, s.value), s)

            def visit_AnnAssign(self, s):
                return self.visit_Assign(at(ast.Assign([s.target], s.value), s)) if s.value is not None and isinstance(s.target, ast.Attribute) else s

            def put(self, t, v, s):
                return at(ast.Expr(ast.Call(ast.Attribute(t.value, t.attr + "_set", ast.Load()), [v], [])), s)
        for c in self.classes:
            mine = {m.name for m in c.body if isinstance(m, ast.FunctionDef)}
            for n in ast.walk(c):
                if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and n.attr in names and n.attr + "_set" not in mine and not c.bases and isinstance(n.value, ast.Name) and n.value.id == "self":
                    raise Refused(n.lineno, "a property with a setter that is a plain attribute in another class is not supported yet")
        Do().visit(self.module)

    def threads(self):
        """A thread that is only started and joined runs its target in place."""
        full = self.d.full
        if "threading" not in self.d.mods.values() and not any(v.startswith("threading.") for v in self.d.froms.values()):
            return
        made = {}

        class Do(ast.NodeTransformer):
            def visit_Assign(self, s):
                v = s.value
                if isinstance(v, ast.Call) and full(v.func) == "threading.Thread" and isinstance(s.targets[0], ast.Name):
                    made[s.targets[0].id] = v
                    return at(ast.Pass(), s)
                return s

            def visit_Expr(self, s):
                v = s.value
                if not isinstance(v, ast.Call):
                    return s
                if full(v.func) == "threading.stack_size":
                    return at(ast.Pass(), s)
                if isinstance(v.func, ast.Attribute):
                    t = v.func.value
                    t = made.get(t.id) if isinstance(t, ast.Name) else t if isinstance(t, ast.Call) and full(t.func) == "threading.Thread" else None
                    if t is not None:
                        kw = {k.arg: k.value for k in t.keywords}
                        if t.args or set(kw) - {"target", "args", "daemon", "name"} or v.func.attr not in ("start", "join") or not isinstance(kw.get("args", ast.Tuple([])), ast.Tuple):
                            raise Refused(s.lineno, "this use of threads is not supported yet")
                        if v.func.attr == "join":
                            return at(ast.Pass(), s)
                        return at(ast.Expr(ast.Call(kw["target"], kw["args"].elts if "args" in kw else [], [])), s)
                return s
        Do().visit(self.module)
        # The module is not needed any more.
        self.d.mods = {k: v for k, v in self.d.mods.items() if v != "threading"}
        self.module.body = [s for s in self.module.body if not (isinstance(s, ast.ImportFrom) and s.module == "threading")]
        for s in self.module.body:
            if isinstance(s, ast.Import):
                s.names = [a for a in s.names if a.name != "threading"] or [ast.alias("sys")]

    def by_name(self):
        """getattr(self, "visit_" + type(x).__name__)(x, ...) becomes a chain of tests on the class of x."""
        names = [c.name for c in self.classes]
        for c in self.classes:
            ms = {m.name for m in c.body if isinstance(m, ast.FunctionDef)}
            for f in [m for m in c.body if isinstance(m, ast.FunctionDef)]:
                is_get = lambda n: isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "getattr" and len(n.args) == 2 and isinstance(n.args[0], ast.Name) and n.args[0].id == me(f)
                gets = [n for n in inside(f.body) if is_get(n)]
                if len(gets) != 1:
                    continue
                # The method may be stored in a variable first.
                held = next((s for s in inside(f.body) if isinstance(s, ast.Assign) and s.value is gets[0] and isinstance(s.targets[0], ast.Name)), None)
                key = gets[0].args[1]
                parts = key.values if isinstance(key, ast.JoinedStr) else [key.left, key.right] if isinstance(key, ast.BinOp) and isinstance(key.op, ast.Add) else []
                parts = [p.value if isinstance(p, ast.FormattedValue) and p.conversion == -1 and not p.format_spec else p for p in parts]
                if len(parts) != 2 or not isinstance(parts[0], ast.Constant):
                    continue
                kind = parts[1]
                if not (isinstance(kind, ast.Attribute) and kind.attr == "__name__" and isinstance(kind.value, ast.Call) and ast.unparse(kind.value.func) == "type" and isinstance(kind.value.args[0], ast.Name)):
                    continue
                x, head = kind.value.args[0].id, parts[0].value
                calls = [n for n in inside(f.body) if isinstance(n, ast.Call) and (n.func is gets[0] or held and isinstance(n.func, ast.Name) and n.func.id == held.targets[0].id)]
                if len(calls) != 1 or not calls[0].args or ast.unparse(calls[0].args[0]) != x or calls[0].keywords:
                    continue
                n = calls[0]
                ps = [f"p{i}_" for i in range(len(n.args))]
                g = f"by_name_{head}"
                if g not in ms:
                    tests = "".join(f" if type(p0_) is {k}: return self_.{head}{k}({', '.join(ps)})\n" for k in names if head + k in ms)
                    c.body += stmts(f"def {g}(self_, {', '.join(ps)}):\n{tests} raise AttributeError(\"'{c.name}' object has no attribute '{head}\" + type(p0_).__name__ + \"'\")", f)
                    ms.add(g)
                n.func = at(ast.Attribute(ast.Name(me(f), ast.Load()), g, ast.Load()), n)
                if held:
                    held.__class__ = ast.Pass
                    held._fields = ()

    def raised_calls(self):
        """raise self.error(...), where that function returns a new exception: let the function raise it."""
        raised = {}
        for n in ast.walk(self.module):
            if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call):
                f = n.exc.func
                raised.setdefault(f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None, []).append(n)
        bases = {c.name for c in self.classes} | {"ValueError", "TypeError", "KeyError", "RuntimeError", "SyntaxError"}
        for name, sites in raised.items():
            fs = [f for f in ast.walk(self.module) if isinstance(f, ast.FunctionDef) and f.name == name]
            if len(fs) != 1 or name in bases:
                continue
            returns = [r for r in inside(fs[0].body) if isinstance(r, ast.Return)]
            made = lambda r: isinstance(r.value, ast.Call) and isinstance(r.value.func, ast.Name) and r.value.func.id in bases
            uses = sum(isinstance(n, ast.Attribute) and n.attr == name or isinstance(n, ast.Name) and n.id == name for n in ast.walk(self.module))
            if not returns or not all(made(r) for r in returns) or uses != len(sites):
                continue

            class Raise(ast.NodeTransformer):
                def visit_Return(self, r):
                    return at(ast.Raise(r.value, None), r)
            for i, s in enumerate(fs[0].body):
                fs[0].body[i] = Raise().visit(s)
            fs[0].returns = None
            hit = {id(n) for n in sites}

            class Call(ast.NodeTransformer):
                def visit_Raise(self, r):
                    return [at(ast.Expr(r.exc), r), *stmts("raise RuntimeError('unreachable')", r)] if id(r) in hit else r
            Call().visit(self.module)

    def dispatch(self):
        """TABLE[type(x)](x, ...) with a constant table of classes becomes a chain of tests, so each handler sees its own class."""
        names = {c.name for c in self.classes}
        parents = {b.id for c in self.classes for b in c.bases if isinstance(b, ast.Name)}
        homes = [(None, self.module.body, s) for s in self.module.body] + [(c, body, s) for c in self.classes for body in [c.body, *[m.body for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"]] for s in body]
        for c, body, s in homes:
            if not (isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.value, ast.Dict) and s.value.keys and all(isinstance(k, ast.Name) and k.id in names - parents for k in s.value.keys)):
                continue
            t = s.targets[0]
            if isinstance(t, ast.Name):
                key = t.id
            elif isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and c is not None:
                key = t.attr
            else:
                continue
            is_table = lambda n: isinstance(n, ast.Attribute) and n.attr == key or isinstance(n, ast.Name) and n.id == key and c is None
            uses = [n for n in ast.walk(self.module) if is_table(n) and n is not t]

            def fits(n):
                f = n.func
                return isinstance(f, ast.Subscript) and is_table(f.value) and isinstance(f.slice, ast.Call) and isinstance(f.slice.func, ast.Name) and f.slice.func.id == "type" and n.args and not n.keywords and ast.dump(f.slice.args[0]) == ast.dump(n.args[0]) and isinstance(n.args[0], ast.Name)
            calls = [n for n in ast.walk(self.module) if isinstance(n, ast.Call) and fits(n)]
            if not calls or len(calls) != len(uses) or len({len(n.args) for n in calls}) != 1:
                continue
            if c is not None and any(not (isinstance(n.func.value.value, ast.Name) and n.func.value.value.id == "self") or not any(n is x for x in ast.walk(c)) for n in calls):
                continue
            ps = [f"p{i}_" for i in range(len(calls[0].args))]
            f = f"by_class_{key}"
            new = stmts(f"def {f}({', '.join((['self'] if c else []) + ps)}): raise KeyError(type(p0_).__name__)", s)[0]
            tests = []
            for k, v in zip(s.value.keys, s.value.values):
                if isinstance(v, ast.Lambda) and len(v.args.args) == len(ps) and not v.args.defaults:
                    swap = {a.arg: p for a, p in zip(v.args.args, ps)}
                    e = copy.deepcopy(v.body)
                    for n in ast.walk(e):
                        if isinstance(n, ast.Name) and n.id in swap:
                            n.id = swap[n.id]
                else:
                    e = at(ast.Call(v, [ast.Name(p, ast.Load()) for p in ps], []), v)
                tests += stmts("if type(p0_) is K: return V", v, K=k, V=e)
            new.body = tests + new.body
            body[body.index(s)] = at(ast.Pass(), s)
            (c.body if c else self.module.body).append(new)
            if c is None:
                self.module.body.remove(new)
                self.module.body.insert(next(i for i, x in enumerate(self.module.body) if isinstance(x, (ast.FunctionDef, ast.ClassDef))), new)
            for n in calls:
                n.func = at(ast.Attribute(n.func.value.value, f, ast.Load()) if c else ast.Name(f, ast.Load()), n)

    def synthetic(self, text, n):
        c = stmts(text, n)[0]
        if all(c.name != x.name for x in self.classes):
            self.classes.append(c)
        return at(ast.Call(ast.Name(c.name, ast.Load()), [], []), n)

    drops = frozenset()

    def takes_all(self, d):
        """Is d a decorator of the program whose function takes (self, *args), perhaps with **options that it only hands on?"""
        d = d.func if isinstance(d, ast.Call) else d
        f = next((s for s in self.module.body if isinstance(s, ast.FunctionDef) and isinstance(d, ast.Name) and s.name == d.id), None)
        inside = [g for g in ast.walk(f) if isinstance(g, ast.FunctionDef) and g is not f] if f else []
        return bool(inside) and inside[-1].args.vararg is not None and len(inside[-1].args.args) == 1 and not inside[-1].args.kwonlyargs and inside[-1].args.kwarg is None

    def keeps_signature(self, d):
        """Is d a decorator of the program whose function hands (*args), or (self, *args), on to the method?"""
        f = next((s for s in self.module.body if isinstance(s, ast.FunctionDef) and isinstance(d, ast.Name) and s.name == d.id), None)
        inside = [g for g in ast.walk(f) if isinstance(g, ast.FunctionDef) and g is not f] if f else []
        return len(inside) == 1 and inside[0].args.vararg is not None and len(inside[0].args.args) < 2 and not inside[0].args.kwonlyargs

    def takes_self(self, m):
        """For a method with a decorator whose function takes (*args, **options) and only hands them on: a copy of the decorator that takes (self, *args)."""
        d = m.decorator_list[0]
        i = next((i for i, s in enumerate(self.module.body) if isinstance(s, ast.FunctionDef) and isinstance(d, ast.Name) and s.name == d.id), None)
        if i is None or any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == m.name and n.keywords for n in ast.walk(self.module)):
            return False
        f = copy.deepcopy(self.module.body[i])
        inside = [g for g in ast.walk(f) if isinstance(g, ast.FunctionDef) and g is not f]
        if len(inside) != 1 or not inside[0].args.vararg or inside[0].args.args or inside[0].args.kwonlyargs:
            return False
        g = inside[0]
        va, kw = g.args.vararg.arg, g.args.kwarg.arg if g.args.kwarg else None
        for n in ast.walk(g):
            if isinstance(n, ast.Call):
                n.args = [y for x in n.args for y in ([at(ast.Name("self_", ast.Load()), n), x] if isinstance(x, ast.Starred) and isinstance(x.value, ast.Name) and x.value.id == va else [x])]
                n.keywords = [k for k in n.keywords if not (k.arg is None and isinstance(k.value, ast.Name) and k.value.id == kw)]
        spread = {id(n.value) for n in ast.walk(g) if isinstance(n, ast.Starred)}
        if any(isinstance(n, ast.Name) and (n.id == kw or n.id == va and id(n) not in spread) for n in ast.walk(g)):
            return False
        g.args.args, g.args.kwarg = [at(ast.arg("self_"), g)], None
        f.name = f"{f.name}${m.name}"
        self.lifted.append((self.module.body[i], f))
        m.decorator_list = [at(ast.Name(f.name, ast.Load()), d)]
        return True

    def streams(self):
        """sys.stdout or print passed around as a value, list.append bound to its list, and object() as a unique value."""
        kinds = {c.name for c in self.classes}
        made = {n.name for n in ast.walk(self.module) if isinstance(n, (ast.FunctionDef, ast.ClassDef))} | {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load)}
        bound = {n.id for n in ast.walk(self.module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)} | made | {n.arg for n in ast.walk(self.module) if isinstance(n, ast.arg)}
        this, full = self, self.d.full
        skip = set()
        modules = {a.asname or a.name for n in ast.walk(self.module) if isinstance(n, ast.Import) for a in n.names}
        methods = {}
        for c in self.classes:
            for m in c.body:
                if isinstance(m, ast.FunctionDef):
                    methods.setdefault(m.name, []).append(m)
        assigned = {n.attr for n in ast.walk(self.module) if isinstance(n, ast.Attribute) and not isinstance(n.ctx, ast.Load)}
        methods = {k: v[0] for k, v in methods.items() if len(v) == 1 and not v[0].decorator_list and not v[0].args.kwonlyargs and k not in assigned}
        fields = getattr(self.module, "class_values", set()) | {s.target.id for c in self.classes for s in c.body if isinstance(s, ast.AnnAssign)} | {w for n in ast.walk(self.module) if isinstance(n, ast.Call) and "namedtuple" in ast.unparse(n.func) for x in ast.walk(n) if isinstance(x, ast.Constant) and isinstance(x.value, str) for w in x.value.replace(",", " ").split()}
        for n in ast.walk(self.module):
            if isinstance(n, ast.Attribute):
                skip.add(id(n.value))
            if isinstance(n, ast.Call):
                skip.add(id(n.func))
                skip |= {id(k.value) for k in n.keywords if k.arg == "file"}
                if (full(n.func) or "").startswith("csv."):
                    skip |= {id(a) for a in n.args}

        # Found out later, from the type of the object.
        by = {c.name: c for c in self.classes}

        def owner(c, m):
            for s in by[c].body if c in by else ():
                if isinstance(s, ast.FunctionDef) and s.name == m:
                    return s
            return next((g for b in (by[c].bases if c in by else ()) if (g := owner(ast.unparse(b), m))), None)
        asked = {(*h[1:4], h[0].split(".")[-1]): g for h in self.module.hints if h[0].startswith("bound:") and (g := owner(*h[0][6:].split(".")))}
        # The program's own method of that name does not have to be meant: date.day, Fraction.numerator.
        known = {"year", "month", "day", "hour", "minute", "second", "microsecond", "days", "seconds", "microseconds", "numerator", "denominator", "real", "imag", "args", "maxlen", "pattern", "string", "groups"}
        libs = {a.name for n in ast.walk(self.module) if isinstance(n, ast.Import) for a in n.names} | {n.module for n in ast.walk(self.module) if isinstance(n, ast.ImportFrom)}
        for lib, names in (("datetime", ("year", "month", "day", "hour", "minute", "second", "microsecond", "days", "seconds", "microseconds")), ("fractions", ("numerator", "denominator")), ("collections", ("maxlen",)), ("re", ("pattern", "string", "groups"))):
            if lib not in libs:
                known -= set(names)
        if any("Enum" in ast.unparse(b) or "Flag" in ast.unparse(b) for c in self.classes for b in c.bases):
            known |= {"name", "value"}

        class Do(ast.NodeTransformer):
            def visit_Attribute(self, n):
                self.generic_visit(n)
                if id(n) in skip or not isinstance(n.ctx, ast.Load):
                    return n
                if n.attr in ("append", "add", "extend", "appendleft") and n.attr not in made and n.attr not in fields and ast.unparse(n.value) not in modules and not (isinstance(n.value, ast.Name) and n.value.id in ("list", "set", "deque")):
                    # The list is looked up now, and the function keeps it.
                    f = this.d.fresh("bound")
                    this.d.extra += stmts(f"def {f}(xs_):\n def put_(x_): xs_.{n.attr}(x_)\n return put_", n)
                    this.d.extra[-1].body[0].bound = n.attr
                    return at(ast.Call(ast.Name(f, ast.Load()), [n.value], []), n)
                if isinstance(n.value, ast.Name) and n.value.id in ("str", "list", "dict", "set", "frozenset") and n.value.id not in bound and n.attr in UNBOUND:
                    ps = UNBOUND[n.attr]
                    f = this.d.fresh("unbound")
                    this.d.extra += stmts(f"def {f}(o_{', ' * bool(ps)}{ps}): return o_.{n.attr}({ps.split('=')[0]})" + f" if a_ is not None else o_.{n.attr}()" * ("=" in ps), n)
                    return at(ast.Name(f, ast.Load()), n)
                if n.attr in BOUND and n.attr not in made and n.attr not in fields and n.attr not in methods and ast.unparse(n.value) not in modules and not full(n) and not (isinstance(n.value, ast.Name) and n.value.id in ("str", "list", "dict", "set", "int")):
                    ps = BOUND[n.attr]
                    f = this.d.fresh("bound")
                    this.d.extra += stmts(f"def {f}(o_):\n def call_({ps}): return o_.{n.attr}({ps.replace("=None", "")})\n return call_", n)
                    this.d.extra[-1].body[0].bound = n.attr
                    return at(ast.Call(ast.Name(f, ast.Load()), [n.value], []), n)
                hint = asked.get((*place(n)[:3], n.attr))
                if hint or n.attr in methods and n.attr not in fields and n.attr not in known and ast.unparse(n.value) not in modules and not full(n) and not (isinstance(n.value, ast.Name) and (n.value.id == "self" or n.value.id in kinds)):
                    a = (hint or methods[n.attr]).args
                    if hint and hint.decorator_list and not a.kwonlyargs and all(this.takes_all(d) for d in hint.decorator_list) and len(hint.decorator_list) == 1:
                        # The decorator's function takes any arguments, and the method sees whether they fit.
                        hint.keeps_args = True
                        f = this.d.fresh("bound")
                        this.d.extra += stmts(f"def {f}(o_):\n def call_(*args_): return o_.{n.attr}(*args_)\n return call_", n)
                        this.d.extra[-1].body[0].bound = n.attr
                        return at(ast.Call(ast.Name(f, ast.Load()), [n.value], []), n)
                    if a.kwonlyargs or hint and hint.decorator_list:
                        raise Refused(n.lineno, f"using the method {n.attr} as a value is not supported yet")
                    if not all(isinstance(d, ast.Constant) for d in a.defaults):
                        raise Refused(n.lineno, f"using the method {n.attr} as a value is not supported yet, because of its default values")
                    first = len(a.args) - len(a.defaults)
                    ps = [f"{x.arg}_" for x in a.args[1:]] + ([f"*{a.vararg.arg}_"] if a.vararg else [])
                    given = [p + (f"={ast.unparse(a.defaults[i - first])}" if first <= i < len(a.args) else "") for i, p in enumerate(ps, 1)]
                    f = this.d.fresh("bound")
                    this.d.extra += stmts(f"def {f}(o_):\n def call_({', '.join(given)}): return o_.{n.attr}({', '.join(ps)})\n return call_", n)
                    this.d.extra[-1].body[0].bound = n.attr
                    this.d.extra[-1].body[0].called = next(f"{c.name}.{n.attr}" for c in this.classes if any(m is (hint or methods[n.attr]) for m in c.body))
                    return at(ast.Call(ast.Name(f, ast.Load()), [n.value], []), n)
                if full(n) == "sys.stdout":
                    return this.synthetic("class Stdout_:\n def write(self, text): return sys.stdout.write(text)\n def flush(self): pass", n)
                if full(n) == "sys.stderr":
                    return this.synthetic("class Stderr_:\n def write(self, text): return sys.stderr.write(text)\n def flush(self): pass", n)
                if full(n) == "sys.stdout.write" or ast.unparse(n) == "sys.stdout.write":
                    return stmts("lambda text_: sys.stdout.write(text_)", n)[0].value
                return n

            def visit_Call(self, n):
                self.generic_visit(n)
                if isinstance(n.func, ast.Name) and n.func.id == "object" and not n.args and not n.keywords:
                    return this.synthetic("class Object_:\n pass", n)
                return n
        old = len(self.classes)
        Do().visit(self.module)
        # NotImplemented as an ordinary value, outside the operators of a class.
        within = {id(n) for c in self.classes for m in c.body if isinstance(m, ast.FunctionDef) and m.name.startswith("__") for n in ast.walk(m)}
        marks = [n for n in ast.walk(self.module) if isinstance(n, ast.Name) and n.id == "NotImplemented" and id(n) not in within]
        made = []
        if marks:
            made = stmts("NotImplemented_ = X", marks[0], X=self.synthetic("class NotImplementedType_:\n pass", marks[0]))
            for n in marks:
                n.id = "NotImplemented_"
        i = next((i for i, s in enumerate(self.module.body) if not isinstance(s, (ast.Import, ast.ImportFrom, ast.Expr))), 0)
        self.module.body[i:i] = self.classes[old:] + made

    def unbound(self):
        """Class.method used as a value, or called with the object as its first argument."""
        ms = {(c.name, m.name): m for c in self.classes for m in c.body if isinstance(m, ast.FunctionDef) and all(self.keeps_signature(d) for d in m.decorator_list) and not m.name.startswith("__")}
        def known(f, n):
            f.called, f.unbound = f"{n.value.id}.{n.attr}", True
            return f
        special = {(c.name, m.name) for c in self.classes for m in c.body if isinstance(m, ast.FunctionDef) and m.name.startswith("__") and m.name != "__init__" and len(m.args.args) == 2 and not m.args.defaults}
        shown = {(c.name, m.name) for c in self.classes for m in c.body if isinstance(m, ast.FunctionDef) and m.name in ("__str__", "__repr__", "__len__")}
        called, heads = set(), set()
        # In a class body, a method is named without its class.
        for c in self.classes:
            for s in c.body:
                if isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value is not None and (not isinstance(s.value, ast.Name) or isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Subscript)):
                    for n in ast.walk(s.value):
                        if isinstance(n, ast.Name) and (c.name, n.id) in ms and ms[c.name, n.id].lineno <= s.lineno:
                            n.__class__, n.value, n.attr, n.ctx = ast.Attribute, at(ast.Name(c.name, ast.Load()), n), n.id, ast.Load()

        class Do(ast.NodeTransformer):
            def visit_Call(self, n):
                f = n.func
                heads.add(id(f))
                if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and (f.value.id, f.attr) in special and len(n.args) == 2 and not n.keywords and not any(isinstance(x, ast.Starred) for x in n.args):
                    f.value = n.args.pop(0)
                called.update(map(id, [f, *n.args, *(k.value for k in n.keywords)]))
                if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and (f.value.id, f.attr) in ms and n.args and not isinstance(n.args[0], ast.Starred):
                    f.value = n.args.pop(0)
                self.generic_visit(n)
                return n

            def visit_Attribute(self, n):
                self.generic_visit(n)
                if isinstance(n.value, ast.Name) and n.value.id == "str" and n.attr in ("upper", "lower", "strip", "title", "capitalize", "swapcase", "isdigit", "isalpha", "isupper", "islower") and id(n) not in called:
                    return known(stmts(f"lambda s_: s_.{n.attr}()", n)[0].value, n)
                if isinstance(n.value, ast.Name) and (n.value.id, n.attr) in special and id(n) not in heads and isinstance(n.ctx, ast.Load):
                    return known(stmts(f"lambda a_, b_: a_.{n.attr}(b_)", n)[0].value, n)
                if isinstance(n.value, ast.Name) and (n.value.id, n.attr) in shown and id(n) not in heads and isinstance(n.ctx, ast.Load):
                    return at(ast.Name(n.attr.strip("_"), ast.Load()), n)
                if not (isinstance(n.value, ast.Name) and (n.value.id, n.attr) in ms and isinstance(n.ctx, ast.Load)):
                    return n
                a = ms[n.value.id, n.attr].args
                if (a.vararg or a.defaults and id(n) not in called) and not a.kwarg:
                    ps = [f"{x.arg}_" for x in a.args] + ([f"{a.vararg.arg}_"] if a.vararg else [])
                    f = known(stmts(f"lambda {', '.join(ps)}: {ps[0]}.{n.attr}({', '.join(ps[1:-1] + ['*' + ps[-1]] if a.vararg else ps[1:])})", n)[0].value, n)
                    f.optional, f.rest = [copy.deepcopy(d) for d in a.defaults], bool(a.vararg)
                    return f
                ps = [f"{x.arg}_" for x in a.args[:len(a.args) - len(a.defaults)]]
                return known(stmts(f"lambda {', '.join(ps)}: {ps[0]}.{n.attr}({', '.join(ps[1:])})", n)[0].value, n)
        Do().visit(self.module)

    def special(self):
        """A copy of a function for each class passed to it, or for each list or object that it changes."""
        kinds = {c.name for c in self.classes}
        homes = [(self.module.body, s) for s in self.module.body] + [(c.body, s) for c in self.classes for s in c.body]
        defs = {}
        for body, f in homes:
            if isinstance(f, ast.FunctionDef):
                defs.setdefault(f.name, []).append((body, f))
        index = None  # where each name, attribute and call is; made again after a change
        for name, found in defs.items():
            if index is None:
                names, attrs, called = index = {}, {}, {}
                for i, n in enumerate(ast.walk(self.module)):
                    if isinstance(n, ast.Name):
                        names.setdefault(n.id, []).append(n)
                    elif isinstance(n, ast.Attribute):
                        attrs.setdefault(n.attr, []).append(n)
                    elif isinstance(n, ast.Call):
                        called[id(n.func)] = i, n
            if len(found) != 1 or name.startswith("__"):
                continue
            body, f = found[0]
            deco = [ast.unparse(d) for d in f.decorator_list]
            if deco not in ([], ["staticmethod"]) or f.args.vararg or f.args.kwarg:
                continue
            ps = [a.arg for a in f.args.args]
            if body is not self.module.body and not deco:
                ps = ps[1:]
            if body is self.module.body:
                uses = names.get(name, [])
            elif any(hasattr(t, name) for t in (str, list, dict, set, tuple, bytes, collections.Counter, collections.deque)):
                continue  # x.name() may be a call on a value of a built-in type
            else:
                uses = attrs.get(name, [])
            calls = [n for _, n in sorted((called[id(u)] for u in uses if id(u) in called), key=lambda c: c[0])]
            if body is not self.module.body and any(n.keywords for n in calls) and any(hasattr(t, name) for t in LIBRARY):
                continue  # x.name(a=1) may be a call on a value from a module, with its parameters in another order
            for n in calls:
                # A class or a list given by name is found at its place too.
                while n.keywords and len(n.args) < len(ps) and n.keywords[0].arg == ps[len(n.args)] and not any(isinstance(x, ast.Starred) for x in n.args):
                    n.args.append(n.keywords.pop(0).value)
                    index = None
            if not calls or len(calls) != len(uses) or any(isinstance(a, ast.Starred) for n in calls for a in n.args) or any(c is n for c in calls for n in ast.walk(f)):
                continue
            stored = {n.id for n in ast.walk(f) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)}
            by_class, changed = [], []
            for i, p in enumerate(ps):
                if p in stored or any(len(n.args) <= i for n in calls):
                    continue
                if all(isinstance(n.args[i], ast.Name) and n.args[i].id in kinds for n in calls):
                    by_class.append(i)
                elif any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == p and (n.attr in ("append", "add", "insert", "extend") or not isinstance(n.ctx, ast.Load)) for n in ast.walk(f)):
                    if all(isinstance(n.args[i], (ast.Name, ast.Attribute)) for n in calls):
                        changed.append(i)
                elif all(isinstance(n.args[i], ast.Attribute) for n in calls) and len({n.args[i].attr for n in calls}) > 1 and any(isinstance(n, (ast.For, ast.comprehension)) and isinstance(n.iter, ast.Name) and n.iter.id == p for n in ast.walk(f)):
                    changed.append(i)
            if not by_class and (len(calls) < 2 or sum(isinstance(n, ast.stmt) for n in ast.walk(f)) > 25):
                continue
            key = lambda n: tuple(ast.unparse(n.args[i]) for i in by_class + changed)
            keys = list(dict.fromkeys(key(n) for n in calls))
            if not by_class + changed or not (2 <= len(keys) <= 8 or by_class):
                continue
            new, index = [], None
            for j, k in enumerate(keys):
                g = copy.deepcopy(f)
                g.name = f"{name}_{j}_"
                swap = {ps[i]: v for i, v in zip(by_class, k)}
                for n in ast.walk(g):
                    if isinstance(n, ast.Name) and n.id in swap:
                        n.id = swap[n.id]
                g.args.args = [a for a in g.args.args if a.arg not in swap]
                new.append(g)
                for n in calls:
                    if key(n) == k and not hasattr(n, "special"):
                        n.special = g.name
            for n in calls:
                n.args = [a for i, a in enumerate(n.args) if i not in by_class]
                if isinstance(n.func, ast.Name):
                    n.func.id = n.special
                else:
                    n.func.attr = n.special
            i = body.index(f)
            body[i:i + 1] = new

    def dispatchers(self, up):
        """A method such as visit(), which looks up self.visit_x by a computed name: a copy for each derived class, which has other methods."""
        for c in self.classes:
            for f in [f for f in c.body if isinstance(f, ast.FunctionDef) and f.args.args and not f.decorator_list]:
                this = f.args.args[0].arg
                if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "getattr" and len(n.args) > 1 and ast.unparse(n.args[0]) == this and not isinstance(n.args[1], ast.Constant) for n in ast.walk(f)) and not any(is_super(n) for n in ast.walk(f)):
                    for d in self.classes:
                        # The nearest class that has the method is the one it comes from.
                        near = next((x for x in up(d) if any(isinstance(m, ast.FunctionDef) and m.name == f.name for m in x.body)), None)
                        if d is not c and near is c:
                            d.body.append(copy.deepcopy(f))

    def missing_attribute(self, n, plain):
        """The function that a getattr() with an unknown name ends in."""
        if not any(isinstance(s, ast.FunctionDef) and s.name == "missing_attribute" for s in self.d.extra):
            self.d.extra += stmts(f"def missing_attribute(k):\n if k in {(*sorted(plain | {m.name for c in self.classes for m in c.body if isinstance(m, ast.FunctionDef)}), '')!r}: native_stop('getattr is not supported yet for a name that the program computes')\n raise AttributeError('object has no attribute ' + repr(k))", n)

    def getattrs(self):
        """getattr(x, name) with a name computed by the program: a method of the class of x, or a field that some text in the program names."""
        plain = {n.attr for c in self.classes for n in ast.walk(c) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)} | {s.target.id for c in self.classes for s in c.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
        options = getattr(self.module, "option_fields", {})  # what argparse fills in, by the class that stands for its result
        plain |= {k for c in self.classes for k in options.get(c.name, ())}
        texts = {n.value for n in ast.walk(self.module) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        # Also "a b c".split() and a loop over "xyz", when every part names a field.
        texts |= {w for t in texts for ws in (t.replace(",", " ").split(), [*t]) if len(ws) > 1 and plain.issuperset(ws) for w in ws}
        # Options: --only-new names the field only_new or only-new without its dashes.
        texts |= {w for t in texts if t.startswith("-") for w in (t.lstrip("-"), t.lstrip("-").replace("-", "_")) if w in plain}
        this = self
        by = {c.name: c for c in self.classes}
        up = lambda c: [c] + [y for b in c.bases if isinstance(b, ast.Name) and b.id in by for y in up(by[b.id])]
        self.dispatchers(up)
        made = {}
        for n in ast.walk(self.module):
            for t in n.targets if isinstance(n, ast.Assign) else ():
                if isinstance(t, ast.Name):
                    made.setdefault(t.id, []).append(n.value.func.id if isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name) else None)

        called = {id(n.func): n for n in ast.walk(self.module) if isinstance(n, ast.Call)}
        puts = {}
        for n in ast.walk(self.module):
            for t in n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, (ast.AnnAssign, ast.NamedExpr)) else ():
                if isinstance(t, ast.Attribute):
                    puts.setdefault(t.attr, []).append(n)
        around = {id(n): g for g in ast.walk(self.module) if isinstance(g, ast.FunctionDef) for n in ast.walk(g)}

        def class_of(x, f, seen=()):
            """The names of the classes that x may be an object of, as far as assignments and annotations show, or None."""
            says = lambda a: {y.id for y in ast.walk(a) if isinstance(y, ast.Name)} | {y.value for y in ast.walk(a) if isinstance(y, ast.Constant) and isinstance(y.value, str)}
            if isinstance(x, ast.Constant) and x.value is None:
                return set()
            if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in by:
                return {x.func.id}
            if ast.dump(x) in seen:
                return set()
            if isinstance(x, ast.Attribute):
                values = [(n, around.get(id(n))) for n in puts.get(x.attr, ())]
            elif isinstance(x, ast.Name) and f is not None:
                a = next((a for a in ast.walk(f) if isinstance(a, ast.arg) and a.arg == x.id), None)
                if a is not None:
                    return says(a.annotation) & {*by} or None if a.annotation is not None else None
                stores = [n for n in ast.walk(f) if isinstance(n, ast.Name) and n.id == x.id and not isinstance(n.ctx, ast.Load)]
                values = [(n, f) for n in ast.walk(f) if isinstance(n, ast.Assign) and len(n.targets) == 1 and any(n.targets[0] is s for s in stores) or isinstance(n, (ast.AnnAssign, ast.NamedExpr)) and any(n.target is s for s in stores)]
                if len(values) != len(stores):
                    return None
            else:
                return None
            out = set()
            for n, g in values:
                if isinstance(n, ast.AnnAssign) and says(n.annotation) & {*by}:
                    out |= says(n.annotation) & {*by}
                    continue
                more = class_of(n.value, g, (*seen, ast.dump(x))) if n.value is not None else None
                if more is None:
                    return None
                out |= more
            return out or None

        class Do(ast.NodeTransformer):
            cls = None

            fn = None

            def visit_FunctionDef(self, f):
                outer, self.fn = self.fn, self.fn or f
                self.generic_visit(f)
                self.fn = outer
                return f

            def visit_ClassDef(self, c):
                self.cls = c
                self.generic_visit(c)
                self.cls = None
                return c

            def spread(self, n):
                """getattr(x, name)(*args) with x of some class: a call for each method that some text names."""
                g = n.func
                if not (isinstance(g, ast.Call) and isinstance(g.func, ast.Name) and g.func.id == "getattr" and len(g.args) == 2 and not g.keywords and any(isinstance(a, ast.Starred) for a in n.args) and isinstance(g.args[0], ast.Name) and isinstance(g.args[1], ast.Name)):
                    return None
                x, key = g.args
                if x.id == "self" or len(set(made.get(x.id, [None]))) == 1 and made.get(x.id, [None])[0] in by or len(class_of(x, self.fn) or ()) == 1:
                    return None
                named = sorted({m.name for c in this.classes for m in c.body if isinstance(m, ast.FunctionDef) and m.name in texts and not m.name.startswith("_")
                                and (m.args.vararg or len(m.args.args) > sum(not isinstance(a, ast.Starred) for a in n.args))})
                if not named or plain & set(named):
                    return None
                out = stmts("missing_attribute(K)", n, K=key)[0].value
                this.missing_attribute(n, plain)
                for k in named:
                    call = at(ast.Call(at(ast.Attribute(copy.deepcopy(x), k, ast.Load()), n), copy.deepcopy(n.args), copy.deepcopy(n.keywords)), n)
                    out = stmts(f"C if K == {k!r} else R", n, C=call, K=key, R=out)[0].value
                return out

            def visit_Call(self, n):
                many = self.spread(n)
                if many is not None:
                    return self.generic_visit(many)
                self.generic_visit(n)
                if isinstance(n.func, ast.Attribute) and hasattr(n.func.value, "by_name"):
                    # getattr(x, name).append(y): a call for each field, because the fields may have different types.
                    def called_on(x):
                        if isinstance(x, ast.IfExp):
                            x.body, x.orelse = called_on(x.body), called_on(x.orelse)
                            return x
                        if isinstance(x, ast.Call) or x.attr in methods:
                            this.missing_attribute(n, plain)
                            return x if isinstance(x, ast.Call) else stmts("missing_attribute(K)", n, K=ast.Constant(x.attr))[0].value
                        return at(ast.Call(at(ast.Attribute(x, n.func.attr, ast.Load()), n), copy.deepcopy(n.args), copy.deepcopy(n.keywords)), n)
                    methods = n.func.value.by_name
                    return called_on(n.func.value)
                if not (isinstance(n.func, ast.Name) and n.func.id in ("getattr", "hasattr") and len(n.args) in (2, 3)):
                    return n
                x, key = n.args[:2]
                if isinstance(key, ast.Constant) and n.func.id == "getattr" and len(n.args) == 2:
                    return at(ast.Attribute(x, key.value, ast.Load()), n)
                if isinstance(key, ast.Constant) and isinstance(key.value, str) and any(isinstance(m, ast.FunctionDef) and m.name == "__getattr__" for c in this.classes for m in c.body):
                    # The class may answer for any name, so the only way to know is to ask it.
                    has = n.func.id == "hasattr"
                    f = f"{'has' if has else 'get'}_attr_{key.value}_"
                    if not any(isinstance(s, ast.FunctionDef) and s.name == f for s in this.d.extra):
                        this.d.extra += stmts(f"def {f}(x_{'' if has else ', other_'}):\n try:\n  value_ = x_.{key.value}\n except AttributeError:\n  return {'False' if has else 'other_'}\n return {'True' if has else 'value_'}", n)
                    n.func, n.args = at(ast.Name(f, ast.Load()), n), [x, *n.args[2:]]
                    return n
                if isinstance(key, ast.Constant) or not isinstance(x, (ast.Name, ast.Attribute)):
                    return n
                head = key.values[0].value if isinstance(key, ast.JoinedStr) and isinstance(key.values[0], ast.Constant) else key.left.value if isinstance(key, ast.BinOp) and isinstance(key.left, ast.Constant) else ""
                fits = lambda m: isinstance(m, ast.FunctionDef) and m.name.startswith(head) and (head or not m.name.startswith("__"))
                known = True
                if isinstance(x, ast.Name) and x.id == "self":
                    cs = [self.cls]
                elif isinstance(x, ast.Name) and len(set(made.get(x.id, [None]))) == 1 and made.get(x.id, [None])[0] in by:
                    cs = [by[made[x.id][0]]]
                elif len(one := class_of(x, self.fn) or ()) == 1:
                    cs = [by[min(one)]]
                else:
                    known, cs = False, [c for c in this.classes if any(fits(m) for m in c.body)]
                named = sorted(t for t in texts & plain if t.startswith(head))
                if known and cs[0] is not None and n.func.id == "getattr":
                    # The class is known, so names that are only fields of other classes do not count.
                    own = {y for c in up(cs[0]) for z in ast.walk(c) for y in ([z.attr] if isinstance(z, ast.Attribute) and isinstance(z.ctx, ast.Store) else [z.target.id] if isinstance(z, ast.AnnAssign) and isinstance(z.target, ast.Name) else [])}
                    own |= {k for c in up(cs[0]) for k in options.get(c.name, ())}
                    named = [k for k in named if k in own]
                if named:
                    named = sorted({*named, *(m.name for c in this.classes for m in c.body if fits(m) and m.name in texts)})
                # Field names are only tried where nothing but a field can be meant: the result is not called.
                if (len(cs) != 1 or cs[0] is None or id(n) not in called and named) and named and n.func.id == "getattr" and len(n.args) == 2:
                    out = stmts(f"missing_attribute(K)", n, K=key)[0].value
                    this.missing_attribute(n, plain)
                    for k in named:
                        out = stmts(f"X.{k} if K == {k!r} else R", n, X=x, K=key, R=out)[0].value
                    out.by_name = {m.name for c in this.classes for m in c.body if isinstance(m, ast.FunctionDef)}
                    return out
                if len(cs) != 1 or cs[0] is None:
                    raise Refused(n.lineno, "getattr with this name is not supported yet")
                family = up(cs[0])
                of_class = isinstance(x, ast.Name) and x.id in by and x.id not in made
                own = lambda c: next((m for m in c.body if isinstance(m, ast.FunctionDef) and self.fn is not None and m.name == self.fn.name), None)
                if any(cs[0] in up(c) and (own(c) is None or any(is_super(y) for y in ast.walk(own(c)))) and any(fits(m) and m.name not in {y.name for z in family for y in z.body if isinstance(y, ast.FunctionDef)} for m in c.body) for c in this.classes):
                    raise Refused(n.lineno, "getattr for a method that only a subclass has is not supported yet")
                ms = {}
                for c in family:
                    for m in c.body:
                        if fits(m):
                            ms.setdefault(m.name, m)
                from shims import Shims
                wrapped = lambda m: len(m.decorator_list) == 1 and (this.takes_all(m.decorator_list[0]) or this.takes_self(m))
                usable = lambda m: (all(Shims.gives_back(this, d) for d in m.decorator_list) or wrapped(m)) and m.args.args and not m.args.kwarg and not m.args.kwonlyargs
                other = {k for k, m in ms.items() if not usable(m)} | {y for c in family for z in ast.walk(c) for y in ([z.attr] if isinstance(z, ast.Attribute) and isinstance(z.ctx, ast.Store) and isinstance(z.value, ast.Name) and z.value.id == "self" else [z.id] if isinstance(z, ast.Name) and isinstance(z.ctx, ast.Store) and any(z in ast.walk(s) for s in c.body if isinstance(s, (ast.Assign, ast.AnnAssign))) else []) if y.startswith(head)}
                if not head and id(n) in called and len(texts & ms.keys()) > 1:
                    other |= ms.keys() - texts  # no text in the program is the name of these
                if id(n) in called:
                    # Nor can the call mean a method that takes fewer arguments than it gives.
                    given = sum(not isinstance(a, ast.Starred) for a in called[id(n)].args)
                    other |= {k for k, m in ms.items() if usable(m) and not wrapped(m) and not m.args.vararg and len(m.args.args) < given}
                if n.func.id == "hasattr":
                    return stmts(f"K in {(*sorted({*ms} | other), '')!r}", n, K=key)[0].value
                out = n.args[2] if len(n.args) == 3 else stmts("{'': lambda: None}[K]", n, K=key)[0].value
                if other:
                    # These are not methods that can be handed out, so asking for one stops the program.
                    out = stmts(f"R if K not in {(*sorted(other), '')!r} else unsupported_attribute(K)", n, K=key, R=out)[0].value
                    if not any(isinstance(s, ast.FunctionDef) and s.name == "unsupported_attribute" for s in this.d.extra):
                        this.d.extra += stmts("def unsupported_attribute(k):\n native_stop('getattr is not supported yet for a name that the program computes')\n raise KeyError(k)", n)
                for m in ms.values():
                    if m.name in other:
                        continue
                    a = m.args
                    if wrapped(m):
                        m.keeps_args, a = True, ast.arguments([], [ast.arg("self")], ast.arg("args"), [], [], None, [])
                    # Through the class itself a method takes the object as its first value.
                    static = any(isinstance(d, ast.Name) and d.id == "staticmethod" for d in m.decorator_list)
                    skip = 0 if static or of_class and not m.decorator_list else 1
                    ps = [f"{p.arg}_" for p in a.args[skip:]] + ([f"{a.vararg.arg}_"] if a.vararg else [])
                    if not skip and not static and any(cs[0] is not c and cs[0] in up(c) and any(isinstance(y, ast.FunctionDef) and y.name == m.name for y in c.body) for c in this.classes):
                        raise Refused(n.lineno, "getattr on a class for a method that a subclass replaces is not supported yet")
                    took = 0 if skip or static else 1
                    to = ps[took:-1] + ["*" + ps[-1]] if a.vararg else ps[took:]
                    f = stmts(f"lambda {', '.join(ps)}: {ps[0] if took else 'X'}.{m.name}({', '.join(to)})", n, X=x)[0].value
                    f.optional, f.rest, f.called = [copy.deepcopy(d) for d in a.defaults], bool(a.vararg), f"{cs[0].name}.{m.name}"
                    out = stmts(f"F if K == {m.name!r} else R", n, F=f, K=key, R=out)[0].value
                return out
        self.lifted = []
        Do().visit(self.module)
        for f, copied in self.lifted:
            self.module.body.insert(self.module.body.index(f) + 1, copied)

    def patterns(self):
        """A regular expression chosen by a condition: test the condition, then use a constant pattern."""
        for f in ast.walk(self.module):
            if not isinstance(f, ast.FunctionDef):
                continue
            stores = {}
            for n in inside(f.body):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                    stores[n.id] = stores.get(n.id, 0) + 1
            picks = {s.targets[0].id: s.value for s in inside(f.body) if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Name) and stores[s.targets[0].id] == 1 and isinstance(s.value, ast.IfExp) and all(isinstance(x, ast.Constant) for x in (s.value.body, s.value.orelse))}
            for s in inside(f.body):
                # a, b = (x, y) if c else (z, w)
                if isinstance(s, ast.Assign) and isinstance(s.targets[0], ast.Tuple) and isinstance(s.value, ast.IfExp) and all(isinstance(x, ast.Tuple) and len(x.elts) == len(s.targets[0].elts) for x in (s.value.body, s.value.orelse)):
                    for t, x, y in zip(s.targets[0].elts, s.value.body.elts, s.value.orelse.elts):
                        if isinstance(t, ast.Name) and stores[t.id] == 1 and isinstance(x, ast.Constant) and isinstance(y, ast.Constant):
                            picks[t.id] = ast.IfExp(s.value.test, x, y)
            for n in inside(f.body):
                if isinstance(n, ast.Call) and (self.d.full(n.func) or "").startswith("re.") and n.args:
                    p = n.args[0]
                    if isinstance(p, ast.JoinedStr) and len(p.values) == 2 and any(isinstance(v, ast.FormattedValue) and v.conversion == -1 and not v.format_spec for v in p.values) and any(isinstance(v, ast.Constant) for v in p.values):
                        p = at(ast.BinOp(*(v.value if isinstance(v, ast.FormattedValue) else v for v in p.values[:1]), ast.Add(), *(v.value if isinstance(v, ast.FormattedValue) else v for v in p.values[1:])), p)
                    if isinstance(p, ast.BinOp) and isinstance(p.op, ast.Add):
                        # "[a-h]" + rank, where rank is one of two constants.
                        a, b = (picks.get(x.id, x) if isinstance(x, ast.Name) else x for x in (p.left, p.right))
                        text = lambda x: isinstance(x, ast.Constant) and isinstance(x.value, str)
                        if text(a) and isinstance(b, ast.IfExp):
                            p = ast.IfExp(b.test, ast.Constant(a.value + b.body.value), ast.Constant(a.value + b.orelse.value))
                        elif text(b) and isinstance(a, ast.IfExp):
                            p = ast.IfExp(a.test, ast.Constant(a.body.value + b.value), ast.Constant(a.orelse.value + b.value))
                    p = picks.get(p.id) if isinstance(p, ast.Name) else p
                    if isinstance(p, ast.IfExp) and not any(isinstance(x, ast.Call) for x in ast.walk(p.test)):
                        yes, no = (at(ast.Call(n.func, [x, *n.args[1:]], n.keywords), n) for x in (p.body, p.orelse))
                        n.__class__, n.test, n.body, n.orelse = ast.IfExp, copy.deepcopy(p.test), copy.deepcopy(yes), copy.deepcopy(no)

    def bound_methods(self):
        """self.method used as a value becomes a lambda that calls it."""
        for c in self.classes:
            ms = {m.name: m for m in c.body if isinstance(m, ast.FunctionDef) and (not m.decorator_list or all(self.keeps_signature(d) for d in m.decorator_list))}
            for f in [m for m in c.body if isinstance(m, ast.FunctionDef) and (m.name in ms or m.args.args and "staticmethod" not in [ast.unparse(d) for d in m.decorator_list])]:
                this = me(f)
                calls = {id(n.func) for n in ast.walk(f) if isinstance(n, ast.Call)}
                # A method in a table or a variable may later be called with any of its arguments.
                kept = {id(x) for n in ast.walk(f) for x in (n.values if isinstance(n, ast.Dict) else n.elts if isinstance(n, (ast.Tuple, ast.List)) else [n.value] if isinstance(n, ast.Assign) else [n.body, n.orelse] if isinstance(n, ast.IfExp) else ())}

                class Do(ast.NodeTransformer):
                    def visit_Attribute(self, n):
                        self.generic_visit(n)
                        if id(n) in calls or n.attr not in ms or not isinstance(n.ctx, ast.Load) or not isinstance(n.value, ast.Name) or n.value.id != this:
                            return n
                        a = ms[n.attr].args
                        if (id(n) in kept or a.vararg) and not a.kwonlyargs and not a.kwarg:
                            ps = [f"{x.arg}_" for x in a.args[1:]] + ([f"{a.vararg.arg}_"] if a.vararg else [])
                            out = at(ast.parse(f"lambda {', '.join(ps)}: {this}.{n.attr}({', '.join(ps[:-1] + ['*' + ps[-1]] if a.vararg else ps)})", mode="eval").body, n)
                            out.optional, out.rest, out.called = [copy.deepcopy(d) for d in a.defaults], bool(a.vararg), f"{c.name}.{n.attr}"
                            return out
                        ps = [f"{x.arg}_" for x in a.args[1:len(a.args) - len(a.defaults)]]
                        out = at(ast.parse(f"lambda {', '.join(ps)}: {this}.{n.attr}({', '.join(ps)})", mode="eval").body, n)
                        out.called = f"{c.name}.{n.attr}"
                        return out
                for i, s in enumerate(f.body):
                    f.body[i] = Do().visit(s)

    # ----- calls -----
    def kwargs(self):
        """def f(**options) takes one dict."""
        fs = {f.name: f for f in self.module.body if isinstance(f, ast.FunctionDef) and f.args.kwarg and not f.args.vararg and not f.decorator_list}
        for f in fs.values():
            f.args.kwonlyargs.append(at(ast.arg(f.args.kwarg.arg), f))
            f.args.kw_defaults.append(None)
        for n in ast.walk(self.module):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in fs:
                a = fs[n.func.id].args
                named = {x.arg for x in [*a.args, *a.kwonlyargs[:-1]]}
                rest = [k for k in n.keywords if k.arg not in named]
                if len(rest) == 1 and rest[0].arg is None:
                    d = ast.Call(ast.Name("dict", ast.Load()), [rest[0].value], [])
                else:
                    d = ast.Dict([k.arg and ast.Constant(k.arg) for k in rest], [k.value for k in rest])
                n.keywords = [k for k in n.keywords if k.arg in named] + [ast.keyword(a.kwarg.arg, d)]
                at(n, n)
        for f in fs.values():
            f.args.kwarg = None

    def spread(self):
        """f(*[a, b]), f(**{'x': 1}) and f(**row) where the parameters of f are known."""
        fs = {f.name: [p.arg for p in f.args.args] for f in self.module.body if isinstance(f, ast.FunctionDef) and not f.args.vararg and not f.args.defaults and not f.args.kwonlyargs}
        partial = set()
        for c in self.classes:
            init = next((m for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"), None)
            if init is not None:
                if not init.args.defaults and not init.args.vararg and not init.args.kwonlyargs:
                    fs[c.name] = [p.arg for p in init.args.args[1:]]
            elif c.decorator_list or c.bases:
                fields = [s for s in c.body if isinstance(s, ast.AnnAssign)]
                if fields and all(isinstance(s, (ast.AnnAssign, ast.FunctionDef, ast.Expr, ast.Pass)) for s in c.body) and not any(isinstance(b, ast.Name) and b.id in [x.name for x in self.classes] for b in c.bases):
                    fs[c.name] = [s.target.id for s in fields if not s.value]
                    if any(s.value for s in fields):
                        partial.add(c.name)
        based = {b.id for c in self.classes for b in c.bases if isinstance(b, ast.Name)}
        for c in self.classes:
            for f in c.body if c.name not in based else ():
                if isinstance(f, ast.FunctionDef) and any(ast.unparse(x) == "classmethod" for x in f.decorator_list):
                    for n in ast.walk(f):
                        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == f.args.args[0].arg:
                            n.func.id = c.name
        # Functions with default values: the number of arguments decides which are used.
        some = {f.name: (len(f.args.args) - len(f.args.defaults), len(f.args.args)) for f in self.module.body if isinstance(f, ast.FunctionDef) and not f.args.vararg and f.args.defaults and not f.args.kwonlyargs}
        for c in self.classes:
            init = next((m for m in c.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"), None)
            if init is not None and init.args.defaults and not init.args.vararg and not init.args.kwonlyargs:
                some[c.name] = len(init.args.args) - 1 - len(init.args.defaults), len(init.args.args) - 1
            elif c.name in partial:
                fields = [s for s in c.body if isinstance(s, ast.AnnAssign) and "ClassVar" not in ast.unparse(s.annotation)]
                if any(s.value for s in fields):
                    some[c.name] = sum(not s.value for s in fields), len(fields)
        inits = {c.name for c in self.classes}
        whole = {}  # the parameters of each, and how many of them need a value
        for name, (low, high) in some.items():
            g = next(s for s in self.module.body if getattr(s, "name", None) == name)
            if isinstance(g, ast.ClassDef):
                init = next((m for m in g.body if isinstance(m, ast.FunctionDef) and m.name == "__init__"), None)
                ps = [p.arg for p in init.args.args[1:]] if init else [s.target.id for s in g.body if isinstance(s, ast.AnnAssign) and "ClassVar" not in ast.unparse(s.annotation)]
            else:
                ps = [p.arg for p in g.args.args]
            whole[name] = ps, low
        this = self
        late = []  # they name classes, whose methods are still to be moved
        by_name = {}  # what can be called with **options: its parameters and their default values
        for home in [self.module, *self.classes]:
            for f in home.body:
                if isinstance(f, ast.FunctionDef) and not f.args.vararg and not f.args.kwarg and not f.args.posonlyargs:
                    static = [ast.unparse(x) for x in f.decorator_list]
                    if home is not self.module and static not in (["classmethod"], ["staticmethod"]) and f.name != "__init__" or home is self.module and static:
                        continue
                    ps = [p.arg for p in f.args.args[home is not self.module and static != ["staticmethod"]:]]
                    opt = dict(zip(ps[len(ps) - len(f.args.defaults):], f.args.defaults))
                    if not f.args.kwonlyargs:
                        by_name[f.name if home is self.module else home.name if f.name == "__init__" else f"{home.name}.{f.name}"] = ps, opt

        stored = collections.Counter(n.id for n in ast.walk(self.module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load))
        stored.update(n.arg for n in ast.walk(self.module) if isinstance(n, ast.arg))
        fixed = {s.targets[0].id for s in self.module.body if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and stored[s.targets[0].id] == 1}

        def steady(v):
            """A default value that means the same wherever it is written: constants and module names that are set once."""
            return all(isinstance(x, (ast.Constant, ast.UnaryOp, ast.BinOp, ast.Tuple, ast.operator, ast.unaryop, ast.expr_context)) or isinstance(x, ast.Name) and x.id in fixed for x in ast.walk(v))

        fresh = set()  # dataclasses, whose default values are made again for each object

        def value_of(v):
            """The default value of a dataclass field, when it is simple."""
            if isinstance(v, ast.Call) and ast.unparse(v.func).split(".")[-1] == "field":
                kw = {k.arg: k.value for k in v.keywords}
                if set(kw) == {"default_factory"} and isinstance(kw["default_factory"], ast.Name):
                    return ast.Call(kw["default_factory"], [], [])
                if set(kw) == {"default_factory"} and isinstance(kw["default_factory"], ast.Lambda):
                    return kw["default_factory"].body
                return kw["default"] if set(kw) == {"default"} else None
            return v
        for c in self.classes:
            if c.name not in by_name and not c.bases and [ast.unparse(x).split("(")[0].split(".")[-1] for x in c.decorator_list] == ["dataclass"] and "kw_only" not in ast.unparse(c.decorator_list[0]):
                rows = [(s.target.id, s.value) for s in c.body if isinstance(s, ast.AnnAssign) and "ClassVar" not in ast.unparse(s.annotation)]
                opt = {k: value_of(v) for k, v in rows if v is not None}
                if None not in opt.values() and all(isinstance(v, (ast.Constant, ast.Call, ast.List, ast.Dict, ast.Tuple, ast.Set)) or steady(v) for v in opt.values()):
                    by_name[c.name] = [k for k, _ in rows], opt
                    fresh.add(c.name)

        asked, arities = [], []

        def checks(func, free, needed, others=(), around=[]):
            """What Python says when the keys of row_ don't fit the parameters."""
            name = func + ".__init__" if func in [c.name for c in self.classes] else func
            text = f" for k_ in row_:\n  if k_ not in {tuple(free)!r}: raise TypeError(" + (f"f\"{name}() got multiple values for argument '{{k_}}'\" if k_ in {tuple(others)!r} else " if others else "") + f"f\"{name}() got an unexpected keyword argument '{{k_}}'\" + did_you_mean_(k_, {tuple(around + [p for p in others if p not in around] + [p for p in free if p not in around])!r}))\n"
            asked.append(1)
            if needed:
                text += f" lost_ = [repr(k_) for k_ in {list(needed)!r} if k_ not in row_]\n if lost_: raise TypeError('{name}() missing ' + str(len(lost_)) + ' required positional argument' + ('s' if len(lost_) > 1 else '') + ': ' + (lost_[0] if len(lost_) == 1 else ' and '.join(lost_) if len(lost_) == 2 else ', '.join(lost_[:-1]) + ', and ' + lost_[-1]))\n"
            return text

        def misfit(name, ps, low, lead):
            """Raises what Python raises when rest_ has the wrong length."""
            arities.append(1)
            own = name in inits
            return f" arity_({name + '.__init__' * own!r}, {ps[:low]!r}, {len(ps)}, {int(own)}, {lead} + len(rest_))"

        def passes(d):
            """Whether a decorator of the program hands every argument on, so that calls look the same as without it."""
            d = d.func if isinstance(d, ast.Call) else d
            f = next((s for s in self.module.body if isinstance(s, ast.FunctionDef) and isinstance(d, ast.Name) and s.name == d.id), None)
            inside = [g for g in ast.walk(f) if isinstance(g, ast.FunctionDef) and g is not f] if f else []
            return bool(inside) and inside[-1].args.vararg is not None and inside[-1].args.kwarg is not None and len(inside[-1].args.args) <= 1 and not inside[-1].args.kwonlyargs
        methods, tops = {}, {}
        for g in self.module.body:
            if isinstance(g, ast.FunctionDef) and stored[g.name] == 0:
                tops.setdefault(g.name, []).append((None, g))
        for c in self.classes:
            for g in c.body:
                if isinstance(g, ast.FunctionDef):
                    methods.setdefault(g.name, []).append((c, g))

        class Do(ast.NodeTransformer):
            def visit_Call(self, n):
                self.generic_visit(n)
                # f(*map(g, (a, b))) is f(g(a), g(b)).
                n.args = [ast.Starred(ast.List([ast.Call(copy.deepcopy(x.value.args[0]), [y], []) for y in x.value.args[1].elts], ast.Load()), ast.Load()) if isinstance(x, ast.Starred) and isinstance(x.value, ast.Call) and isinstance(x.value.func, ast.Name) and x.value.func.id == "map" and len(x.value.args) == 2 and isinstance(x.value.args[0], ast.Name) and isinstance(x.value.args[1], (ast.Tuple, ast.List)) and not any(isinstance(y, ast.Starred) for y in x.value.args[1].elts) else x for x in n.args]
                n.args = [y for x in n.args for y in (x.value.elts if isinstance(x, ast.Starred) and isinstance(x.value, (ast.List, ast.Tuple)) else [x])]
                n.keywords = [y for k in n.keywords for y in ([ast.keyword(a.value, b) for a, b in zip(k.value.keys, k.value.values)] if k.arg is None and isinstance(k.value, ast.Dict) and all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in k.value.keys) else [k])]
                at(n, n)
                if isinstance(n.func, ast.Name) and n.func.id in some and not n.keywords and n.args and isinstance(n.args[-1], ast.Starred) and not any(isinstance(x, ast.Starred) for x in n.args[:-1]):
                    low, high = some[n.func.id]
                    lead = [f"x{i}" for i in range(len(n.args) - 1)]
                    if len(lead) <= high:
                        f = this.d.fresh("spread")
                        text = f"def {f}({', '.join(lead + ['rest_'])}):\n y_ = list(rest_)\n"
                        for k in range(max(0, low - len(lead)), high - len(lead) + 1):
                            text += f" if len(y_) == {k}: return {n.func.id}({', '.join(lead + [f'y_[{i}]' for i in range(k)])})\n"
                        this.d.extra += stmts(text + misfit(n.func.id, *whole[n.func.id], len(lead)).replace("rest_", "y_"), n)
                        return at(ast.Call(ast.Name(f, ast.Load()), [*n.args[:-1], n.args[-1].value], []), n)
                spread = [k for k in n.keywords if k.arg is None]
                if len(spread) == 1 and not any(isinstance(x, ast.Starred) for x in n.args) and (m := by_name.get(ast.unparse(n.func))) is not None and (m[1] or len(n.keywords) > 1):
                    # f(1, a=2, **options), where some parameters have default values
                    ps, given = m[0][len(n.args):], {k.arg for k in n.keywords if k.arg}
                    free = [p for p in ps if p not in given]
                    if given <= set(ps) and all(steady(m[1].get(p, ast.Constant(0))) or isinstance(m[1][p], ast.Call) and not m[1][p].args or ast.unparse(n.func) in fresh for p in free):
                        f = this.d.fresh("spread")
                        lead = [f"x{i}" for i in range(len(n.args))]
                        text = f"def {f}({', '.join(lead + [k + '_' for k in given] + ['row_'])}):\n" + checks(ast.unparse(n.func), free, [p for p in free if p not in m[1]], [p for p in m[0] if p not in free])
                        value = lambda p: f"{p}_" if p in given else f"row_[{p!r}]" if p not in m[1] else f"row_[{p!r}] if {p!r} in row_ else {ast.unparse(m[1][p])}"
                        late.extend(stmts(text + f" return {ast.unparse(n.func)}({', '.join(lead + [value(p) for p in ps])})", n))
                        named = {k.arg: k.value for k in n.keywords if k.arg}
                        return at(ast.Call(ast.Name(f, ast.Load()), [*n.args, *(named[k] for k in given), spread[0].value], []), n)
                star = n.args[-1:] if n.args and isinstance(n.args[-1], ast.Starred) and isinstance(n.func, (ast.Name, ast.Attribute)) else []
                if (len(spread) == 1 or star and (isinstance(n.func, ast.Attribute) or n.keywords and tops.get(n.func.id) and (tops[n.func.id][0][1].args.kwonlyargs or tops[n.func.id][0][1].args.defaults)) and not spread) and not any(isinstance(x, ast.Starred) for x in n.args[:len(n.args) - len(star)]) and len(homes := methods.get(n.func.attr, ()) if isinstance(n.func, ast.Attribute) and not this.d.full(n.func) else tops.get(getattr(n.func, "id", None), ())) == 1:
                    # x.method(1, a=2, **options)
                    c, g = homes[0]
                    own = isinstance(n.func, ast.Attribute)
                    a, given = g.args, {k.arg for k in n.keywords if k.arg}
                    plain = [p.arg for p in a.args[own:]][len(n.args) - len(star):]
                    opt = dict(zip([p.arg for p in a.args[len(a.args) - len(a.defaults):]], a.defaults)) | {p.arg: v for p, v in zip(a.kwonlyargs, a.kw_defaults) if v is not None}
                    free = [p for p in plain + [p.arg for p in a.kwonlyargs] if p not in given]
                    if not a.posonlyargs and not a.vararg and not a.kwarg and all(map(passes, g.decorator_list)) and len(n.args) - len(star) <= len(a.args) - own and given <= {*plain, *(p.arg for p in a.kwonlyargs)} and all(steady(opt[p]) for p in free if p in opt):
                        f = this.d.fresh("spread")
                        lead = [f"x{i}" for i in range(len(n.args) - len(star))]
                        if star:
                            def listed(x):
                                if isinstance(x, ast.GeneratorExp):
                                    return at(ast.ListComp(x.elt, x.generators), x)
                                if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id in ("map", "filter", "zip", "reversed", "iter", "enumerate"):
                                    return at(ast.Call(ast.Name("list", ast.Load()), [x], []), x)
                                return x
                            # x.method(1, *rest, a=2, **options), where rest can have any length that fits
                            every, title = [q.arg for q in a.args[own:] + a.kwonlyargs], f"{c.name}.{g.name}" if own else g.name
                            text = f"def {f}({', '.join(['o_'] * own + lead + ['rest_'] + [k + '_' for k in given] + ['row_'] * len(spread))}):\n"
                            value = lambda p: f"{p}_" if p in given else ast.unparse(opt[p]) if not spread else f"row_[{p!r}]" if p not in opt else f"row_[{p!r}] if {p!r} in row_ else {ast.unparse(opt[p])}"
                            for k in range(len(plain) + 1):
                                free = [p for p in plain[k:] + [p.arg for p in a.kwonlyargs] if p not in given]
                                lost = [p for p in free if p not in opt]
                                if given & set(plain[:k]) or lost and not spread:
                                    continue
                                body = checks(title, free, lost, [p for p in every if p not in free], [q.arg for q in a.args + a.kwonlyargs]) if spread else ""
                                xs = [f"y{i}" for i in range(k)]
                                body += "".join(f" {x} = rest_[{i}]\n" for i, x in enumerate(xs))
                                body += f" return {'o_.' * own}{g.name}({', '.join(lead + xs + [f'{p}={value(p)}' for p in [*free, *given]])})\n"
                                text += f" if len(rest_) == {k}:\n" + "".join(" " + q + "\n" for q in body.splitlines())
                            if spread or given or a.kwonlyargs or a.args[:1] and a.args[0].arg not in ("self", "cls") and own:
                                text += f" native_stop('{title}() with this number of arguments is not supported by the experiment')"
                            else:
                                arities.append(1)
                                text += f" arity_({title!r}, {[p for p in every if p not in opt]!r}, {len(every)}, {int(own)}, {len(lead)} + len(rest_))"
                            late.extend(stmts(text, n))
                            named = {k.arg: k.value for k in n.keywords if k.arg}
                            return at(ast.Call(ast.Name(f, ast.Load()), [*[n.func.value for _ in range(own)], *n.args[:-1], listed(star[0].value), *(named[k] for k in given), *(k.value for k in spread)], []), n)
                        text = f"def {f}({', '.join(['o_'] * own + lead + [k + '_' for k in given] + ['row_'])}):\n" + checks(f"{c.name}.{g.name}" if own else g.name, free, [p for p in free if p not in opt], [p for p in [q.arg for q in a.args[own:] + a.kwonlyargs] if p not in free], [q.arg for q in a.args + a.kwonlyargs])
                        value = lambda p: f"{p}_" if p in given else f"row_[{p!r}]" if p not in opt else f"row_[{p!r}] if {p!r} in row_ else {ast.unparse(opt[p])}"
                        late.extend(stmts(text + f" return {'o_.' * own}{g.name}({', '.join(lead + [f'{p}={value(p)}' for p in [*free, *given]])})", n))
                        named = {k.arg: k.value for k in n.keywords if k.arg}
                        return at(ast.Call(ast.Name(f, ast.Load()), [*[n.func.value for _ in range(own)], *n.args, *(named[k] for k in given), spread[0].value], []), n)
                if not isinstance(n.func, ast.Name) or n.func.id not in fs:
                    return n
                ps = fs[n.func.id]
                if len(n.keywords) == 1 and n.keywords[0].arg is None and n.func.id not in partial and not any(isinstance(x, ast.Starred) for x in n.args):
                    f = this.d.fresh("spread")
                    lead = [f"x{i}" for i in range(len(n.args))]
                    this.d.extra += stmts(f"def {f}({', '.join(lead + ['row_'])}):\n" + checks(n.func.id, ps[len(lead):], ps[len(lead):], ps[:len(lead)]) + f" return {n.func.id}({', '.join(lead + [f'row_[{p!r}]' for p in ps[len(lead):]])})", n)
                    return at(ast.Call(ast.Name(f, ast.Load()), [*n.args, n.keywords[0].value], []), n)
                if n.args and isinstance(n.args[-1], ast.Starred) and not any(isinstance(x, ast.Starred) for x in n.args[:-1]) and all(k.arg is not None for k in n.keywords):
                    ps = [p for p in ps if p not in {k.arg for k in n.keywords}]
                    extra = [k.arg for k in n.keywords]
                    f = this.d.fresh("spread")
                    lead = [f"x{i}" for i in range(len(n.args) - 1)]
                    rest = [f"y{i}" for i in range(len(ps) - len(lead))]
                    if rest:
                        text = f"def {f}({', '.join(lead + ['rest_'] + [k + '_' for k in extra])}):\n if isinstance(rest_, (list, tuple, dict, set, str)) and len(rest_) != {len(rest)}: {misfit(n.func.id, fs[n.func.id], len(fs[n.func.id]), len(lead)).strip()}\n {', '.join(rest)}, = rest_\n return {n.func.id}({', '.join(lead + rest + [f'{k}={k}_' for k in extra])})"
                        if extra:
                            text = text.replace("arity_(", "native_stop('this number of arguments is not supported by the experiment') #", 1)
                        this.d.extra += stmts(text, n)
                        return at(ast.Call(ast.Name(f, ast.Load()), [*n.args[:-1], n.args[-1].value, *(k.value for k in n.keywords)], []), n)
                return n
        Do().visit(self.module)
        if arities:
            late[:0] = stmts(ARITY, self.module.body[0])
        if asked:
            late[:0] = stmts(DID_YOU_MEAN, self.module.body[0])
        if late:
            i = next((i for i, x in enumerate(self.module.body) if isinstance(x, (ast.FunctionDef, ast.ClassDef))), 0)
            self.module.body[i:i] = late
