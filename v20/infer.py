"""Type inference, proof obligations and C++ expressions, computed in one walk per function.

Each visit of an expression records e.ty (its type) and e.cg (a function that returns C++ for it).
Walks repeat until no type changes. The last walk decides the proof obligations.
"""
import ast
import re

import types_ as ty
from facts import INF, State, Terms, const_int, join
from scope import Fun, Resolver, Var
from notes import rules_out
from types_ import again, Again, EXACT, Late, NUM, P, TIMES, Refused, T, align, collapse, ctype, flow, loose, merge, of, resized, unify

EXC = {"BaseException": "E_Base", "Exception": "E_Exception", "ArithmeticError": "E_Arith", "ZeroDivisionError": "E_ZeroDiv",
       "LookupError": "E_Lookup", "KeyError": "E_Key", "IndexError": "E_Index", "ValueError": "E_Value", "TypeError": "E_Type",
       "AttributeError": "E_Attr", "FrozenInstanceError": "E_Frozen", "RuntimeError": "E_Runtime", "RecursionError": "E_Recursion", "StopIteration": "E_StopIter",
       "NameError": "E_Name", "UnboundLocalError": "E_Unbound", "OverflowError": "E_Overflow", "UnicodeDecodeError": "E_Unicode",
       "AssertionError": "E_Assert", "OSError": "E_OS", "EOFError": "E_EOF", "SystemExit": "E_Exit",
       "SyntaxError": "E_Syntax", "NotImplementedError": "E_NotImpl", "InvalidOperation": "E_InvalidOp", "DivisionByZero": "E_DivZero",
       "DecimalException": "E_DecimalEx", "StatisticsError": "E_Stats", "FileNotFoundError": "E_NoFile", "KeyboardInterrupt": "E_Interrupt", "csv.Error": "E_Csv", "re.error": "E_Re", "json.JSONDecodeError": "E_Json",
       "PermissionError": "E_Perm", "FileExistsError": "E_Exists", "IsADirectoryError": "E_IsDir", "NotADirectoryError": "E_NotDir", "TimeoutError": "E_Timeout", "ConnectionError": "E_Conn", "ImportError": "E_Import", "ModuleNotFoundError": "E_NoMod", "FloatingPointError": "E_Float", "MemoryError": "E_Memory", "BufferError": "E_Buffer", "UnicodeError": "E_Uni", "UnicodeEncodeError": "E_UniEnc", "Warning": "E_Warn", "UserWarning": "E_UserWarn", "DeprecationWarning": "E_DepWarn", "RuntimeWarning": "E_RunWarn", "GeneratorExit": "E_GenExit", "?": "E_Dead"}
PARENT = {"Exception": "BaseException", "ArithmeticError": "Exception", "ZeroDivisionError": "ArithmeticError", "LookupError": "Exception",
          "KeyError": "LookupError", "IndexError": "LookupError", "ValueError": "Exception", "TypeError": "Exception", "AttributeError": "Exception",
          "RuntimeError": "Exception", "RecursionError": "RuntimeError", "StopIteration": "Exception", "NameError": "Exception",
          "UnboundLocalError": "NameError", "OverflowError": "ArithmeticError", "UnicodeDecodeError": "UnicodeError", "AssertionError": "Exception",
          "OSError": "Exception", "EOFError": "Exception", "SystemExit": "BaseException", "SyntaxError": "Exception", "NotImplementedError": "RuntimeError",
          "DecimalException": "ArithmeticError", "InvalidOperation": "DecimalException", "DivisionByZero": "ZeroDivisionError", "StatisticsError": "ValueError", "FrozenInstanceError": "AttributeError",
          "FileNotFoundError": "OSError", "KeyboardInterrupt": "BaseException", "csv.Error": "Exception", "re.error": "Exception", "json.JSONDecodeError": "ValueError",
          "PermissionError": "OSError", "FileExistsError": "OSError", "IsADirectoryError": "OSError", "NotADirectoryError": "OSError", "TimeoutError": "OSError", "ConnectionError": "OSError", "ImportError": "Exception", "ModuleNotFoundError": "ImportError", "FloatingPointError": "ArithmeticError", "MemoryError": "Exception", "BufferError": "Exception", "UnicodeError": "ValueError", "UnicodeEncodeError": "UnicodeError", "Warning": "Exception", "UserWarning": "Warning", "DeprecationWarning": "Warning", "RuntimeWarning": "Warning", "GeneratorExit": "BaseException", "?": "Exception"}
SEQ = {"list", "deque"}
STR_BOOL = {"isidentifier", "isdigit", "isdecimal", "isnumeric", "isalpha", "isalnum", "isspace", "isascii", "isupper", "islower", "startswith", "endswith"}
STR_STR = {"swapcase", "casefold", "expandtabs", "strip", "lstrip", "rstrip", "upper", "lower", "capitalize", "title", "replace", "removeprefix", "removesuffix", "ljust", "rjust", "center", "zfill"}
# The methods that let an object take part in an operation on builtin types.
NEEDS = {"iteration": ["__iter__"], "unpacking": ["__iter__"], "slicing": ["__getitem__"], "sum": ["__iter__"], "reversed": ["__reversed__", "__getitem__"], "indexing": ["__getitem__"], "len": ["__len__"], "in": ["__contains__", "__iter__"], "item assignment": ["__setitem__"], "del": ["__delitem__"],
         "arithmetic": [f"__{r}{n}__" for r in ("", "r") for n in ("add", "sub", "mul", "truediv", "floordiv", "mod", "pow", "and", "or", "xor", "neg")], "int": ["__int__"], "float": ["__float__"], "abs": ["__abs__"], "round": ["__round__"]}
STR_INT = {"find", "rfind", "index", "rindex", "count"}
DUNDER = {f"__{n}__" for n in ("getattr init lt gt le ge str repr eq hash post_init add sub mul truediv floordiv mod pow divmod matmul and or xor lshift rshift radd rsub rmul rtruediv rfloordiv rmod rpow rand ror rxor "
                               "iadd isub imul itruediv ifloordiv imod ipow iand ior ixor ilshift irshift float int round reversed delitem index neg pos invert abs len bool contains getitem setitem call iter next enter exit format").split()}
# What Python says when a value has the wrong type; @ stands for the name of its type.
WRONG = {"iteration": "'@' object is not iterable", "indexing": "'@' object is not subscriptable", "len": "object of type '@' has no len()",
         "int": "int() argument must be a string, a bytes-like object or a real number, not '@'", "float": "float() argument must be a string or a real number, not '@'",
         "decimal.Decimal": "conversion from @ to Decimal is not supported", "-": "bad operand type for unary -: '@'", "+": "bad operand type for unary +: '@'", "~": "bad operand type for unary ~: '@'",
         "abs": "bad operand type for abs(): '@'", "round": "type @ doesn't define __round__ method", "ord": "ord() expected string of length 1, but @ found", "'in'": "argument of type '@' is not iterable",
         "'in' on text": "'in <string>' requires string as left operand, not @", "slicing": "slice indices must be integers or None or have an __index__ method", "item assignment": "'@' object does not support item assignment",
         "del": "'@' object doesn't support item deletion", "this call": "'@' object is not callable", ".split()": "must be str or None, not @", "sum": "unsupported operand type(s) for +: 'int' and '@'", ".join()": "can only join an iterable",
         "text of the index": "string indices must be integers, not '@'", "reversed": "'@' object is not reversible", "% values": "not all arguments converted during string formatting",
         "% d": "%d format: a real number is required, not @", "% i": "%i format: a real number is required, not @", "% x": "%x format: an integer is required, not @", "% X": "%X format: an integer is required, not @", "% o": "%o format: an integer is required, not @",
         "% f": "must be real number, not @", "% c": "%c requires int or char"}
WRONG |= {".replace()": "replace() argument 1 must be str, not @", ".replace() 2": "replace() argument 2 must be str, not @"}
WRONG |= dict.fromkeys(["chr", "this conversion", "range", ".ljust()", ".rjust()", ".center()", ".zfill()", "maxsplit", "rounding"], "'@' object cannot be interpreted as an integer")
WRONG |= {f"{k} index": f"{k} indices must be integers or slices, not @" for k in ("list", "tuple", "range")}
WRONG |= {f".{m}()": f"{m}() argument 1 must be str, not @" for m in ("count", "find", "index", "rfind", "rindex")} | {f".{m}()": f"{m} first arg must be str or a tuple of str, not @" for m in ("startswith", "endswith")}


def first_sign(d):
    """Whether an expression starts with a minus sign."""
    while isinstance(d, ast.BinOp):
        d = d.left
    return isinstance(d, ast.UnaryOp) and isinstance(d.op, ast.USub)


SIGN = {"Add": "+", "Sub": "-", "Mult": "*", "Div": "/", "FloorDiv": "//", "Mod": "%", "Pow": "** or pow()", "BitAnd": "&", "BitOr": "|", "BitXor": "^", "LShift": "<<", "RShift": ">>", "MatMult": "@"}
MODULES = {"json", "unicodedata", "textwrap", "shlex", "calendar", "copy", "time", "contextlib", "abc", "sys", "heapq", "math", "bisect", "collections", "functools", "itertools", "dataclasses", "typing", "__future__",
           "html", "re", "decimal", "fractions", "statistics", "operator", "string", "enum", "datetime", "csv", "io", "os", "os.path"}


QUALIFIED = {"json.JSONDecodeError": "json.decoder.JSONDecodeError", "csv.Error": "_csv.Error", "re.error": "re.PatternError", "InvalidOperation": "decimal.InvalidOperation", "FrozenInstanceError": "dataclasses.FrozenInstanceError", "DivisionByZero": "decimal.DivisionByZero", "StatisticsError": "statistics.StatisticsError"}


class Dead(Exception):
    """The code after this point cannot run (or its types are not known yet)."""


def cstr(s):
    b = s.encode()
    return '"' + "".join(chr(c) if 32 <= c < 127 and c not in b'"\\?' else f"\\{c:03o}" for c in b) + '"'


def class_text(name):
    """The text of a class name with the part that tells it from classes of other files."""
    return cstr(name).replace("\\307\\200", '\\307\\200""')


COUNTER_OPS = {"Add": 0, "Sub": 1, "BitOr": 2, "BitAnd": 3}


def text_const(e):
    return e.value if isinstance(e, ast.Constant) and isinstance(e.value, str) else None


def declines(f):
    """Whether an operator method can return NotImplemented, which classes.py turned into an exception."""
    if not hasattr(f, "declines"):
        f.declines = any(isinstance(n, ast.Constant) and n.value == "\x01declined" for n in ast.walk(f.node))
    return f.declines


class Infer:
    def __init__(self, module, name):
        self.module, self.file = module, name
        self.r = Resolver(module)
        self.main = self.r.main
        self.terms = Terms()
        self.classes, self.excs = {}, dict(EXC)
        self.parent = dict(PARENT)
        self.obs, self.sites, self.loops_open = {}, [], {}
        self.final = False
        self.known, self.closures = {}, []
        self.asked_for = []  # the expressions whose types are being found, from the outside in
        self.quiet_ones, self.loud_parts, self.loud, self.tame_ones = {}, {}, None, {}
        self.refused, self.again = None, []
        for s in ast.walk(module):
            if isinstance(s, ast.ClassDef):
                self.declare(s)
        import stored
        stored.views(module)
        stored.mark(module, {n for n, c in self.classes.items() if c.data and "__init__" not in c.methods})
        for f in self.r.funs.values():
            f.live = f is self.main
            if f.gen:
                f.ret.find().ks["iter"] = P("iter")
        self.n = 0
        homes = {n.name: n.home_ for n in ast.walk(module) if isinstance(n, ast.ClassDef) and getattr(n, "home_", "__main__") != "__main__"}
        self.rx, self.qualified = {}, QUALIFIED | {n: f"{home}.{n}" for n, home in homes.items()}
        self.exits = T()  # what the program is ended with, for SystemExit.code
        self.vol, self.volv = set(), set()  # what a suspended generator may change at any time
        stores = [n.id for n in ast.walk(module) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)]
        self.consts = {s.targets[0].id: s.value for s in module.body if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and stores.count(s.targets[0].id) == 1}

    # ----- classes -----
    def declare(self, s):
        base = s.bases[0].id if s.bases and isinstance(s.bases[0], ast.Name) else None
        if base in self.excs:
            if any(not isinstance(b, ast.Pass) and not (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant)) for b in s.body):
                raise Refused(s.lineno, "exception classes with a body are not supported yet")
            self.excs[s.name], self.parent[s.name] = "X_" + s.name, base
            return
        named = base is not None and (base == "$namedtuple" or getattr(getattr(s.bases[0], "d", None) and s.bases[0].d.find().var, "module", None) == "typing.NamedTuple" or base == "NamedTuple")
        if s.bases and not named or s.keywords or s not in self.module.body:
            raise Refused(s.lineno, "class inheritance and local classes are not supported yet")
        deco = [ast.unparse(d) for d in s.decorator_list]
        if deco and deco[0].split("(")[0] not in ("dataclass", "dataclasses.dataclass"):
            raise Refused(s.lineno, "this class decorator is not supported yet")
        opts = {k.arg: getattr(k.value, "value", None) for k in s.decorator_list[0].keywords} if deco and isinstance(s.decorator_list[0], ast.Call) else {}
        if len(deco) > 1 or set(opts) - {"frozen", "slots", "order", "eq"}:
            raise Refused(s.lineno, "these dataclass options are not supported yet")
        p = P("obj")
        c = p.cls = type("Class", (), {})()
        c.name, c.node, c.p, c.fields, c.methods, c.data, c.order = s.name, s, p, {}, {}, bool(deco) or named, []
        c.byid, c.kwonly = opts.get("eq") is False, set()
        c.hide = {"repr": set(), "compare": set(), "init": set()}
        c.named, c.frozen, c.cmp, c.props = named, bool(opts.get("frozen")), bool(opts.get("order")), set()
        for b in s.body:
            if isinstance(b, ast.FunctionDef):
                if b.decorator_list and [ast.unparse(d) for d in b.decorator_list] != ["property"]:
                    raise Refused(b.lineno, "this method decorator is not supported yet")
                if named and b.name.startswith("__") and b.name not in ("__str__", "__contains__", "__format__"):
                    raise Refused(b.lineno, f"{b.name} on a NamedTuple is not supported yet")
                if b.decorator_list:
                    c.props.add(b.name)
                c.methods[b.name] = self.r.funs[b]
            elif isinstance(b, ast.AnnAssign) and c.data:
                c.order.append((b.target.id, b.value))
                if getattr(b, "kwonly", False):
                    c.kwonly.add(b.target.id)
                c.fields[b.target.id] = T()
                if isinstance(b.value, ast.Call) and ast.unparse(b.value.func).split(".")[-1] == "field":
                    for k in b.value.keywords:
                        if k.arg in c.hide and isinstance(k.value, ast.Constant) and not k.value.value:
                            c.hide[k.arg].add(b.target.id)
                    b.value.keywords = [k for k in b.value.keywords if not (k.arg in c.hide and isinstance(k.value, ast.Constant))]
            elif isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant) or isinstance(b, ast.Pass):
                pass
            elif isinstance(b, ast.Assign) and ast.unparse(b.targets[0]) == "__slots__" or isinstance(b, ast.AnnAssign) and b.value is None:
                pass
            else:
                raise Refused(b.lineno, "class attributes are not supported yet")
        for m in c.methods:
            if m.startswith("__") and m.endswith("__") and m not in DUNDER:
                raise Refused(s.lineno, f"{m} is not supported yet")
        init = c.methods.get("__init__")
        c.sure = set(n for n, _ in c.order)
        todo = list(init.node.body) if init else []
        this = init.node.args.args[0].arg if init and init.node.args.args else None
        for b in todo:
            x = b.value if isinstance(b, ast.Expr) else None
            if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and isinstance(x.func.value, ast.Name) and x.func.value.id == this and x.func.attr in c.methods:
                # A method that __init__ always calls, such as the one it inherits.
                n = c.methods[x.func.attr].node
                if n.args.args and n.args.args[0].arg == this and not any(n is y for y in getattr(c, "inits", [])):
                    c.inits = getattr(c, "inits", []) + [n]
                    todo += n.body
            for t in b.targets if isinstance(b, ast.Assign) else [b.target] if isinstance(b, ast.AnnAssign) else []:
                for x in ast.walk(t):
                    if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) and x.value.id == init.node.args.args[0].arg:
                        c.sure.add(x.attr)
        c.sure |= set(getattr(s, "late", ()))
        self.classes[s.name] = c

    def is_exc(self, a, b):
        while a != b:
            if a not in self.parent:
                return False
            a = self.parent[a]
        return True

    # ----- driver -----
    def run(self):
        why, times = None, 0
        for n in range(60):
            before, self.refused = ty.changes, None
            self.walk_all()
            if self.again:
                self.again[0].hints = {d.hint for d in self.again}
                raise self.again[0]
            what = self.refused and (self.refused.line, self.refused.msg)
            why, times = what, times + 1 if what and what == why else 0
            if times > 9 and not isinstance(self.refused, Late):
                raise self.refused
            if ty.folding and (n >= 6 or ty.changes == before):
                ty.fold(self.roots())
            elif n >= 10 and n % 5 == 0 and not ty.folding:
                # Do tuples nest deeper and deeper, so that the types will only keep growing?
                if ty.depth(self.roots()) > 40:
                    raise Refused(0, "type inference did not settle")
            if ty.changes == before:
                if self.refused:
                    raise self.refused.make() if isinstance(self.refused, Late) else self.refused
                break
        else:
            raise self.refused or Refused(0, "type inference did not settle")
        for f in self.r.funs.values():
            f.calls.clear()
            f.direct.clear()
        self.final = True
        # Effects and captured names settle here; the last walk then sees them all.
        for _ in range(8):
            before = [(f, len(f.effects), len(f.assigns), len(f.uses), f.live) for f in self.r.funs.values()] + [len(self.vol), len(self.volv), sum(hasattr(v, "unsure") for v in self.main.vars)]
            self.obs, self.sites, self.loops_open, self.closures = {}, [], {}, []
            ty.named.clear()  # an earlier walk may have named a type that has grown since
            self.walk_all()
            if before == [(f, len(f.effects), len(f.assigns), len(f.uses), f.live) for f in self.r.funs.values()] + [len(self.vol), len(self.volv), sum(hasattr(v, "unsure") for v in self.main.vars)] and _:
                break
        if ty.changes != self.settled:
            raise Refused(0, "type inference did not settle")
        self.recursion()
        self.boxes()

    def roots(self):
        """The types of all variables, results, fields and expressions."""
        fs = list(self.r.funs.values())
        return [v.t for f in fs for v in f.vars] + [f.ret for f in fs] + [t for c in self.classes.values() for t in c.fields.values()] + [n.ty for f in fs for n in ast.walk(f.node) if isinstance(getattr(n, "ty", None), T)]

    def walk_all(self):
        done = set()
        while True:
            todo = [f for f in self.r.funs.values() if f.live and f not in done and not isinstance(f.node, ast.Lambda)]
            if not todo:
                break
            for f in todo:
                done.add(f)
                self.function(f)
        self.settled = ty.changes

    def recursion(self):
        reach = {f: set(f.calls) for f in self.r.funs.values()}
        grew = True
        while grew:
            grew = False
            for f in reach:
                new = set().union(*(reach[g] for g in reach[f])) - reach[f]
                if new:
                    reach[f] |= new
                    grew = True
        for f in reach:
            f.recursive = f in reach[f]
            if f.recursive:
                self.obs[f.node, "recursion"] = (False, "RecursionError", f"recursion depth of {f.name} is not bounded", f.node.lineno, None, f)

    def function(self, f):
        self.f, self.st, self.cover = f, State(self.terms), []
        self.brk, self.quiet = [], 0
        for v in f.vars:
            if v not in f.params:
                self.st.unbound.add(v)
        end = self.block(f.node.body, self.st)
        f.falls = end is not None
        if end is not None and f is not self.main and not f.gen:
            flow(T("none"), f.ret)

    # ----- obligations -----
    def ob(self, node, kind, ok, exc, text):
        """Record that this operation cannot raise exc, or that we could not show it."""
        node.ok = getattr(node, "ok", None) or {}
        # An operation can be walked more than once. A later walk may know facts that hold only because
        # the operation succeeded, so every walk has to prove it.
        ok = ok and (not self.final or self.obs.get((node, kind), (True,))[0])
        node.ok[kind] = bool(ok)
        cover = any(self.is_exc(exc, c) for cs in self.cover for c in cs)
        self.obs[node, kind] = (bool(ok), exc, text, getattr(node, "lineno", 0), cover, self.f)
        return ok

    def ok(self, node, kind):
        return "true" if getattr(node, "ok", {}).get(kind) else "false"

    def only(self, e, t, allowed, what, exc="TypeError"):
        """Restrict e to the kinds an operation accepts."""
        if getattr(e, "nar", None) is t and getattr(e, "empty_ok", False):
            return t
        good = frozenset(k for k in t.kinds if k in allowed or (k.startswith("obj:") and "obj" in allowed))
        if good == t.kinds and getattr(e, "nar", None) is t:
            return t  # restricted before, by the same operation
        e.nar = None
        if good != t.kinds:
            bad = ", ".join(sorted(t.kinds - good))
            if "dict" in allowed:
                self.stored(e, t)
            need = NEEDS.get(what.split("(")[0], ())
            self.plain_member(e, t, allowed)
            mine = [k for k in sorted(t.kinds - good) if k.startswith("obj:") and any(m in t.p(k).cls.methods for m in need)]
            if mine and what == "iteration":
                raise Again(e, "iterating an object or a collection:" + ",".join(k[4:] for k in mine))
            if mine:
                raise Refused(getattr(e, "lineno", 0), f"{ast.unparse(e)} may be {bad}, and {what} on one of several types is not supported yet")
            if not good and "cls" in t.kinds and what != "raise" and any(f.name.removesuffix("$by_value") in t.p("cls").fs for f in self.r.funs.values() if f.name.endswith("$by_value")):
                raise Refused(getattr(e, "lineno", 0), f"{what} on an enumeration that is held in a variable is not supported yet")
            if not good:
                d = Dead(f"{ast.unparse(e)} is always {bad} here, so {what} fails")
                name = what[1:].removesuffix("()")
                text = f"'@' object has no attribute '{name}'" if exc == "AttributeError" and what[0] == "." and name.isidentifier() else WRONG.get(what)
                d.says = (e, exc, text) if text and bad and hasattr(e, "cg") else None
                raise d
            e.nar, e.empty_ok, e.nar_exc = t.view(good), False, self.excs[exc]
            name = what[1:].removesuffix("()")
            e.nar_msg = f"'@' object has no attribute '{name}'" if exc == "AttributeError" and what[0] == "." and name.isidentifier() else WRONG.get(what)
            self.ob(e, "type", False, exc, f"{ast.unparse(e)} may be {bad}")
            v = self.var_of(e)
            if v and not any(k.startswith("obj:") and getattr(t.p(k).cls.node, "plain", None) for k in t.kinds - good):  # whose value passes too
                self.st.kinds[v] = good
            return e.nar
        if not good:
            raise Dead
        return t

    def flagged(self, *ts):
        """Is one of these a member of an IntFlag, whose | & ^ ~ give a member again?"""
        return any(k.startswith("obj:") and getattr(t.p(k).cls.node, "flag", False) for t in ts for k in t.kinds)

    def plain_member(self, e, t, allowed=("int", "str")):
        """A member of IntEnum or a similar class where a number or text is needed: use its value."""
        k = next(iter(t.kinds), "")
        if len(t.kinds) == 1 and k.startswith("obj:") and getattr(t.p(k).cls.node, "plain", None) in allowed:
            if isinstance(e, Slot):
                raise Open(e)
            raise Again(e, "the value of an enumeration")
        mine = sorted(k[4:] for k in t.kinds if k.startswith("obj:") and getattr(t.p(k).cls.node, "plain", None) in allowed)
        if mine and len(mine) < len(t.kinds) and not isinstance(e, Slot):
            raise Again(e, "an enumeration or something else:" + ",".join(mine))

    def ev_open(self, node):
        """The type of an expression with placeholders, using the value inside where one stands for an object based on int or str."""
        st = self.st.copy()
        while True:
            try:
                return self.ev(node)
            except Open as o:
                self.st, found = st.copy(), []

                class Do(ast.NodeTransformer):
                    def visit(self, n):
                        if n is not o.slot:
                            return self.generic_visit(n)
                        found.append(n)
                        return ast.copy_location(ast.Attribute(n, "value", ast.Load()), n)
                Do().generic_visit(node)
                if not found:
                    raise

    def stored(self, e, t):
        """An object of a class based on dict, used as a dictionary: use the one inside."""
        k = next(iter(t.kinds), "")
        data = getattr(t.p(k).cls.node, "storage", None) if len(t.kinds) == 1 and k.startswith("obj:") else None
        if data:
            raise Again(e, f"storage:{data}")

    def no_empty(self, e, t, indexing=False):
        """() is often a default for a missing list; treat it as an empty one."""
        if "tuple" in t.kinds and t.p("tuple").items == []:
            rest = t.kinds - {"tuple", "none"}
            if len(rest) == 1 and rest <= {"list", "dict", "set", "deque"}:
                if indexing:
                    return self.only(e, t, t.kinds - {"tuple"}, "indexing", "IndexError")
                if t.kinds == rest | {"tuple"}:
                    e.nar, e.empty_ok = t.view(rest), True
                    return e.nar
        return t

    def var_of(self, e):
        if isinstance(e, ast.Name) and getattr(e, "d", None) is not None:
            return e.d.find().var
        if isinstance(e, ast.NamedExpr):
            return e.target.d.find().var
        return None

    # ----- C++ helpers -----
    def g(self, e):
        c = e.cg()
        if getattr(e, "nar", None) is not None:
            if getattr(e, "empty_ok", False):
                return f"or_empty<{ctype(e.nar)}>({c})"
            return f"want<{ctype(e.nar)}>({c}, {e.lineno}, {getattr(e, 'nar_exc', 'E_Type')}{f', "{e.nar_msg}"' if getattr(e, 'nar_msg', None) else ''})"
        return c

    def lazy(self, e):
        return getattr(e, "lazy", False)

    def gs(self, e, t):
        """C++ for e converted to the storage type t."""
        src = e.nar if getattr(e, "nar", None) is not None else e.ty
        c = self.g(e)
        if self.lazy(e):
            c = f"iter_<{ctype(collapse(t.p('iter')).e)}>({c}, {e.lineno})"
            return c if len(t.kinds) == 1 else f"{ctype(t)}{{{{{c}}}}}"
        want = ctype(t)
        return c if c.startswith(f"mk<{want[4:-1]}>(") else f"co<{want}>({c})"

    def noisy(self, g):
        """Can it matter when the function g runs? Yes, unless it and all it calls plainly only compute a value."""
        if g in self.quiet_ones:
            return self.quiet_ones[g]
        out, seen, todo = False, {g}, [g]
        while todo and not out:
            f = todo.pop()
            out = self.quiet_ones[f] if f in self.quiet_ones else self.noisy_alone(f)
            new = [h for h in f.direct if h not in seen]
            seen.update(new)
            todo += new
        if self.final:
            self.quiet_ones[g] = out
        return out

    def noisy_alone(self, g):
        if g.gen:
            return True
        if g not in self.loud_parts:
            # The tree stays the same, so only what the types decide about its calls is asked again.
            this = g.node.args.args[0].arg if g.node.args.args and g.name.split("$")[-1] == "__init__" else None
            nodes = list(ast.walk(g.node))
            sure = any(isinstance(n, (ast.Raise, ast.Global, ast.Nonlocal, ast.Delete, ast.NamedExpr, ast.With, ast.Try, ast.While, ast.Assert)) or isinstance(n, (ast.Attribute, ast.Subscript)) and not isinstance(n.ctx, ast.Load) and not (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == this) for n in nodes)
            self.loud_parts[g] = sure, [n for n in nodes if isinstance(n, ast.Call)]
        sure, calls = self.loud_parts[g]
        return sure or any(not getattr(n, "pure", False) and not getattr(n, "entered", ()) for n in calls)

    def is_loud(self):
        if self.loud is None:
            self.loud = any(self.noisy(f) for c in self.classes.values() for m in ("__eq__", "__hash__", "__str__", "__repr__", "__bool__", "__len__") if (f := c.methods.get(m)) and f.live)
        return self.loud

    def impure(self, e):
        if any(map(self.noisy, getattr(e, "entered", ()))):
            return True
        if self.final and not isinstance(e, (ast.Name, ast.Constant)):
            # Comparing, hashing and printing objects calls their methods, also from inside collections.
            if self.is_loud() and any(isinstance(n, (ast.Call, ast.Compare, ast.BoolOp, ast.IfExp, ast.JoinedStr, ast.UnaryOp, ast.BinOp, ast.Subscript, ast.Dict, ast.Set)) for n in ast.walk(e)):
                return True
        for n in ast.walk(e):
            if isinstance(n, ast.NamedExpr):
                return True
            if isinstance(n, ast.Call) and not getattr(n, "pure", False):
                return True
            # Reading a defaultdict may insert the key.
            if isinstance(n, ast.Subscript) and getattr(n.value, "ty", None) is not None and "dict" in n.value.ty.kinds and "default" in n.value.ty.p("dict").modes:
                return True
        return False

    def still(self, x):
        """Whether nothing in x, an expression or a list of statements, can change a collection that exists already."""
        if self.is_loud():
            return False
        if isinstance(x, list):
            return all(map(self.still_step, x))
        for n in ast.walk(x):
            if isinstance(n, (ast.NamedExpr, ast.Lambda, ast.Yield, ast.YieldFrom, ast.Await)):
                return False
            entered = getattr(n, "entered", ())
            if isinstance(n, ast.Call) and not getattr(n, "pure", False) and not entered or not all(map(self.tame, entered)):
                return False
            if isinstance(n, ast.Subscript) and getattr(n.value, "ty", None) is not None and "dict" in n.value.ty.kinds and "default" in n.value.ty.p("dict").modes:
                return False
        return True

    def still_step(self, s):
        if isinstance(s, (ast.Pass, ast.Break, ast.Continue)):
            return True
        if isinstance(s, ast.Return):
            return s.value is None or self.still(s.value)
        if isinstance(s, ast.If):
            return self.still(s.test) and self.still(s.body) and self.still(s.orelse)
        if isinstance(s, ast.For):
            return isinstance(s.target, ast.Name) and self.still(s.iter) and self.still(s.body) and self.still(s.orelse)
        if isinstance(s, ast.Assign):
            return all(isinstance(t, ast.Name) for t in s.targets) and self.still(s.value)
        return isinstance(s, ast.AugAssign) and self.scalar_step(s) and self.still(s.value)

    def scalar_step(self, s):
        t = getattr(s.target, "ty", None)
        if t is None and self.var_of(s.target) is not None:
            t = self.var_of(s.target).t
        return isinstance(s.target, ast.Name) and t is not None and t.kinds <= {"int", "float", "str", "bool"}

    def tame(self, g):
        """Whether calling g only computes a value and leaves every collection alone."""
        if g not in self.tame_ones:
            seen, todo = {g}, [g]
            while todo:
                new = [h for h in todo.pop().direct if h not in seen]
                seen.update(new)
                todo += new
            self.tame_ones[g] = not self.noisy(g) and all(self.scalar_step(n) for f in seen for n in ast.walk(f.node) if isinstance(n, ast.AugAssign))
        return self.tame_ones[g]

    def alias_of(self, target, el, code):
        """The loop variable as another name for the item, for a loop in which the item stays where it is. None if it needs a copy of its own."""
        v = self.var_of(target)
        if v is None or v.boxed or v.flag or v.captured or ctype(v.t) != ctype(el) or not ctype(el).startswith(("Str", "Ref<", "Un<")):
            return None
        return f"auto&& {v.c} = {code};"

    def fails(self, e):
        return any(getattr(n, "nar", None) is not None or not all((getattr(n, "ok", None) or {}).values()) for n in ast.walk(e))

    def settled_name(self, e):
        v = self.var_of(e) if isinstance(e, ast.Name) else None
        return v is not None and e.ty.kinds == v.t.kinds

    def seq(self, es, cs, fmt, first=(), force=False):
        """Python evaluates operands left to right; C++ does not promise that. The operands in first go before the others."""
        rank = {id(x): i for i, x in enumerate(first)}
        live = sorted((i for i, e in enumerate(es) if not isinstance(e, (ast.Constant, ast.Lambda))), key=lambda i: rank.get(id(es[i]), len(rank)))
        # When an operand can fail, later ones may only be valid because it did not, and the order decides
        # which error is raised. A variable of a settled type is valid either way.
        risky = [i for i in live if self.fails(es[i])]
        if len(live) < 2 or not force and not (any(self.impure(es[i]) for i in live) or risky and any(i in risky or not self.settled_name(es[i]) for i in live[live.index(risky[0]) + 1:])):
            return fmt(*cs)
        self.n += 1
        out = [f"auto q{self.n}_{i} = {cs[i]};" for i in live]
        names = [f"std::move(q{self.n}_{i})" if i in live else c for i, c in enumerate(cs)]
        return f"({{ {' '.join(out)} {fmt(*names)}; }})"

    def hoist(self, parts, inner):
        """The code of inner(), after computing the given parts in this order if the order can matter."""
        parts = [x for x in parts if x is not None and not isinstance(x, (ast.Constant, ast.Lambda, ast.Starred)) and hasattr(x, "cg") and getattr(x, "ty", None) is not None]
        if sum(self.impure(x) or self.fails(x) for x in parts) < 2:
            return inner()
        self.n += 1
        n, out, old = self.n, [], []
        for i, x in enumerate(parts):
            if self.lazy(x) or x.ty.kinds & {"iter", "func", "cls"} and not (isinstance(x, (ast.Subscript, ast.Call)) and x.ty.kinds == {"func"}):
                continue
            nar = getattr(x, "nar", None)
            out.append(f"auto k{n}_{i} = {self.g(x)};")
            old.append((x, x.cg, x.ty, nar))
        for x, _, t, nar in old:
            x.cg, x.ty, x.nar = lambda c=f"k{n}_{parts.index(x)}": c, nar if nar is not None else t, None
        try:
            return f"({{ {' '.join(out)} {inner()}; }})"
        finally:
            for x, *was in old:
                x.cg, x.ty, x.nar = was

    # ----- terms and numeric facts -----
    def term(self, e):
        if isinstance(e, ast.NamedExpr):
            e = e.target
        if isinstance(e, ast.Name):
            v = self.var_of(e)
            return self.terms.add(f"v{v.id}", {v}, ()) if v and v not in self.volv else None
        if isinstance(e, ast.Constant) and isinstance(e.value, str):
            return self.terms.add(repr(e.value), (), ())
        if isinstance(e, ast.Constant) and type(e.value) is int:
            return self.terms.add(f"#{e.value}", (), ())
        if isinstance(e, ast.Subscript) and not isinstance(e.slice, ast.Slice):
            a, b = self.term(e.value), self.term(e.slice)
            if a and b and hasattr(e.value, "ty"):
                ia, ib = self.terms.info[a], self.terms.info[b]
                ps = [e.value.ty.p(k) for k in e.value.ty.kinds if k in ("list", "dict", "deque")]
                if any(self.volatile(p) for p in ps):
                    return None
                return self.terms.add(f"{a}[{b}]", ia[0] | ib[0], ia[1] | ib[1] | set(ps))
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "len" and len(e.args) == 1:
            return self.lenterm(e.args[0])
        return None

    def volatile(self, p):
        return bool(self.vol) and any(q.find() is p for q in self.vol)

    def cont(self, e):
        """Term for the contents of a container, forgotten when the container changes."""
        t = self.term(e)
        if not t or not hasattr(e, "ty"):
            return None
        i = self.terms.info[t]
        for k in ("list", "dict", "set", "deque"):
            if k in e.ty.kinds:
                return None if self.volatile(e.ty.p(k)) else self.terms.add(f"in({t})", i[0], i[1], e.ty.p(k))
        return None

    def lenterm(self, e):
        t = self.term(e)
        if not t or not hasattr(e, "ty"):
            return None
        i, sub = self.terms.info[t], None
        for k in ("list", "dict", "set", "deque"):
            if k in e.ty.kinds:
                sub = e.ty.p(k)
                if self.volatile(sub):
                    return None
        return self.terms.add(f"len({t})", i[0], i[1], sub)

    def lin(self, e):
        c = const_int(e)
        if c is not None:
            return "0", c
        if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Add, ast.Sub)):
            b = const_int(e.right)
            a = self.lin(e.left)
            if a and b is not None:
                return a[0], a[1] + (b if isinstance(e.op, ast.Add) else -b)
            a = const_int(e.left)
            b = self.lin(e.right)
            if b and a is not None and isinstance(e.op, ast.Add):
                return b[0], b[1] + a
            return None
        if not hasattr(e, "ty") or not e.ty.kinds <= {"int", "bool"}:
            return None
        t = self.term(e)
        return (t, 0) if t else None

    def rng(self, e):
        """Interval for an integer expression."""
        c = const_int(e)
        if c is not None:
            return c, c
        lo, hi = -INF, INF
        l = self.lin(e)
        if l:
            lo, hi = self.st.range(*l)
        if isinstance(e, ast.BinOp):
            (a, b), (c, d) = self.rng(e.left), self.rng(e.right)
            if isinstance(e.op, ast.Add):
                lo, hi = max(lo, a + c), min(hi, b + d)
            elif isinstance(e.op, ast.Sub):
                lo, hi = max(lo, a - d), min(hi, b - c)
            elif isinstance(e.op, ast.Mult) and a >= 0 and c >= 0:
                lo, hi = a * c if a and c else 0, b * d if INF not in (b, d) else INF
            elif isinstance(e.op, ast.FloorDiv) and a >= 0 and c > 0:
                lo, hi = a // d if d != INF and a != INF else 0, b if b == INF else b // c
            elif isinstance(e.op, ast.Mod) and c > 0:
                lo, hi = 0, d - 1
        elif isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and getattr(e.func, "d", 1) is None:
            n = e.func.id
            if n in ("len", "abs", "ord"):
                lo = max(lo, 0)
            elif n in ("min", "max") and len(e.args) > 1 and not e.keywords and all(hasattr(a, "ty") and a.ty.kinds <= NUM for a in e.args):
                r = [self.rng(a) for a in e.args]
                f = min if n == "min" else max
                lo, hi = f(x for x, _ in r), f(x for _, x in r)
            elif n == "int" and len(e.args) == 1 and self.decimal(e.args[0]):
                lo = 0
        elif isinstance(e, ast.IfExp):
            (a, b), (c, d) = self.rng(e.body), self.rng(e.orelse)
            lo, hi = min(a, c), max(b, d)
        return lo, hi

    def le(self, a, b, c=0):
        """Is a - b <= c for two integer expressions?"""
        x, y = self.lin(a), self.lin(b)
        if x and y and self.st.bound(x[0], y[0]) + x[1] - y[1] <= c:
            return True
        return self.rng(a)[1] - self.rng(b)[0] <= c

    def decimal(self, e):
        if isinstance(e, ast.Constant) and isinstance(e.value, str):
            return e.value.isascii() and e.value.isdigit()
        if getattr(e, "digits", False):
            return True
        t = self.term(e)
        return t is not None and (("dec", t) in self.st.f or {("dig", t), ("asc", t)} <= self.st.f)

    # ----- assignment -----
    def handed(self, e, given, fs):
        """An iterator passed to a function value, and one that comes back."""
        mine = lambda x: getattr(x, "owned", False) and not self.binds(x.owned)
        all_mine = not any(not isinstance(x, ast.Starred) and "iter" in x.ty.kinds and not mine(x) for x in given if hasattr(x, "ty"))
        for v in [v for f in fs for v in f.params] if not all_mine else ():
            if not getattr(v, "borrowed", False):
                v.borrowed = True
                ty.bump()
        # A lambda such as x -> self.rows(x) gives what its body gives.
        if all_mine and not any("iter" in f.node.body.ty.kinds and not mine(f.node.body) if isinstance(f.node, ast.Lambda) and hasattr(f.node.body, "ty") else self.binds(f) if f.gen else False for f in fs):
            from calls import Free
            e.owned = Free

    def apart(self, t):
        """Do the functions that t may be hold all they need?  They keep their variables, but one may be an iterator."""
        return all(not (getattr(v, "borrowed", False) and "iter" in v.t.kinds) for f in t.p("func").fs for v in self.held(f.node, f))

    def lend(self, v, t, e):
        """Note a variable that may hold an iterator which needs the variables of some running function."""
        if e is None:
            return  # an item of a collection holds what it needs
        if "iter" in t.kinds and not (getattr(e, "owned", False) and not self.binds(e.owned)) and not getattr(v, "borrowed", False):
            v.borrowed = True
            ty.bump()

    def set_var(self, v, t, e=None):
        """Bind v to a value of type t, optionally the expression e."""
        st = self.st
        flow(t, v.t)
        self.lend(v, t, e)
        info, new, facts = None, [], []
        if self.final and e is not None and not self.lazy(e):
            me = f"v{v.id}"
            src = e.value if isinstance(e, ast.NamedExpr) else e
            kinds = t.kinds
            if kinds <= {"int", "bool"} and kinds:
                l = self.lin(src)
                if l and v in self.terms.info[l[0]][0] and l[0] == me:
                    info = l[1]
                elif l and v not in self.terms.info[l[0]][0]:
                    new += [(me, l[0], l[1]), (l[0], me, -l[1])]
                lo, hi = self.rng(src)
                if lo > -INF:
                    new.append(("0", me, -lo))
                if hi < INF:
                    new.append((me, "0", hi))
                if isinstance(src, ast.Call) and isinstance(src.func, ast.Name) and src.func.id in ("min", "max") and len(src.args) > 1:
                    for a in src.args:
                        l = self.lin(a) if hasattr(a, "ty") else None
                        if l and v not in self.terms.info[l[0]][0]:
                            new.append((me, l[0], l[1]) if src.func.id == "min" else (l[0], me, -l[1]))
            else:
                s = self.term(src)
                if s and v not in self.terms.info[s][0]:
                    facts = [(f[0], *(me if x == s else x for x in f[1:])) for f in st.f if s in f[1:]]
                if kinds == {"str"} and getattr(src, "digits", False):
                    facts.append(("dec", me))
                L = self.lenterm(src)
                if not L or v not in self.terms.info[L][0]:
                    i = self.terms.add(f"len({me})", {v}, (), next((t.p(k) for k in ("list", "dict", "set", "deque") if k in kinds), None))
                    if L:
                        new += [(i, L, 0), (L, i, 0)]
                        lo, hi = st.range(L)
                        new += [("0", i, -lo)] + ([(i, "0", hi)] if hi < INF else [])
                    if isinstance(src, (ast.List, ast.Tuple, ast.Dict)) and not any(isinstance(x, ast.Starred) for x in getattr(src, "elts", [])):
                        k = len(src.elts) if not isinstance(src, ast.Dict) else None
                        if k is not None:
                            new += [(i, "0", k), ("0", i, -k)]
                    r = src
                    if isinstance(r, ast.BinOp) and isinstance(r.op, ast.Mult) and isinstance(r.left, ast.List) and len(r.left.elts) == 1:
                        # len([x] * n) is max(n, 0)
                        c = self.lin(r.right)
                        if c and v not in self.terms.info[c[0]][0]:
                            new.append((c[0], i, -c[1]))
                            lo, hi = self.rng(r.right)
                            if lo >= 0:
                                new += [(i, c[0], c[1]), ("0", i, -lo)] + ([(i, "0", hi)] if hi < INF else [])
            self.terms.add(me, {v}, ())
        if info is not None:
            me = f"v{v.id}"
            old = {k: c for k, c in st.d.items() if (k[0] == me) != (k[1] == me)}
            st.kill_var(v)
            for (a, b), c in old.items():
                if v in self.terms.info[a][0] and a != me or v in self.terms.info[b][0] and b != me:
                    continue
                st.add(a, b, c + info if a == me else c - info)
        else:
            st.kill_var(v)
        for a, b, c in new:
            st.add(a, b, c)
        st.f |= set(facts)
        st.kinds[v] = t.kinds
        st.unbound.discard(v)
        v.writers.add(self.f)
        if v.captured:
            if v.owner is not self.f:
                self.f.assigns.add(v)
                self.f.uses.add(v)
            if v.writers - {v.owner}:
                del st.kinds[v]

    def assign(self, t, src, e=None):
        """Bind target t to a value of type src. e is the source expression if it is a single value."""
        if isinstance(t, ast.Name):
            v = t.d.find().var
            self.set_var(v, src, e)
        elif isinstance(t, (ast.Tuple, ast.List)):
            self.unpack(t, src, e)
        elif isinstance(t, ast.Subscript):
            self.setitem(t, src)
        elif isinstance(t, ast.Attribute):
            b = self.ev(t.value)
            objs = {k for k in b.kinds if k.startswith("obj:")}
            if any(b.p(k).cls.frozen and t.attr.removesuffix("_kept") + "_make" not in b.p(k).cls.methods for k in objs) and getattr(self.f.node, "name", "") != "__init__" and not hasattr(t, "made"):
                if len(objs) > 1:
                    raise Refused(t.lineno, "setting a field of one of several classes, some frozen, is not supported yet")
                raise Again(t, "a field of a frozen class")
            if len(objs) > 1:
                # One of several classes, each with its own field.
                b = self.only(t.value, b, objs, f".{t.attr}", "AttributeError")
                t.several = []
                for k in sorted(b.kinds):
                    one, c = b.view({k}), b.p(k).cls
                    # A class whose objects can't be given this field stops the program there.
                    unable = t.attr not in c.sure and any(h[0] == f"late:{c.name}.{t.attr}" for h in self.module.hints)
                    t.several.append((one, None if unable else self.field(t, one, True)))
                if not any(f for _, f in t.several):
                    raise Refused(t.lineno, f"setting {t.attr} from outside the class is not supported yet")
                for one, f in t.several:
                    if f is None:
                        continue
                    flow(src, f)
                    self.mutate(one.p(next(iter(one.kinds))), "set")
                return
            f = self.field(t, b)
            flow(src, f)
            self.mutate(self.only(t.value, b, {"obj"}, "attribute access").p(next(iter(t.value.ty.kinds & {k for k in t.value.ty.kinds if k.startswith("obj:")}))), "set")
        else:
            raise Refused(t.lineno, "this assignment target is not supported yet")

    def unpack(self, t, src, e):
        star = [i for i, x in enumerate(t.elts) if isinstance(x, ast.Starred)]
        kinds = src.kinds
        good = kinds & {"tuple", "list", "str", "iter", "deque", "set", "dict", "range"}
        whole = next(iter(kinds)) if len(kinds) == 1 else ""
        t.fit = None
        if not good and len(kinds) > 1 and not star:
            # One of several named tuples: only one of them has this many fields.
            size = lambda k: len(src.p(k).cls.methods["astuple_"].node.body[-1].value.elts) if k.startswith("obj:") and "astuple_" in src.p(k).cls.methods else -1
            fits = [k for k in kinds if size(k) == len(t.elts)]
            if len(fits) == 1:
                whole = fits[0]
                t.fit = src = src.view({whole})
                self.ob(t, "unpack", False, "ValueError", f"unpacking needs exactly {len(t.elts)} values")
        if whole.startswith("obj:") and "astuple_" in src.p(whole).cls.methods:
            # A named tuple that is kept as an object.
            if not hasattr(t, "whole"):
                self.n += 1
                slot = ast.copy_location(Slot(f"w{self.n}", ast.Load()), t)
                t.whole = slot, ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(slot, "astuple_", ast.Load()), t), [], []), t)
            slot, call = t.whole
            slot.fixed = src
            return self.unpack(t, self.ev(call), None)
        t.whole = getattr(t, "whole", None) if kinds == {"tuple"} else None
        if e is not None and (star and kinds == {"range"} or not good and whole.startswith("obj:") and "__iter__" in src.p(whole).cls.methods):
            raise Again(e, "unpacking an object")
        if not good:
            if any(k.startswith("obj:") and {"__iter__", "__getitem__"} & {*src.p(k).cls.methods} for k in kinds):
                raise Refused(t.lineno, "unpacking one of several objects is not supported yet")
            raise Dead(f"a value of type {'/'.join(sorted(kinds))} cannot be unpacked")
        if len(good) != 1:
            self.unpacking = e
            return self.unpack_any(t, src, good, star)
        t.pre = None
        if good != kinds:
            self.ob(t, "type", False, "TypeError", f"the value unpacked here may be {', '.join(sorted(kinds - good))}")
            t.pre = src.view(good)
        k = next(iter(good))
        p = src.p(k) if k not in ("str", "range") else None
        n = len(t.elts)
        items = p and (p.items if k == "tuple" else p.shape if k == "list" else None)
        if items is not None and not star:
            if len(items) != n:
                raise Refused(t.lineno, f"{len(items)} values are unpacked into {n} names")
            t.how = "at"
            for i, x in enumerate(t.elts):
                part = None
                if isinstance(e, (ast.Tuple, ast.List)) and len(e.elts) == n:
                    part = e.elts[i]
                    # a, b = b, a: facts about later parts would refer to changed names
                    names = {y.id for z in t.elts for y in ast.walk(z) if isinstance(y, ast.Name)}
                    if any(isinstance(y, ast.Name) and y.id in names for y in ast.walk(part)):
                        part = None
                self.assign(x, items[i], part)
            return
        if k == "str":
            el = T("str")
        elif k == "range":
            el = T("int")
        elif k == "dict":
            el = p.k
        else:
            el = collapse(p).e
        fixed = n - len(star)
        L = self.lenterm(e) if e is not None and not self.lazy(e) else None
        lo, hi = self.st.range(L) if L else (0, INF)
        if p and p.find().n is not None:
            lo = hi = p.find().n
        want = f"unpacking needs {'at least ' if star else 'exactly '}{fixed} values"
        self.ob(t, "unpack", lo >= fixed and (star or hi <= fixed), "ValueError", want)
        t.how, t.el, t.star = ("star" if star else "pack"), el, star[0] if star else None
        for i, x in enumerate(t.elts):
            if isinstance(x, ast.Starred):
                x.lst = x.lst if hasattr(x, "lst") else T()
                if "list" not in x.lst.kinds:
                    x.lst.find().ks["list"] = P("list")
                if k in ("str", "range"):
                    flow(el, x.lst.p("list").e)
                elif x.lst.p("list").e.find() is not el.find():
                    merge(x.lst.p("list").e, el)
                self.assign(x.value, x.lst)
            else:
                self.assign(x, el)

    def unpack_any(self, t, src, good, star):
        """a, b = x, where x is one of several collections: which one is found at run time."""
        n = len(t.elts)
        if star and isinstance(getattr(self, "unpacking", None), ast.expr):
            raise Again(self.unpacking, "unpacking an object")
        t.how, t.pre = "any", None
        if not hasattr(t, "mix"):
            t.mix = [T() for _ in t.elts]
        t.first = star[0] if star else None
        into = list(t.mix)
        if star:
            rest = t.mix[star[0]].find()
            if "list" not in rest.ks:
                rest.ks["list"] = P("list")
            into[star[0]] = rest.p("list").e
        for k in sorted(good):
            p = src.p(k) if k not in ("str", "range") else None
            items = p and (p.items if k == "tuple" else p.shape if k == "list" else None)
            if items is not None:
                if star and len(items) >= n - 1:
                    s, after = star[0], n - 1 - star[0]
                    for i, a in enumerate(items):
                        flow(a, into[i if i < s else i - len(items) + n if i >= len(items) - after else s])
                elif len(items) == n and not star:
                    for a, b in zip(items, t.mix):
                        flow(a, b)
                continue
            el = T("str") if k == "str" else T("int") if k == "range" else p.k if k == "dict" else collapse(p).e
            for b in into:
                flow(el, b)
        self.ob(t, "unpack", False, "ValueError", f"unpacking needs {'at least' if star else 'exactly'} {n - len(star)} values")
        if good != src.kinds:
            self.ob(t, "type", False, "TypeError", f"the value unpacked here may be {', '.join(sorted(src.kinds - good))}")
        for x, m in zip(t.elts, t.mix):
            self.assign(x.value if isinstance(x, ast.Starred) else x, m)

    def put(self, t, src, code):
        """C++ statements that store code, a value of type src, into target t."""
        if isinstance(t, ast.Name):
            v = t.d.find().var
            f = f" {v.c}_set = true;" if v.flag else ""
            return f"{v.c} = co<{ctype(v.t)}>({code});{f}"
        if isinstance(t, ast.Subscript):
            return self.putitem(t, src, code)
        if isinstance(t, ast.Attribute) and getattr(t, "several", None):
            self.n += 1
            q = f"o{self.n}"
            parts = " else ".join(f"if constexpr (std::is_same_v<D<decltype({q})>, {ctype(one)}>) " + (f"{q}->m_{t.attr} = co<{ctype(f)}>(v{q});" if f else f"stop(str_(S_(\"setting {t.attr} on this class is not supported by the experiment\")), {t.lineno});") for one, f in t.several)
            return f"{{ auto v{q} = {code}; std::visit([&](auto&& {q}) {{ {parts} }}, ({self.g(t.value)}).v); }}"
        if isinstance(t, ast.Attribute):
            return f"{self.g(t.value)}->m_{t.attr} = co<{ctype(t.fld)}>({code});"
        if getattr(t, "whole", None):
            (slot, call), t.whole = t.whole, None
            if t.fit is not None:
                fit = ctype(t.fit)
                code = f"std::visit([&](auto&& c) -> {fit} {{ if constexpr (std::is_same_v<D<decltype(c)>, {fit}>) return c; else {{ stop(str_(S_(\"unpacking this value here is not supported by the experiment\")), {t.lineno}); __builtin_trap(); }} }}, ({code}).v)"
            return f"{{ auto {slot.id} = {code}; {self.put(t, call.ty, call.cg())} }}"
        self.n += 1
        q = f"u{self.n}"
        if t.pre is not None:
            code, src = f"want<{ctype(t.pre)}>({code}, {t.lineno})", t.pre
        if t.how == "at":
            k = "tuple" if "tuple" in src.kinds else "list"
            items = src.p(k).items if k == "tuple" else src.p(k).shape
            return f"{{ auto {q} = {code}; " + " ".join(self.put(x, items[i], f"at<{i}>({q})") for i, x in enumerate(t.elts)) + " }"
        if t.how == "any":
            return f"{{ auto {q} = {'unpack_any' if t.first is None else 'unpack_rest'}<std::tuple<{', '.join(map(ctype, t.mix))}>{'' if t.first is None else f', {t.first}'}>({code}, {t.lineno}); " + " ".join(self.put(x.value if isinstance(x, ast.Starred) else x, m, f"at<{i}>({q})") for i, (x, m) in enumerate(zip(t.elts, t.mix))) + " }"
        el = ctype(t.el)
        if t.how == "pack":
            return f"{{ auto {q} = unpack<{len(t.elts)}, {self.ok(t, 'unpack')}, {el}>({code}, {t.lineno}); " + " ".join(self.put(x, t.el, f"{q}.a[{i}]") for i, x in enumerate(t.elts)) + " }"
        s, after = t.star, len(t.elts) - 1 - t.star
        out = f"{{ auto {q} = list_<{el}>({code}, {t.lineno}); need({q}, {len(t.elts) - 1}, {t.lineno}); "
        for i, x in enumerate(t.elts):
            if i < s:
                out += self.put(x, t.el, f"{q}->v[{i}]")
            elif i == s:
                out += self.put(x.value, x.lst, f"mk<List<{el}>>(Vec<{el}>({q}->v.begin() + {s}, {q}->v.end() - {after}))")
            else:
                out += self.put(x, t.el, f"{q}->v[{q}->v.size() - {len(t.elts) - i}]")
        return out + " }"

    def mutate(self, p, mode):
        p = p.find()
        self.st.kill_p(p, mode)
        self.f.effects.add((p, mode))
        for lam in getattr(self, "lams", []):
            lam.effects.add((p, mode))

    def setitem(self, t, src):
        b = self.ev(t.value)
        t.k = None
        if any(k.startswith("obj:") for k in b.kinds):
            if not hasattr(t, "val"):
                t.val = ast.copy_location(Slot(f"w{id(t) % 9999991}", ast.Load()), t)
            t.val.fixed = src
            if hasattr(t.val, "ty"):
                t.val.ty = src
            if isinstance(t.slice, ast.Slice):
                if not hasattr(t, "bounds"):
                    t.bounds = [x or ast.copy_location(ast.Constant(None), t) for x in (t.slice.lower, t.slice.upper, t.slice.step)]
                for x in t.bounds:
                    self.ev(x)
                if self.dunder(t, t.value, b, "set_slice_", [*t.bounds, t.val]) is not None:
                    t.k = "obj"
                    return
                raise Refused(t.lineno, "slice assignment is only supported on lists")
            self.ev(t.slice)
            if self.dunder(t, t.value, b, "__setitem__", [t.slice, t.val]) is not None:
                t.k = "obj"
                return
        b = self.only(t.value, self.ev(t.value), {"list", "dict", "deque"}, "item assignment")
        if b.kinds == {"list", "dict"} and not isinstance(t.slice, ast.Slice) and self.ev(t.slice).kinds <= {"str", "tuple", "float", "none"}:
            b = self.only(t.value, b, {"dict"}, "item assignment")  # no list has such an index
        elif b.kinds == {"list", "dict"} and not isinstance(t.slice, ast.Slice) and "str" in self.ev(t.slice).kinds:
            # Parsed JSON with an index of any type: a dictionary, or the program stops.
            b = self.only(t.value, b, {"dict"}, "item assignment")
            t.value.nar_exc, t.value.nar_msg = "-1", "item assignment to what may be a list or a dictionary is not supported here by the experiment"
        if len(b.kinds) != 1:
            raise Refused(t.lineno, "item assignment on several container types is not supported yet")
        k = next(iter(b.kinds))
        p = b.p(k)
        t.k = k
        if isinstance(t.slice, ast.Slice):
            resized(p)
            if k != "list":
                raise Refused(t.lineno, "slice assignment is only supported on lists")
            self.slice_parts(t.slice)
            if src.kinds & {"tuple", "str", "set", "dict", "iter", "range", "deque"}:
                raise Again(t, "assigning to a slice")
            t.new = ast.copy_location(ast.Name("value", ast.Load()), t)
            s = self.only(t.new, src, {"list"}, "slice assignment")
            unify(s.p("list"), p)
            collapse(p)
            self.mutate(p, "any")
            return
        i = self.ev(t.slice)
        if k == "dict":
            flow(i, p.k)
            key = text_const(t.slice)
            p.store(key, src) if key is not None else flow(src, p.v)
            self.mutate(p, "grow")
            c, kt = self.cont(t.value), self.term(t.slice)
            if c and kt:
                self.st.f.add(("in", kt, c))
            return
        c = const_int(t.slice)
        if p.shape is not None and c is not None and -len(p.shape) <= c < len(p.shape):
            t.at = c % len(p.shape)
            flow(src, p.shape[t.at])
            self.ob(t, "index", True, "IndexError", "index in range")
        else:
            p = collapse(p)
            t.at = None
            self.only(t.slice, i, {"int", "bool"}, f"{k} index")
            flow(src, p.e)
            self.ob(t, "index", self.in_range(t.value, t.slice), "IndexError", f"{ast.unparse(t.slice)} is a valid index of {ast.unparse(t.value)}")
        self.mutate(p, "set")

    def putitem(self, t, src, code):
        if t.k == "obj":
            return f"{{ auto {t.val.id} = {code}; (void){t.cg()}; }}"
        b = self.g(t.value)
        if isinstance(t.slice, ast.Slice):
            # The new items come first, then the list and the bounds.
            if t.new.nar is not None:
                code = f"want<{ctype(t.new.nar)}>({code}, {t.lineno})"
            self.n += 1
            q, where = f"w{self.n}", [t.value, t.slice.lower, t.slice.upper, t.slice.step]
            if not any(x is not None and (self.impure(x) or self.fails(x)) for x in where):
                return f"set_slice({b}, {self.slice_code(t.slice)}, {code}, {t.lineno});"
            return f"{{ auto {q} = {code}; (void){self.hoist(where, lambda: f'set_slice({self.g(t.value)}, {self.slice_code(t.slice)}, std::move({q}), {t.lineno})')}; }}"
        el = self.item_type(t)
        self.n += 1
        q = f"w{self.n}"
        return f"{{ auto {q} = co<{ctype(el)}>({code}); {self.lval(t)} = std::move({q}); }}"

    def item_type(self, t):
        b = t.value.nar if getattr(t.value, "nar", None) is not None else t.value.ty
        p = b.p(t.k)
        return p.vals if t.k == "dict" else p.shape[t.at] if t.k == "list" and t.at is not None else p.e

    def lval(self, t):
        """C++ reference to an existing or new item."""
        b = self.g(t.value)
        bt = t.value.nar if getattr(t.value, "nar", None) is not None else t.value.ty
        if t.k == "dict":
            # Held in variables: a block in parentheses would give a copy of the item, not the item.
            key, q = self.gs(t.slice, bt.p("dict").k), self.n
            direct = self.seq([t.value, t.slice], [b, key], lambda a, k: f"slot({a}, {k})")
            if not direct.startswith("({") and not self.impure(t.slice):
                return direct
            return f"auto a{q} = {b}; auto k{q} = {key}; slot(a{q}, k{q})"
        if t.at is not None:
            return f"at<{t.at}>({b})"
        if all(self.impure(x) or self.fails(x) for x in (t.value, t.slice)):
            self.n += 1
            q = self.n
            return f"auto a{q} = {b}; auto k{q} = num({self.g(t.slice)}); idx<{self.ok(t, 'index')}>(a{q}, k{q}, {t.lineno})"
        return f"idx<{self.ok(t, 'index')}>({b}, num({self.g(t.slice)}), {t.lineno})"

    def in_range(self, x, i):
        """Is i a valid index of x?"""
        L = self.lenterm(x)
        c = const_int(i)
        p = next((x.ty.p(k) for k in ("list", "tuple", "deque") if k in x.ty.kinds), None)
        n = p.n if p and p.kind != "tuple" else None
        lo, hi = self.rng(i)
        size = self.st.range(L)[0] if L else 0
        if isinstance(x, ast.Constant) and isinstance(x.value, str):
            size = len(x.value)
        if n is not None:
            size = max(size, n)
        if lo >= 0:
            if hi < size:
                return True
            l = self.lin(i)
            return bool(l and L and self.st.bound(l[0], L) + l[1] <= -1)
        return c is not None and -c <= size or (hi < 0 and -lo <= size)

    # ----- expressions -----
    def ev(self, e, st=None):
        if st is not None:
            old, self.st = self.st, st
            try:
                return self.given({id(e): 0}, lambda: self.ev(e))
            finally:
                self.st = old
        known = self.known.get(id(e), 0)
        if known:
            return known
        m = getattr(self, "e_" + type(e).__name__, None)
        if m is None:
            raise Refused(e.lineno, f"{type(e).__name__} expressions are not supported yet")
        e.nar = None
        self.asked_for.append(e)
        try:
            t = m(e)
        finally:
            self.asked_for.pop()
        e.ty = t
        if "iter" in t.kinds and (isinstance(e, (ast.Attribute, ast.Subscript)) or isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute) and e.func.attr in ("pop", "popleft", "get", "setdefault", "get_nowait") and not getattr(e, "owned", False)):
            from calls import Free
            e.owned = Free  # it was stored, so it holds what it needs
        if hasattr(e, "kept_view") and t.kinds == {"iter"} and not getattr(e.func, "d", None):
            b = getattr(e.func.value, "ty", None)
            if b is not None and "dict" in b.kinds:
                raise Again(e, "keeping a view")
        if isinstance(e, ast.IfExp) and "iter" in t.kinds and all(not x.live or "iter" not in x.ty.kinds or getattr(x, "owned", False) and not self.binds(x.owned) for x in (e.body, e.orelse)):
            from calls import Free
            e.owned = Free
        if isinstance(e, ast.BoolOp) and "iter" in t.kinds and all("iter" not in getattr(x, "ty", t).kinds or getattr(x, "owned", False) and not self.binds(x.owned) for x in e.values):
            from calls import Free
            e.owned = Free
        if hasattr(e, "stored") and "iter" in t.kinds and not (getattr(e, "owned", False) and not self.binds(e.owned)):
            raise Again(e, "keeping an iterator") if self.final else ty.Late(e, lambda: Again(e, "keeping an iterator"), "keeping this iterator is not supported here")
        if not t.kinds or getattr(e, "never", False):
            d = Dead()
            d.node = e
            raise d
        if known is None:
            self.known[id(e)] = t
        return t

    def fresh(self, e, kind):
        """One container payload per creating expression."""
        if not hasattr(e, "made"):
            e.made = {}
        if kind not in e.made:
            e.made[kind] = P(kind)
        return of(kind, e.made[kind]), e.made[kind].find()

    def result(self, e):
        if not hasattr(e, "res"):
            e.res = T()
        return e.res

    def e_Constant(self, e):
        v = e.value
        if v is None:
            e.cg = lambda: "None()"
            return T("none")
        if isinstance(v, bool):
            e.cg = lambda: "true" if v else "false"
            return T("bool")
        if isinstance(v, int):
            e.cg = lambda: f"Int({v}L)" if abs(v) < 1 << 62 else f"norm(mpz_class(\"{v}\"))"
            return T("int")
        if isinstance(v, float):
            e.cg = lambda: f"{v!r}" if abs(v) < INF else "HUGE_VAL"
            return T("float")
        if isinstance(v, str):
            try:
                v.encode()
            except UnicodeEncodeError:
                raise Refused(e.lineno, "text with lone surrogates is not supported") from None
            e.cg = lambda: f"S_({(class_text if getattr(e, 'whole', False) else cstr)(v)})" if v else "Str()"
            return T("str")
        raise Refused(e.lineno, f"{type(v).__name__} constants are not supported yet")

    def e_Name(self, e):
        if e.d is None:
            if e.id == "__name__":
                e.cg = lambda: 'S_("__main__")'
                return T("str")
            if hasattr(e, "ever"):
                raise Dead(f"{e.id} is used before it is assigned")
            raise Refused(e.lineno, f"{e.id} is not supported as a value yet" if e.id in dir(__builtins__) or e.id in __builtins__ else f"{e.id} is not defined")
        v = e.d.find().var
        f = getattr(v, "fun", None)
        if f:
            return self.fun_value(e, f)
        if getattr(v, "cls", None):
            if v.cls not in self.classes or self.classes[v.cls].named:
                raise Refused(e.lineno, f"the class {v.cls} is not supported as a value yet")
            e.cg = lambda: f"Cls{{S_({class_text(v.cls)})}}"
            return self.class_value(e, [v.cls])
        if v.owner is not self.f:
            self.f.uses.add(v)
            for lam in self.lamstack():
                lam.uses.add(v)
        kinds = self.st.kinds.get(v)
        full = v.t.kinds
        if v in self.st.unbound and v.owner is self.f and v not in self.f.params:
            if not v.captured or v.owner is self.f:
                v.flag = v.flag or self.final
                if self.final:
                    self.ob(e, "bound", False, "UnboundLocalError", f"{e.id} may not be assigned yet")
        if hasattr(v, "unsure") and v.owner is not self.f:
            self.ob(e, "bound", False, "NameError", f"{e.id} is assigned before it is used")
        t = v.t if kinds is None or kinds == full else v.t.view(kinds)

        def cg():
            c = v.c
            if v.flag and getattr(e, "ok", {}).get("bound") is False:
                why = f"E_Name, {cstr(f"name '{e.id}' is not defined")}" if v.owner is self.main else f"E_Unbound, {cstr(f"cannot access local variable '{e.id}' where it is not associated with a value")}"
                c = f"(({v.c}_set ? void() : fail({why}, {e.lineno})), {v.c})"
            return c if ctype(t) == ctype(v.t) else f"co<{ctype(t)}>({c})"
        e.cg = cg
        if "iter" in t.kinds:
            from calls import Free
            e.owned = not getattr(v, "borrowed", False) and Free
        return t

    def class_value(self, e, names):
        t, p = self.fresh(e, "cls")
        if not p.fs >= set(names):
            p.fs |= set(names)
            ty.bump()
        return t

    def lamstack(self):
        return getattr(self, "lams", [])

    def fun_value(self, e, f):
        """A named function used as a value."""
        f.live = True
        t, p = self.fresh(e, "func")
        self.join_function(p, f, f.ret)
        a = f.node.args
        only = [*zip(a.kwonlyargs, a.kw_defaults)]
        if a.kwarg or any(d is None or not self.fixed(d) for _, d in only):
            raise Refused(e.lineno, f"{f.name} cannot be used as a value yet, because of its keyword arguments")
        n = len(f.params) - len(only)
        for (_, d), v in zip(only, f.params[n:]):
            flow(self.ev(d), v.t)
        if a.vararg:
            e.rest_type, r = self.fresh(e, "tuple")
            flow((q := p.find().e).view(q.kinds - rules_out(f, n - 1, q)), r.e)
            flow(e.rest_type, f.params[n - 1].t)
        given = lambda: ", ".join(self.caps(f) + [f"a{i}" for i in range(n)] + [self.gs(d, v.t) for (_, d), v in zip(only, f.params[n:])])
        self.uses_of(f, True)
        for g in [self.f, *self.lamstack()]:  # it hands on what the function value will hold
            g.uses |= {v for v in f.uses if v.owner not in (g, f, self.main) and v.captured}
        self.closures.append((e, f))

        def cg():
            if hasattr(f.node, "wraps") and self.with_name(t, "", "") != "":
                return f"wraps_<{ctype(t)}>({self.g(f.node.wraps)}, {self.identity(t, e, f, code())})"
            return self.with_name(t, getattr(f.node, "bound", None) or self.shown_name(f.name), self.identity(t, e, f, code()))

        def code():
            box, get = self.boxed(e, f)
            if p.find().any:
                return self.loose_code(e, f, box, get, f"{f.c}({given()})", p.find())
            return f"{box}({', '.join(f'{ctype(v.t)} a{i}' for i, v in enumerate(f.params[:n]))}) -> {ctype(f.ret)} {{ {get}return {f.c}({given()}); }}"
        e.cg = cg
        return t

    @staticmethod
    def shown_name(n):
        """The __name__ of a function that may have been renamed: C$f, f$2, f$plain and f$raw3 are all f."""
        if n in ty.shown:
            return ty.shown[n]
        parts = re.sub(r"[$](plain|raw[0-9]*)(?=[$]|$)", "", n).split("$")
        return parts[-1] if not parts[-1].isdigit() else parts[0]

    def with_name(self, t, n, code):
        """A function value knows its name only in programs that ask for one."""
        if not hasattr(self, "asks_name"):
            self.asks_name = any(isinstance(n, ast.Attribute) and n.attr in ("__name__", "__qualname__") for n in ast.walk(self.module))
        return f"named<{ctype(t)}>({cstr(n)}, {code})" if self.asks_name else code

    def identity(self, t, e, f, code):
        """The same function gives equal values each time it is named, in programs that compare functions."""
        if not hasattr(self, "asks_same"):
            fun = lambda x, deep=True: getattr(x, "ty", None) is not None and any(k == "func" or deep and k in ("list", "set", "dict", "tuple", "deque") and any(y is not None and "func" in y.kinds for p in [x.ty.p(k)] for y in [p.e, p.k, *(p.items or ()), *(p.shape or ())]) for k in x.ty.kinds)
            self.asks_same = any(isinstance(n, ast.Compare) and any(map(fun, [n.left, *n.comparators])) and not all(isinstance(x, ast.Constant) and x.value is None for x in n.comparators) or isinstance(n, ast.Attribute) and n.attr in ("remove", "index", "count", "discard", "add") and fun(n.value) or isinstance(n, (ast.Dict, ast.Set, ast.Call, ast.Subscript, ast.Name)) and fun(n) and any(k in ("set", "dict") and any(y is not None and "func" in y.kinds for y in ([n.ty.p(k).k] if k == "dict" else [n.ty.p(k).e])) for k in n.ty.kinds) for n in ast.walk(self.module))
        if not self.asks_same:
            return code
        import zlib
        held = [f"&{v.c}" for v in self.held(e, f)]
        same = getattr(f.node, "called", None) or getattr(f.node, "same", None)
        if getattr(f.node, "bound", None):
            same = "." + f.node.bound
            held = [f"same_ptr({v.c})" for v in self.held(e, f)]
        elif isinstance(e, ast.Lambda):
            if same is None:
                return code
            at = getattr(e.body, "func", None)
            if isinstance(at, ast.Attribute) and isinstance(at.value, ast.Name) and at.value.id not in [a.arg for a in e.args.args] and (v := self.var_of(at.value)) and not getattr(v, "module", None) and not getattr(v, "cls", None):
                held, same = [f"same_ptr({self.g(at.value) if hasattr(at.value, 'cg') else v.c})"], "." + at.attr  # a method of this object
        return f"ident<{ctype(t)}>(fn_id({zlib.crc32((same or f.c).encode())}, {{{', '.join(held)}}}), {code})"

    def join_function(self, p, f, ret):
        """The function type p may hold f."""
        low, n, rest, optional = shape(f)
        if low != n or rest:
            loose(p)
            for d, v in zip(optional, f.params[low:]):
                if not self.fixed(d):
                    raise Again(d, "a computed default")
                flow(self.ev(d), v.t)
        if p.ret is None:
            p.ret = T()
        ps = f.params[:n + bool(rest)]
        if not p.any and not p.params and not p.fs:
            p.params = [v.t for v in ps]
        if not p.any and len(p.params) != len(ps):
            loose(p)
        for a, v in zip(p.params, ps):
            merge(a, v.t)
        if p.any:
            flow(ret or T(), p.ret)
        elif ret is not None:
            merge(p.ret, ret)
        if f not in p.fs:
            p.fs.add(f)
            ty.bump()

    def loose_code(self, e, f, box, get, call, p):
        """A function that takes its arguments as a list."""
        low, n, rest, optional = shape(f)
        own = getattr(f.node, "called", None)
        names = [v.name.removesuffix("_") if own else v.name for v in f.params[:low]]
        args = []
        for i, v in enumerate(f.params[:n]):
            t = ctype(v.t)
            if (no := rules_out(f, i, p.e) - v.t.kinds) and len(p.e.kinds) > 1:
                args.append(f"if (args.size() > {i}) not_meant<{', '.join(ctype(p.e.view({k})) for k in sorted(no))}>(args[{i}], {f.node.lineno});")
            args.append(f"{t} a{i} = co<{t}>(args[{i}]);" if i < low else f"{t} a{i} = args.size() > {i} ? co<{t}>(args[{i}]) : {self.gs(optional[i - low], v.t)};")
        if rest:
            t = f.params[n].t
            el = ctype(e.rest_type.p("tuple").e)
            no = rules_out(f, n, p.e) - e.rest_type.p("tuple").e.kinds if len(p.e.kinds) > 1 else ()
            check = f"not_meant<{', '.join(ctype(p.e.view({k})) for k in sorted(no))}>(args[i], {f.node.lineno}); " if no else ""
            args.append(f"auto r{n} = mk<List<{el}>>(); for (size_t i = {n}; i < args.size(); ++i) {{ {check}r{n}->v.push_back(co<{el}>(args[i])); }} {ctype(t)} a{n} = co<{ctype(t)}>(Vt<{el}>{{r{n}}});")
        args = " ".join(args)
        if hasattr(f.node, "wraps") and (low or not rest):  # the message of the error has the name of another function
            get += f'if (args.size() < {low}{"" if rest else f" || args.size() > {n}"}) stop("a wrong number of arguments here is not supported by the experiment", L); '
        held = f'if (args.size() > {n}) stop("giving a value for this default of a lambda is not supported by the experiment", L); ' if getattr(f.node, "held", False) and not rest else ""
        missing = "std::initializer_list<const char*>{" + ", ".join(cstr(x) for x in names) + "}"
        return f"{box}(const Vec<{ctype(p.e)}>& args, int L) -> {ctype(p.ret)} {{ {get}{held}if (args.size() < {low}{'' if rest else f' || args.size() > {n}'}) arity_fail({cstr(own or ('<lambda>' if isinstance(f.node, ast.Lambda) else self.shown_name(f.name)))}, {missing}, {n}, {int(own is not None and not getattr(f.node, "unbound", False))}, args.size(), L); {args} return co<{ctype(p.ret)}>({call}); }}"

    def uses_of(self, g, value=False, mark=True):
        """Calling g from here reads and writes the outer names that g uses. A function value holds its own locals."""
        if not value and mark:
            for x in self.asked_for:
                x.__dict__.setdefault("entered", set()).add(g)
        for f in [self.f, *self.lamstack()]:
            f.calls.add(g)
            if not value:
                f.direct.add(g)
            for v in g.uses:
                if v.owner is not f and not (value and v.owner is not self.main):
                    f.uses.add(v)
            for v in g.assigns:
                if v.owner is not f:
                    f.assigns.add(v)
            f.effects |= g.effects

    def caps(self, f):
        return [v.c for v in sorted(f.uses, key=lambda v: v.id) if v.owner is not self.main and v.owner is not f and not hasattr(v, "fun") and v.captured]

    def binds(self, f):
        """What a generator of f needs from functions that may have returned: it shares their variables, but not all can be."""
        if not getattr(f, "gen", False):
            return self.caps(f)
        shared = [v for v in f.uses if v.owner is not self.main and v.owner is not f and not hasattr(v, "fun") and v.captured]
        if self.final:
            f.relied = True
        return [v for v in shared if v.flag or getattr(v, "borrowed", False) and "iter" in v.t.kinds]

    def effects(self, f):
        for v in f.assigns:
            self.st.kill_var(v)
            self.st.kinds.pop(v, None)
        for p, mode in f.effects:
            self.st.kill_p(p.find(), mode)

    def e_NamedExpr(self, e):
        t = self.ev(e.value)
        v = e.target.d.find().var
        if self.lazy(e.value):
            raise Refused(e.lineno, "assigning an iterator with := is not supported yet")
        self.set_var(v, t, e.value)
        e.target.ty = t
        f = f"{v.c}_set = true, " if v.flag else ""
        e.cg = lambda: f"({f}{v.c} = {self.gs(e.value, v.t)}, co<{ctype(t)}>({v.c}))"
        return t

    def truth(self, e):
        c = self.g(e)
        return c if e.ty.kinds == {"bool"} and not isinstance(e, ast.Name) else f"truth({c})"

    def e_BoolOp(self, e):
        # In a condition only the truth value matters; elsewhere the operand itself is the result.
        is_and = isinstance(e.op, ast.And)
        res = self.result(e)
        outs, st = [], self.st
        n = len(e.values)
        for i, x in enumerate(e.values):
            try:
                t = self.ev(x, st)
            except Dead as d:
                if i == 0:
                    raise
                self.dead_part(e, x, d)
                x.ty, x.nar, x.cg = res, None, lambda x=x, own=getattr(x, "cg", None): self.dead_code(x, ctype(res), own)
                break
            if self.lazy(x):
                raise Refused(x.lineno, "an iterator cannot be used in and/or")
            if i == n - 1:
                flow(t, res)
                outs.append(st)
                break
            yes, no = self.cond(x, st)
            if isinstance(x, ast.BoolOp):
                self.ev(x, st)  # As a condition it only gave a truth value.
            stay, go = (no, yes) if is_and else (yes, no)
            if stay is not None:
                k = t.kinds
                v = self.var_of(x)
                if v and v in stay.kinds:
                    k = k & stay.kinds[v]
                elif not is_and:
                    k = k - {"none"}
                flow(t.view(k), res)
                outs.append(stay)
            if go is None:
                break
            st = go
        used = i + 1
        cur = None
        for s in outs:
            cur = join(cur, s)
        self.st.become(cur if cur is not None else st)

        def cg():
            ct = ctype(res)
            if res.kinds == {"bool"}:
                return "(" + (" && " if is_and else " || ").join(self.truth(x) for x in e.values[:used]) + ")"
            out = self.gs(e.values[used - 1], res)
            for x in reversed(e.values[:used - 1]):
                self.n += 1
                q = f"b{self.n}"
                a, b = (out, f"co<{ct}>({q})") if is_and else (f"co<{ct}>({q})", out)
                out = f"({{ auto {q} = {self.g(x)}; truth({q}) ? {a} : {b}; }})"
            return out
        e.cg = cg
        return res

    def dead_part(self, e, x, d):
        """Part of an expression that would always fail. Reaching it must be ruled out."""
        self.stops(x, d)
        self.ob(x, "dead", False, "RuntimeError", f"{ast.unparse(x)} is never evaluated" + (f": {d}" if str(d) else ""))

    @staticmethod
    def stops(x, d):
        """Remember whether x fails by itself, as a call of a function that always raises does."""
        x.runs = (isinstance(x, (ast.Call, ast.Subscript)) or hasattr(x, "declined")) and d is not None and getattr(d, "node", None) is x and hasattr(x, "cg")

    def dead_code(self, x, t="None", own=None):
        """C++ of type t for a part that never gives a value."""
        return f"({{ {(own or x.cg)()}; dead<{t}>({x.lineno}); }})" if getattr(x, "runs", False) else f"dead<{t}>({x.lineno})"

    def e_IfExp(self, e):
        yes, no = self.cond(e.test, self.st)
        res, outs, alive = self.result(e), [], []
        for x, s in ((e.body, yes), (e.orelse, no)):
            x.live = False
            if s is None:
                continue
            try:
                t = self.ev(x, s)
            except Dead as d:
                self.dead_part(e, x, d)
                continue
            x.live = True
            flow(t, res)
            outs.append(s)
        if not outs:
            raise Dead
        if any(x.live and self.lazy(x) for x in (e.body, e.orelse)) and res.kinds != {"iter"}:
            raise Again(e, "a conditional iterator")
        self.st.become(join(*outs) if len(outs) == 2 else outs[0])

        def cg():
            a, b = (self.gs(x, res) if x.live else self.dead_code(x, ctype(res)) for x in (e.body, e.orelse))
            return f"({self.truth(e.test)} ? {a} : {b})"
        e.cg = cg
        return res

    def e_UnaryOp(self, e):
        if isinstance(e.op, ast.Not):
            yes, no = self.cond(e.operand, self.st)
            s = join(yes, no)
            if s:
                self.st.become(s)
            e.cg = lambda: f"(!{self.truth(e.operand)})"
            return T("bool")
        t = self.ev(e.operand)
        if t.kinds == {"delta"} and isinstance(e.op, ast.USub):
            e.cg = lambda: f"neg({self.g(e.operand)})"
            return T("delta")
        if not (isinstance(e.op, ast.Invert) and self.flagged(t)):
            self.plain_member(e.operand, t)
        r = self.dunder(e, e.operand, t, {"USub": "__neg__", "UAdd": "__pos__", "Invert": "__invert__"}[type(e.op).__name__], [])
        if isinstance(e.op, ast.UAdd) and "dict" in t.kinds and t.kinds <= {"dict", "none"}:
            raise Again(e, "the positive counts")
        if isinstance(e.op, ast.USub) and "dict" in t.kinds and t.kinds <= {"dict", "none"} and "counter" in t.p("dict").modes:
            raise Again(e, "the negative counts")
        if r is not None:
            return r
        t = self.only(e.operand, t, NUM if not isinstance(e.op, ast.Invert) else {"int", "bool"}, {"USub": "-", "UAdd": "+", "Invert": "~"}[type(e.op).__name__])
        c = const_int(e)
        if c is not None:
            e.cg = lambda: f"Int({c}L)" if abs(c) < 1 << 62 else f"neg({self.g(e.operand)})"
            return T("int")
        if isinstance(e.op, ast.Invert):
            e.cg = lambda: f"inv(num({self.g(e.operand)}))"
            return T("int")
        r = T(*((EXACT | {"float"}) & t.kinds), *({"int"} if t.kinds & {"int", "bool"} else ()))
        fn = "neg" if isinstance(e.op, ast.USub) else "pos_" if "dec" in t.kinds else ""
        e.cg = lambda: f"una<{ctype(r)}>({self.g(e.operand)}, [](auto x) {{ return {fn}(num(x)); }})" if len(t.kinds) > 1 else f"{fn}(num({self.g(e.operand)}))"
        return r

    def e_Yield(self, e):
        if not getattr(e, "stmt", False):
            raise Refused(e.lineno, "using the value of yield is not supported yet")
        p = self.f.ret.p("iter")
        t = self.ev(e.value) if e.value is not None else T("none")
        if e.value is not None and self.lazy(e.value) or "iter" in t.kinds:
            if not any(h[0] == "send() on any generator" for h in getattr(self.module, "hints", ())):
                raise Again(e, "send() on any generator")
            raise Refused(e.lineno, "yielding an iterator is not supported yet")
        flow(t, p.e)
        # Other code runs before the generator continues.
        info = self.terms.info
        self.st._drop(lambda t: info[t][1] or info[t][2] or any(v.captured for v in info[t][0]))
        for v in [v for v in self.st.kinds if v.captured]:
            del self.st.kinds[v]
        e.cg = lambda: f"{{ {ctype(p.e)} y = {self.gs(e.value, p.e) if e.value is not None else f'co<{ctype(p.e)}>(None())'}; {'Watch w; ' if getattr(e, 'watched', False) else ''}co_yield std::move(y);{' w.on = false;' if getattr(e, 'watched', False) else ''} }}"
        return T("none")

    CATS = {"add": [NUM, {"str"}, {"list"}, {"tuple"}], "sub": [NUM, {"set"}], "mul": [NUM], "bit": [{"int", "bool"}, {"set"}, {"dict"}], "num": [NUM]}

    def e_BinOp(self, e):
        t = self.binary(e)
        op, inner, x, y = type(e.op).__name__, e.cg, e.left, e.right
        if op == "Mod" and isinstance(x, ast.Constant) or not any(getattr(z, "nar", None) is not None and not getattr(z, "empty_ok", False) for z in (x, y)):
            return t

        def cg():
            # Both sides are computed before their types are checked, and the message names both types.
            p, q, tests = f"l{id(e) % 9999991}", f"r{id(e) % 9999991}", []
            keep, code = (x.cg, y.cg), ""
            for z, n in ((x, p), (y, q)):
                code += f"{'auto&&' if isinstance(z, ast.Name) and not self.impure(y) else 'auto'} {n} = {z.cg()}; "
                if getattr(z, "nar", None) is not None and not getattr(z, "empty_ok", False):
                    tests.append(f"!fits<{ctype(z.nar)}>({n})")
            x.cg, y.cg = (lambda: p), (lambda: q)
            try:
                rest = inner()
            finally:
                x.cg, y.cg = keep
            return f"({{ {code}if (UNLIKELY({' || '.join(tests)})) bad_op(\"{getattr(e, 'sign', SIGN[op])}\", {p}, {q}, {e.lineno}); {rest}; }})"
        e.cg = cg
        return t

    def binary(self, e):
        op = type(e.op).__name__
        a = self.ev(e.left)
        c = const_int(e)
        if op == "Mod" and isinstance(e.left, ast.Constant) and isinstance(e.left.value, str):
            return self.percent(e)
        b = self.ev(e.right)
        if c is not None:
            e.cg = lambda: f"Int({c}L)" if abs(c) < 1 << 62 else f"norm(mpz_class(\"{c}\"))"
            return T("int")
        if op == "Mod" and a.kinds == {"str"} and b.kinds and not any(k.startswith("obj:") and "astuple_" in b.p(k).cls.methods for k in b.kinds):
            # The text is only known at run time, and so is what it needs.
            self.ob(e, "format", False, "TypeError", f"{ast.unparse(e.left)[:60]} fits its values")
            e.cg = lambda: self.seq([e.left, e.right], [self.g(e.left), self.g(e.right)], lambda p, q: f"percent_({p}, {q}, {e.lineno})")
            return T("str")
        if any(k.startswith("obj:") for k in a.kinds | b.kinds):
            if op not in ("BitAnd", "BitOr", "BitXor") or not self.flagged(a, b):
                self.plain_member(e.left, a), self.plain_member(e.right, b)
            n = {"Add": "add", "Sub": "sub", "Mult": "mul", "Div": "truediv", "FloorDiv": "floordiv", "Mod": "mod", "Pow": "pow", "MatMult": "matmul", "BitAnd": "and", "BitOr": "or", "BitXor": "xor", "LShift": "lshift", "RShift": "rshift"}[op]
            if self.taken(e, [e.left, e.right], lambda p, q: ast.BinOp(p, e.op, q)):
                return e.taken.ty
            try:
                t = self.dunder(e, e.left, a, f"__{n}__", [e.right])
            except Dead:
                if not self.may_decline(a, f"__{n}__"):
                    raise
                t = T()  # it never gives a value for these types, but the other side may
            sign = getattr(e, "sign", SIGN[op])
            bad = lambda: f"bad_op(\"{sign}\", {self.g(e.left)}, {self.g(e.right)}, {e.lineno})"
            if t is not None and self.may_decline(a, f"__{n}__"):
                if len(b.kinds) > 1 and any(k.startswith("obj:") and f"__r{n}__" in b.p(k).cls.methods for k in b.kinds):
                    return self.whole(e, e.right, b, f"__r{n}__")
                return self.other_side(e, t, e.dun, lambda: self.dunder(e, e.right, b, f"__r{n}__", [e.left], "back"), bad)
            if t is None:
                t = self.dunder(e, e.right, b, f"__r{n}__", [e.left])
                if t is not None and self.may_decline(b, f"__r{n}__"):
                    return self.other_side(e, t, e.dun, lambda: None, bad)
            if t is not None:
                return t
            # Without a method of its own, a named tuple that is kept as an object works like a plain tuple.
            whole = lambda t: len(t.kinds) == 1 and next(iter(t.kinds)).startswith("obj:") and "astuple_" in t.p(next(iter(t.kinds))).cls.methods
            if op in ("Add", "Mult") and (whole(a) or whole(b)):
                if not hasattr(e, "untupled"):
                    turn = lambda x, t: ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(x, "astuple_", ast.Load()), e), [], []), e) if whole(t) else x
                    e.untupled = ast.copy_location(ast.BinOp(turn(e.left, a), e.op, turn(e.right, b)), e)
                r = self.given({id(x): x.ty for x in (e.left, e.right) if id(x) not in self.known}, lambda: self.ev(e.untupled))
                e.cg = lambda: self.g(e.untupled)
                return r
        if self.several(op, a.kinds - {"none"}, b.kinds - {"none"}):
            return self.pairs(e, op, a, b)
        if op == "Mult" and ("list" in a.kinds or "str" in a.kinds or "list" in b.kinds or "str" in b.kinds or "tuple" in a.kinds | b.kinds):
            return self.repeat(e, a, b)
        if (a.kinds | b.kinds) & TIMES and not (a.kinds & TIMES and b.kinds & TIMES) and op in ("Add", "Sub") and a.kinds & {"int", "bool", "float"} and b.kinds & {"int", "bool", "float"}:
            # Only numbers can go with the other side.
            a, b = self.only(e.left, a, a.kinds - TIMES, "this operation"), self.only(e.right, b, b.kinds - TIMES, "this operation")
        if (a.kinds | b.kinds) & TIMES and op in ("Mod", "Div", "FloorDiv", "Mult", "Pow") and a.kinds & {"int", "float"} and b.kinds & {"int", "float"} and not (a.kinds | b.kinds) & {"delta"}:
            a, b = self.only(e.left, a, a.kinds - TIMES, "this operation"), self.only(e.right, b, b.kinds - TIMES, "this operation")
        if (a.kinds | b.kinds) & TIMES:
            return self.time_op(e, op, a, b)
        if self.counters(a, b) and op in ("Add", "Sub"):
            unify(a.p("dict"), b.p("dict"))
            e.cg = lambda: self.seq([e.left, e.right], [self.g(e.left), self.g(e.right)], lambda x, y: f"c_op<{COUNTER_OPS[op]}>({x}, {y})")
            return a
        cats = {"Add": "add", "Sub": "sub", "BitAnd": "bit", "BitOr": "bit", "BitXor": "bit"}.get(op, "num")
        a, b = self.asset(e.left, a), self.asset(e.right, b)
        both = [c for c in self.CATS[cats] if a.kinds & c and b.kinds & c]
        if not both:
            raise self.mix(e, f"{ast.unparse(e)} mixes {'/'.join(sorted(a.kinds))} and {'/'.join(sorted(b.kinds))}")
        if len(both) > 1:
            return self.mixed(e, op, a, b)
        a, b = self.only(e.left, a, both[0], "this operation"), self.only(e.right, b, both[0], "this operation")
        L = e.lineno
        two = lambda fmt: self.seq([e.left, e.right], [self.setcode(e.left), self.setcode(e.right)], fmt)
        if both[0] is NUM or both[0] == {"int", "bool"}:
            return self.arith(e, op, a, b, two)
        if both[0] == {"str"}:
            parts = []

            def chain(x):
                if isinstance(x, ast.BinOp) and isinstance(x.op, ast.Add) and x.ty.kinds == {"str"} and getattr(x, "nar", None) is None:
                    chain(x.left), chain(x.right)
                else:
                    parts.append(x)
            e.ty = T("str")
            chain(e)
            if len(parts) > 2:
                e.cg = lambda: self.seq(parts, [self.g(x) for x in parts], lambda *q: f"concat({', '.join(q)})")
            else:
                e.cg = lambda: two(lambda x, y: f"cat({x}, {y})")
            return T("str")
        if both[0] == {"list"}:
            p, q = a.p("list"), b.p("list")
            t, r = self.fresh(e, "list")
            r = collapse(r)
            p, q = collapse(p), collapse(q)
            merge(p.e, q.e), merge(r.e, q.e)
            size = None if r.varies or p.n is None or q.n is None else p.n + q.n
            if r.n != size:
                r.varies |= r.n is not None
                r.n = None if r.varies else size
                ty.bump()
            e.cg = lambda: two(lambda x, y: f"cat({x}, {y})")
            return t
        if both[0] == {"tuple"}:
            p, q = a.p("tuple"), b.p("tuple")
            t, r = self.fresh(e, "tuple")
            if p.items is not None and q.items is not None and (r.items is not None or not r.e.kinds):
                if r.items is None:
                    r.items = [T() for _ in p.items + q.items]
                    ty.bump()
                for x, y in zip(p.items + q.items, r.items):
                    flow(x, y)
                e.cg = lambda: two(lambda x, y: f"co<{ctype(t)}>(std::tuple_cat({x}, {y}))")
            else:
                r = collapse(r)
                for x in (p.items or [p.e]) + (q.items or [q.e]):
                    flow(x, r.e)
                e.cg = lambda: two(lambda x, y: f"cat(co<{ctype(t)}>({x}), co<{ctype(t)}>({y}))")
            return t
        if both[0] == {"set"}:
            align(a, b)
            t, r = self.fresh(e, "set")
            merge(r.e, a.p("set").e)
            fn = {"Sub": "s_sub", "BitAnd": "s_and", "BitOr": "s_or", "BitXor": "s_xor"}[op]
            e.cg = lambda: two(lambda x, y: f"{fn}({x}, {y})")
            return t
        if self.counters(a, b) and op in COUNTER_OPS:
            unify(a.p("dict"), b.p("dict"))
            e.cg = lambda: two(lambda x, y: f"c_op<{COUNTER_OPS[op]}>({x}, {y})")
            return a
        if op != "BitOr":
            raise Refused(L, "this dict operation is not supported yet")
        unify(a.p("dict"), b.p("dict"))
        e.cg = lambda: two(lambda x, y: f"({{ auto r = m_copy({x}, 0); d_update(r, {y}, {L}); r; }})")
        return a

    def counters(self, a, b):
        return all(t.kinds == {"dict"} and "counter" in t.p("dict").modes for t in (a, b))

    def time_op(self, e, op, a, b):
        nums = {"int", "float"} if op in ("Mult", "Div") else {"int"}
        a, b = self.only(e.left, a, TIMES | nums, "this operation"), self.only(e.right, b, TIMES | nums, "this operation")
        d = "delta"
        table = {"Add": {(d, d): d, ("date", d): "date", ("dtm", d): "dtm", (d, "date"): "date", (d, "dtm"): "dtm"}, "Sub": {(d, d): d, ("date", d): "date", ("dtm", d): "dtm", ("date", "date"): d, ("dtm", "dtm"): d},
             "Mult": {(d, "int"): d, ("int", d): d, (d, "float"): d, ("float", d): d}, "FloorDiv": {(d, "int"): d, (d, d): "int"}, "Mod": {(d, d): d}, "Div": {(d, "int"): d, (d, "float"): d, (d, d): "float"}}.get(op, {})
        if len(a.kinds) > 1 or len(b.kinds) > 1:
            fit = [(x, y) for x, y in table if x in a.kinds and y in b.kinds]
            if len(fit) > 1:
                return self.pairs(e, op, a, b)
            if fit:
                a, b = self.only(e.left, a, {fit[0][0]}, "this operation"), self.only(e.right, b, {fit[0][1]}, "this operation")
        x, y = min(a.kinds), min(b.kinds)
        r = table.get((x, y))
        if r is None:
            raise self.mix(e, f"{ast.unparse(e)} mixes {x} and {y}")
        if "float" in (x, y):
            self.ob(e, "finite", False, "ValueError", f"{ast.unparse(e)} is a time that exists")
        if op in ("Div", "FloorDiv", "Mod"):
            self.ob(e, "zero", y == "int" and self.rng(e.right)[0] > 0, "ZeroDivisionError", f"{ast.unparse(e.right)} is not zero")
        elif (x, y) == ("dtm", "dtm"):
            if getattr(self.module, "aware", False):
                self.ob(e, "zones", False, "TypeError", f"both or neither of {ast.unparse(e.left)} and {ast.unparse(e.right)} have a time zone")
        elif (x, y) != ("date", "date"):
            self.ob(e, "range", False, "OverflowError", f"{ast.unparse(e)} is in the calendar")
        fn = {"Add": "add", "Sub": "sub", "Mult": "mul", "FloorDiv": "fdiv", "Mod": "mod", "Div": "div"}[op]
        e.cg = lambda: self.seq([e.left, e.right], [self.g(e.left), self.g(e.right)], lambda p, q: f"t_{fn}({p}, {q}, {e.lineno})")
        return T(r)

    def several(self, op, a, b):
        """Whether the operands' types leave open which operation this is."""
        if len(a) == len(b) == 1 or not a or not b or a | b <= {"int", "bool", "float", "dec", "frac"} or a | b <= {"int", "bool", "str"} and op in ("Add", "Mult"):
            return False
        if op == "Mult":
            seq = {"str", "list", "tuple"}
            return not (len(a) == 1 and a <= seq and b <= {"int", "bool"} or len(b) == 1 and b <= seq and a <= {"int", "bool"})
        return len(a) > 1 and len(b) > 1 or not (a | b) & TIMES

    def pairs(self, e, op, a, b):
        """One case for each pair of operand types."""
        if not hasattr(e, "pair"):
            e.pair = {}
        st, out, res = self.st, None, self.result(e)
        self.ob(e, "mixed", False, "TypeError", f"the operands of {ast.unparse(e)} fit together")
        for x in sorted(a.kinds):
            for y in sorted(b.kinds):
                if (x, y) not in e.pair:
                    p, q = (ast.copy_location(Slot(f"{n}{id(e) % 9999991}", ast.Load()), e) for n in "pq")
                    e.pair[x, y] = p, q, ast.copy_location(ast.BinOp(p, e.op, q), e)
                p, q, node = e.pair[x, y]
                p.fixed, q.fixed = a.view({x}), b.view({y})
                self.st = st.copy()
                node.dead = False
                try:
                    if (x == "none") or y == "none":
                        raise Dead
                    flow(self.ev_open(node), res)
                    out = join(out, self.st)
                except Dead:
                    node.dead = True
        self.st = st
        if out is None:
            raise self.mix(e, f"{ast.unparse(e)} mixes {'/'.join(sorted(a.kinds))} and {'/'.join(sorted(b.kinds))}")
        st.become(out)
        sign = getattr(e, "sign", SIGN.get(op, op))

        def cg():
            r, live = ctype(res), [c for c in (e.pair[x, y] for x in sorted(a.kinds) for y in sorted(b.kinds)) if not c[2].dead]
            p, q = live[0][0].id, live[0][1].id
            for x, y, _ in live:
                x.id, y.id = p, q
            arms = [f"if constexpr (std::is_same_v<D<decltype({p})>, {ctype(x.fixed)}> && std::is_same_v<D<decltype({q})>, {ctype(y.fixed)}>) return {self.gs(node, res)};" for x, y, node in live]
            get = lambda c, t: f"as_un({c})"
            return self.seq([e.left, e.right], [self.g(e.left), self.g(e.right)], lambda c, d: f"std::visit([&](auto&& {p}, auto&& {q}) -> {r} {{ {' else '.join(arms)} else bad_op(\"{sign}\", {p}, {q}, {e.lineno}); }}, as_un({c}), as_un({d}))")
        e.cg = cg
        return res

    def mixed(self, e, op, a, b):
        """Text or numbers, decided when the program runs."""
        if op not in ("Add", "Mult") or not a.kinds | b.kinds <= {"int", "bool", "str", "none"}:
            raise Refused(e.lineno, f"{ast.unparse(e)} mixes too many types for this experiment")
        self.ob(e, "mixed", False, "TypeError", f"the operands of {ast.unparse(e)} fit together")
        r = T("int", "str")
        fn = "dyn_add" if op == "Add" else "dyn_mul"
        e.cg = lambda: self.seq([e.left, e.right], [self.g(e.left), self.g(e.right)], lambda x, y: f"{fn}<{ctype(r)}>({x}, {y}, {e.lineno})")
        return r

    def arith(self, e, op, a, b, two, flt=None):
        """Numeric operator on a and b; two combines the operand code."""
        L = e.lineno
        fl = "float" in a.kinds or "float" in b.kinds
        kinds = set()
        for x in a.kinds:
            for y in b.kinds:
                ex = EXACT & {x, y}
                if op != "Pow" and ("dec" in (x, y) and "float" in (x, y) or len(ex) > 1):
                    # These never go together.
                    if len(a.kinds) > 1 or len(b.kinds) > 1:
                        return self.pairs(e, op, a, b)
                    raise self.mix(e, f"{ast.unparse(e)} mixes {x} and {y}")
                if ex and ("float" in (x, y) and "dec" in (x, y) or len(ex) > 1 or op == "Pow" and y not in ("int", "bool")):
                    raise Refused(L, f"{ast.unparse(e)} mixes {x} and {y}" if op != "Pow" else "powers of decimals and fractions are not supported yet")
                if {x, y} == {"frac", "float"}:
                    kinds.add("float")
                    continue
                kinds.add(("int" if op == "FloorDiv" and ex == {"frac"} else next(iter(ex))) if ex else "float" if op == "Div" or "float" in (x, y) else "int")
        if op in ("BitAnd", "BitOr", "BitXor") and a.kinds == b.kinds == {"bool"}:
            c = {"BitAnd": "&", "BitOr": "|", "BitXor": "^"}[op]
            e.cg = lambda: two(lambda x, y: f"(bool)((int)(bool){x} {c} (int)(bool){y})")
            return T("bool")
        r = T(*kinds)
        div = op in ("Div", "FloorDiv", "Mod")
        if div:
            lo, hi = self.rng(e.right if isinstance(e, ast.BinOp) else e.value)
            d = e.right if isinstance(e, ast.BinOp) else e.value
            t = self.term(d)
            self.ob(e, "zero", not fl and (lo > 0 or hi < 0 or (t and ("ne0", t) in self.st.f)), "InvalidOperation" if "dec" in a.kinds | b.kinds else "ZeroDivisionError", f"{ast.unparse(d)} is not zero")
        if op in ("Pow", "LShift", "RShift"):
            d = e.right if isinstance(e, ast.BinOp) else e.value
            if op == "Pow" and not fl and not EXACT & a.kinds and isinstance(d, ast.UnaryOp) and isinstance(d.op, ast.USub) and isinstance(d.operand, ast.Constant):
                raise Again(e, "a negative power")
            if op == "Pow" and EXACT & a.kinds:
                self.ob(e, "zero", False, "InvalidOperation" if "dec" in a.kinds else "ZeroDivisionError", f"{ast.unparse(d)} is not negative")
            elif op == "Pow" and kinds == {"int"} and len(a.kinds) == len(b.kinds) == 1 and first_sign(d) and self.rng(d)[0] < 0:
                # 10 ** -n is a float when n is above zero.
                r = T("int", "float")
                e.cg = lambda: two(lambda x, y: f"ipow_any<{ctype(r)}>(num({x}), num({y}), {L})")
                return r
            elif op == "Pow" and not fl and self.rng(d)[0] < 0:
                self.ob(e, "pow", False, "ValueError", f"{ast.unparse(d)} is not negative")
            elif op != "Pow":
                self.ob(e, "shift", self.rng(d)[0] >= 0, "ValueError", f"{ast.unparse(d)} is not negative")
        simple = {"Add": "add", "Sub": "sub", "Mult": "mul", "BitAnd": "band", "BitOr": "bor", "BitXor": "bxor"}
        n = lambda t, c: c if t.kinds == {"int"} else f"num({c})"
        if kinds == {"int"} and len(a.kinds) == len(b.kinds) == 1 and not EXACT & a.kinds | EXACT & b.kinds:
            if op in simple:
                e.cg = lambda: two(lambda x, y: f"{simple[op]}({n(a, x)}, {n(b, y)})")
            elif op in ("FloorDiv", "Mod"):
                e.cg = lambda: two(lambda x, y: f"{'floordiv' if op == 'FloorDiv' else 'mod'}<{self.ok(e, 'zero')}>({n(a, x)}, {n(b, y)}, {L})")
            else:
                fn = {"Pow": "ipow", "LShift": "shl", "RShift": "shr"}[op]
                e.cg = lambda: two(lambda x, y: f"{fn}({n(a, x)}, {n(b, y)}, {L})")
            return r
        if op in ("BitAnd", "BitOr", "BitXor", "LShift", "RShift"):
            raise Refused(L, "bit operations on mixed types are not supported yet")
        fn = {"Add": "o_add", "Sub": "o_sub", "Mult": "o_mul", "FloorDiv": "o_fdiv", "Mod": "o_mod", "Div": "o_div", "Pow": "o_pow"}[op]
        if len(a.kinds) == len(b.kinds) == 1:
            e.cg = lambda: two(lambda x, y: f"{fn}({x}, {y}, {L})")
        else:
            e.cg = lambda: two(lambda x, y: f"bin<{ctype(r)}>({x}, {y}, [&](auto p, auto q) {{ return {fn}(p, q, {L}); }})")
        return r

    def repeat(self, e, a, b):
        text = lambda p, q: p.kinds & {"list", "str", "tuple"} and q.kinds & {"int", "bool"}
        if not (a.kinds & NUM and b.kinds & NUM or text(a, b) or text(b, a)):
            raise self.mix(e, f"{ast.unparse(e)} mixes {'/'.join(sorted(a.kinds))} and {'/'.join(sorted(b.kinds))}")
        s, k, x, y = (e.left, e.right, a, b) if a.kinds & {"list", "str", "tuple"} else (e.right, e.left, b, a)
        if a.kinds | b.kinds <= NUM | {"str", "none"} and a.kinds & NUM and b.kinds & NUM:
            return self.mixed(e, "Mult", a, b)
        if len(x.kinds & {"list", "str", "tuple"}) != 1 or x.kinds & NUM:
            raise Refused(e.lineno, "repeating a value of several types is not supported yet")
        x = self.only(s, x, {"list", "str", "tuple"}, "repetition")
        self.only(k, y, {"int", "bool"}, "repetition")
        two = lambda f: self.seq([s, k], [self.g(s), self.g(k)], f)
        if x.kinds == {"str"}:
            e.cg = lambda: two(lambda p, q: f"rep({p}, num({q}), {e.lineno})")
            return T("str")
        if x.kinds == {"tuple"}:
            t, r = self.fresh(e, "tuple")
            p = x.p("tuple")
            for i in p.items or [p.e]:
                flow(i, r.e)
            e.cg = lambda: two(lambda p, q: f"{ctype(t)}{{rep(co<{ctype(t)}>({p}).r, num({q}), {e.lineno})}}")
            return t
        p = collapse(x.p("list"))
        t, r = self.fresh(e, "list")
        r = collapse(r)
        merge(r.e, p.e)
        c = const_int(k)
        n = p.n * c if p.n is not None and c is not None and c >= 0 else None
        if not hasattr(e, "sized"):
            e.sized = True
            r.n = None if r.varies else n
            ty.bump()
        elif n is None and r.n is not None:
            r.n = None
            ty.bump()
        e.cg = lambda: two(lambda p, q: f"rep({p}, num({q}), {e.lineno})")
        return t

    def percent(self, e):
        """'%s %d' % values becomes a formatted string."""
        import re
        text, parts, at = e.left.value, [], 0
        args = e.right.elts if isinstance(e.right, ast.Tuple) else [e.right]
        for x in args:
            self.ev(x)
        if args[0:1] == [e.right] and e.right.ty.kinds == {"tuple"} and (items := e.right.ty.p("tuple").items) and len(items) == len(re.findall(r"%[^%]", text.replace("%%", ""))):
            raise Again(e, f"a tuple for %:{len(items)}")
        if args[0:1] == [e.right] and "tuple" in e.right.ty.kinds and len(e.right.ty.kinds) > 1:
            # A tuple would supply several values.
            items = e.right.ty.p("tuple").items
            if items is not None and len(items) == len(re.findall(r"%[^%]", text.replace("%%", ""))):
                raise Again(e, f"a tuple for %:{len(items)}")
            self.only(e.right, e.right.ty, e.right.ty.kinds - {"tuple"}, "% values")
            if items is None or len(items) < 2:
                e.right.nar_exc, e.right.nar_msg = "-1", "% formatting with a tuple of one value is not supported here by the experiment"
        i = 0
        for m in re.finditer(r"%([-+ 0#]*)(\d*)(?:\.(\d+))?([sdrifxXoegc%])", text):
            if "%" in text[at:m.start()]:
                raise Refused(e.lineno, "this % format is not supported yet")
            parts.append(text[at:m.start()])
            at = m.end()
            flags, width, prec, k = m.groups()
            if k == "%":
                parts.append("%")
                continue
            if i >= len(args):
                raise Refused(e.lineno, "not enough values for this % format")
            x = args[i]
            i += 1
            if k == "c" and x.ty.kinds == {"str"}:
                self.ob(e, "one", isinstance(x, ast.Constant) and len(x.value) == 1, "TypeError", f"{ast.unparse(x)} is one character")
                k = "s"
            if k in "di" and not x.ty.kinds <= NUM or k in "xXofegc" and not x.ty.kinds <= NUM:
                self.only(x, x.ty, NUM, "% " + (k if k in "dixXoc" else "f"))
            if k in "di" and "float" in x.ty.kinds:
                from calls import Native
                e.whole = getattr(e, "whole", {})
                if i not in e.whole:
                    e.whole[i] = ast.copy_location(ast.Call(ast.copy_location(Native("int", ast.Load()), e), [x], []), e)
                known = {id(x): x.nar} if getattr(x, "nar", None) is not None else {}
                args[i - 1] = x = e.whole[i]
                self.given(known, lambda: self.ev(x))
            left = "-" in flags
            al = "<" if left else "=" if "0" in flags and k not in "sr" and width else ">"
            spec = (("0" if al == "=" else "") + al if width else "") + ("+" if "+" in flags else " " if " " in flags else "") + ("#" if "#" in flags else "") + width
            spec += ("." + prec if prec else "") + ({"i": "d", "r": "s"}.get(k, k) if k != "s" else "s")
            plain = not (flags or width or prec) and k in "sdir"
            parts.append((x, "r" if k == "r" else "s" if k == "s" else "", None if plain else spec))
        if "%" in text[at:] or i != len(args) or (len(args) == 1 and args[0] is e.right and e.right.ty.kinds == {"tuple"}):
            raise Refused(e.lineno, "this % format is not supported yet")
        if args[0:1] == [e.right] and any(k.startswith("obj:") and "astuple_" in e.right.ty.p(k).cls.methods for k in e.right.ty.kinds):
            raise Refused(e.lineno, "% formatting of a NamedTuple is not supported yet")
        parts.append(text[at:])
        return self.pieces(e, parts, args)

    def pieces(self, e, parts, args):
        def one(p, c):
            x, conv, spec = p
            if conv == "r":
                c = f"repr_({c})"
            elif conv == "s" and spec is not None and x.ty.kinds != {"str"}:
                c = f"str_({c})"
            if spec is None:
                return c if conv != "s" or conv == "r" else c
            return f"fmt_({c}, {'S_(' + cstr(spec) + ')' if isinstance(spec, str) else self.g(spec)}, {e.lineno})"

        def cg():
            vals = [p for p in parts if not isinstance(p, str)]
            if self.is_loud():
                # Each value turns into text before the next one is computed.
                texts = lambda *q: "concat(" + ", ".join(f"T_({cstr(p)})" if isinstance(p, str) else next(q) for q in [iter(q)] for p in parts if p != "") + ")"
                if getattr(e, "at_once", False):
                    self.n += 1
                    ts = [f"t{self.n}_{i}" for i in range(len(vals))]
                    return self.seq([p[0] for p in vals], [self.bare(p[0]) for p in vals], lambda *q: "({ " + " ".join(f"auto {t} = str_({one(p, c)});" for t, p, c in zip(ts, vals, q)) + f" {texts(*ts)}; }})", force=True)
                return self.seq([p[0] for p in vals], [f"str_({one(p, self.bare(p[0]))})" for p in vals], texts, force=True)

            def fmt(*q):
                q = iter(q)
                return "concat(" + ", ".join(f"T_({cstr(p)})" if isinstance(p, str) else one(p, next(q)) for p in parts if p != "") + ")"
            return self.seq([p[0] for p in vals], [self.bare(p[0]) for p in vals], fmt)
        e.cg = cg
        return T("str")

    def bare(self, e):
        if self.lazy(e):
            raise Refused(e.lineno, "printing an iterator is not supported")
        self.printable(e.ty, e.lineno, top=True)
        t = e.nar if getattr(e, "nar", None) is not None else e.ty
        c = self.named(t.view({"tuple"})) if "tuple" in t.kinds else None
        if not c:
            return self.g(e)
        if "__str__" in c.methods:
            f = c.methods["__str__"]
            text = lambda x: f"{f.c}(co<{ctype(f.params[0].t)}>({x}))"
        else:
            text = lambda x: f"named_repr({x}, {cstr(c.name)}, {{{', '.join(cstr(n) for n in t.p('tuple').names)}}})"
        if t.kinds == {"tuple"}:
            return text(self.g(e))
        # One of several types, of which the tuple needs its class to be printed.
        return f"std::visit([&](auto&& x) -> Str {{ if constexpr (std::is_same_v<D<decltype(x)>, {ctype(t.view({'tuple'}))}>) return {text('x')}; else return str_(x); }}, ({self.g(e)}).v)"

    def named(self, t):
        """The class of a value that is certainly a named tuple."""
        n = t.p("tuple").names if t.kinds == {"tuple"} and t.p("tuple").items is not None else None
        return n.owner if n else None

    def printable(self, t, line, busy=(), top=False):
        t = t.find()
        if t in busy:
            return
        for k, p in list(t.ks.items()):
            if p is not None and not k.startswith("obj:"):
                p = p.find()
                if p.names and not (top and self.named(t.view({"tuple"}))):
                    raise Refused(line, "printing a NamedTuple is not supported yet")
                if p.lost and k == "tuple":
                    raise Refused(line, "printing a value that may be a named tuple or a plain one is not supported yet")
                if p.names and "__str__" in p.names.owner.methods:
                    continue  # its own text, whatever it holds
                for x in [p.e, p.k, p.vals, *(p.items or ()), *(p.shape or ())]:
                    if x is not None:
                        self.printable(x, line, busy + (t,))

    def e_JoinedStr(self, e):
        parts, args = [], []
        for v in e.values:
            if isinstance(v, ast.Constant):
                parts.append(v.value)
                continue
            t = self.ev(v.value)
            args.append(v.value)
            conv = {115: "s", 114: "r", -1: ""}.get(v.conversion)
            own = [k for k in t.kinds if k.startswith("obj:") and "__format__" in t.p(k).cls.methods]
            if t.kinds == {"tuple"} and (c := self.named(t)) and "__format__" in c.methods:
                own = ["tuple"]
            if own and conv == "":
                if len(t.kinds) != 1:
                    if not hasattr(v, "cases"):
                        v.cases = ast.copy_location(FormatCases(ast.Name("format", ast.Load()), [v.value], []), e)
                        v.cases.made = lambda x, v=v: ast.JoinedStr([ast.copy_location(ast.FormattedValue(x, -1, v.format_spec and again([v.format_spec])[0]), e)])
                    self.ev(v.cases)
                    args[-1] = v.cases
                    parts.append((v.cases, "", None))
                    continue
                if not hasattr(v, "own"):
                    v.own = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(v.value, "__format__", ast.Load()), e), [v.format_spec or ast.copy_location(ast.Constant(""), e)], []), e)
                self.ev(v.own)
                args[-1] = v.own
                parts.append((v.own, "", None))
                continue
            if conv is None:
                raise Refused(e.lineno, "!a conversion is not supported yet")
            spec = v.format_spec
            if spec is not None:
                spec = spec.values[0].value if len(spec.values) == 1 and isinstance(spec.values[0], ast.Constant) else spec
                if not isinstance(spec, str):
                    self.ev(spec)
                if conv == "" and not t.kinds <= NUM | {"str"}:
                    self.ob(v.value, "format", False, "TypeError", f"{ast.unparse(v.value)} accepts this format")
                elif isinstance(spec, str) and t.kinds == {"str"} | set() and spec[-1:] in "dfxeg%" and spec:
                    raise Refused(e.lineno, "this number format is applied to text")
                elif not isinstance(spec, str) or (len(t.kinds) > 1 and "str" in t.kinds):
                    self.ob(v.value, "format", False, "ValueError", f"{ast.unparse(v.value)} accepts this format")
            parts.append((v.value, conv, spec))
        t = self.pieces(e, parts, args)
        inner = e.cg
        if any(isinstance(p, tuple) and isinstance(p[2], ast.AST) for p in parts):
            e.cg = lambda: self.hoist([x for p in parts if isinstance(p, tuple) for x in (p[0], p[2]) if isinstance(x, ast.AST)], inner)
        return t

    # ----- comparison -----
    def asset(self, e, t):
        """Treat d.keys() as a set in set operations and comparisons."""
        e.as_set = False
        if self.lazy(e) and getattr(e, "is_keys", False):
            r, p = self.fresh(e, "set")
            merge(p.e, t.p("iter").e)
            e.as_set = True
            return r
        return t

    def setcode(self, e):
        return f"set_<{ctype(e.ty.p('iter').e)}>({self.g(e)}, {e.lineno})" if getattr(e, "as_set", False) else self.g(e)

    def orderable(self, a, b):
        busy = self.__dict__.setdefault("ordering", set())
        if (a, b) in busy:
            return True  # a type that contains itself
        busy.add((a, b))
        try:
            return self.orderable_(a, b)
        finally:
            busy.discard((a, b))

    def orderable_(self, a, b):
        x, y = a.kinds, b.kinds
        if len(x) == 1 and x == y and x <= TIMES:
            return x != {"dtm"} or not getattr(self.module, "aware", False)
        if x <= NUM and y <= NUM or x == y == {"str"} or x == y == {"set"}:
            return True
        for k in ("tuple", "list"):
            if x == y == {k}:
                p, q = a.p(k), b.p(k)
                s, t = (p.items, q.items) if k == "tuple" else (p.shape, q.shape)
                if s is not None and t is not None:
                    return all(self.orderable(u, v) for u, v in zip(s, t))
                return self.orderable(collapse(p).e if s is None else p.e, collapse(q).e if t is None else q.e)
        if not (len(x) == 1 and x == y and next(iter(x)).startswith("obj:")):
            return False
        c = a.p(next(iter(x))).cls
        return getattr(c.node, "plain", None) is not None or "__lt__" in c.methods or c.cmp and all(self.orderable(t, t) for t in c.fields.values())

    def call_lt(self, t, busy=()):
        """Sorting values of type t calls __lt__ of the objects in them."""
        if t.find() in busy:
            return
        for k in t.kinds:
            if k in ("tuple", "list"):
                q = t.p(k)
                for x in [q.e, *(q.items or ()), *(q.shape or ())]:
                    if x is not None:
                        self.call_lt(x, (*busy, t.find()))
            if k.startswith("obj:"):
                f = t.p(k).cls.methods.get("__lt__")
                if f:
                    f.live = True
                    flow(t, f.params[0].t), flow(t, f.params[1].t)
                    self.uses_of(f)

    def compare(self, e, op, x, y, a, b):
        n = type(op).__name__
        L = e.lineno
        if n in ("Is", "IsNot"):
            neg = "!" if n == "IsNot" else ""
            if isinstance(y, ast.Constant) and y.value is None:
                return lambda p, q: f"({neg}is_none({p}))"
            if isinstance(y, ast.Constant) and isinstance(y.value, bool):
                if not (a.kinds & {"bool"} and b.kinds & {"bool"}):
                    return lambda p, q: f"((void){p}, (void){q}, {'true' if neg else 'false'})"
                return lambda p, q: f"({neg}([](const auto& x, const auto& y) {{ return isof<bool, Bool>(x) && isof<bool, Bool>(y) && eq(x, y); }})({p}, {q}))"
            if (a.kinds | b.kinds) & {"iter", "pat", "match"}:
                raise Refused(L, "'is' is only supported with None, booleans and containers")
            align(a, b)
            return lambda p, q: f"({neg}same_obj({p}, {q}))"
        if n in ("Eq", "NotEq") and len(e.ops) == 1:
            # An object against something else, when its class says how.
            for p, s, q, t in ((x, a, y, b), (y, b, x, a)):
                k = next(iter(s.kinds), "")
                if len(s.kinds) == 1 and k.startswith("obj:") and "__eq__" in s.p(k).cls.methods and t.kinds and not any(z.startswith("obj:") for z in t.kinds) and t.kinds != {"none"}:
                    if self.taken(e, [x, y], lambda p, q: ast.Compare(p, [op], [q])):
                        return alone(e.taken_code)
                    if self.dunder(e, p, s, "__eq__", [q], "duneq") is not None:
                        node = e.duneq
                        return alone(lambda: f"({'!' if n == 'NotEq' else ''}truth({self.g(node)}))")
            # One of several types on both sides: one case for each.
            own = lambda s: any(k.startswith("obj:") and "__eq__" in s.p(k).cls.methods for k in s.kinds)
            plain = lambda s: {k for k in s.kinds if not k.startswith("obj:")} - {"none"}
            if own(a) and plain(b) or own(b) and plain(a):
                if self.taken(e, [x, y], lambda p, q: ast.Compare(p, [op], [q])):
                    return alone(e.taken_code)
                self.whole(e, *((x, a) if len(a.kinds) > 1 else (y, b)), "__eq__")
                return alone(e.cg)
        if n in ("Eq", "NotEq"):
            from calls import akin, asks_for, guarded
            for s, t in ((a, b), (b, a)):  # objects of different classes, when an __eq__ looks at any object
                for k in s.kinds if any(z.startswith("obj:") for z in t.kinds) else ():
                    f = s.p(k).cls.methods.get("__eq__") if k.startswith("obj:") else None
                    for z in t.kinds - {k} if f else ():
                        if z.startswith("obj:") and (asks_for(f, t.p(z).cls) or not guarded(f) or akin(s.p(k).cls, t.p(z).cls)):
                            flow(of(z, t.p(z)), f.params[1].t)
            align(a, b)
            if any(k in a.kinds for k in ("iter", "pat", "match")):
                raise Refused(L, "comparing iterators is not supported")
            return lambda p, q: f"({'!' if n == 'NotEq' else ''}eq({p}, {q}))"
        if n in ("In", "NotIn") and any(k.startswith("obj:") and "__contains__" not in b.p(k).cls.methods and "__iter__" in b.p(k).cls.methods for k in b.kinds) and not any(h[0] == "looking through the items" for h in self.module.hints):
            raise Again(e, "looking through the items")
        if n in ("In", "NotIn") and self.named(b) and "__contains__" in self.named(b).methods:
            if not hasattr(e, "within"):
                e.within = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(y, "__contains__", ast.Load()), e), [x], []), e)
            self.given({id(z): z.ty for z in (x, y) if id(z) not in self.known}, lambda: self.ev(e.within))
            return alone(lambda: f"({'!' if n == 'NotIn' else ''}truth({self.g(e.within)}))")
        if n in ("Lt", "Gt", "LtE", "GtE"):
            self.plain_member(x, a), self.plain_member(y, b)
        if n in ("In", "NotIn") and any(k.startswith("obj:") for k in b.kinds) or n in ("Lt", "Gt", "LtE", "GtE") and any(k.startswith("obj:") for k in a.kinds | b.kinds):
            if len(e.ops) == 1 and self.taken(e, [x, y], lambda p, q: ast.Compare(p, [op], [q])):
                return alone(e.taken_code)
            m = {"Lt": "__lt__", "Gt": "__gt__", "LtE": "__le__", "GtE": "__ge__"}.get(n)
            swap = {"Gt": "__lt__", "Lt": "__gt__", "LtE": "__ge__", "GtE": "__le__"}.get(n)
            key = f"dun{e.ops.index(op)}"
            keep = getattr(e, "cg", None)
            first = m and self.derived(a, b, swap)
            t = self.dunder(e, y, b, swap, [x], key) if first else self.dunder(e, x, a, m, [y], key) if m else self.dunder(e, y, b, "__contains__", [x], key)
            if t is None and m and not first and not self.impure(x):
                t = self.dunder(e, y, b, swap, [x], key)
            if t is not None:
                if m and t.kinds - {"bool"}:
                    raise Refused(L, "a comparison method that returns something other than True or False is not supported yet")
                if len(e.ops) > 1:
                    raise Refused(L, "a chained comparison of objects is not supported yet")
                node = getattr(e, key, None)
                if node is None:
                    # One case for each type, each with the whole comparison.
                    code = e.cg
                    return alone(code)
                side, used = (b, swap) if getattr(node.func, "value", None) is y and m else (a, m)
                if m and self.may_decline(side, used):
                    if side is a and len(b.kinds) > 1 and any(k.startswith("obj:") and swap in b.p(k).cls.methods for k in b.kinds):
                        self.whole(e, y, b, swap)
                        return alone(e.cg)
                    p, q, flag = (y, x, "GT_") if n == "Gt" else (y, x, "GE_") if n == "GtE" else (x, y, "LE_") if n == "LtE" else (x, y, "0")
                    self.other_side(e, t, node, lambda: self.dunder(e, y, b, swap, [x], "back") if side is a else None, lambda: f"no_order({self.g(p)}, {self.g(q)}, {L} | {flag})", True)
                    return alone(e.cg)
                return alone(lambda: f"({'!' if n == 'NotIn' else ''}truth({self.g(node)}))")
            if m in ("__le__", "__ge__") and all(k.startswith("obj:") and not a.p(k).cls.cmp for k in a.kinds):
                self.ob(e, f"order{id(op)}", False, "TypeError", f"{ast.unparse(x)} and {ast.unparse(y)} can be ordered")
                return lambda p, q: f"([&]() -> bool {{ no_order({p}, {q}, {L} | LE_); }}())" if n == "LtE" else f"([&]() -> bool {{ no_order({q}, {p}, {L} | GE_); }}())"
        if n in ("In", "NotIn"):
            b = self.only(y, self.no_empty(y, b), {"list", "dict", "set", "deque", "tuple", "str", "iter", "range"}, "'in'") if not getattr(y, "as_set", False) else b
            neg = "!" if n == "NotIn" else ""
            if len(b.kinds) != 1:
                if "tuple" in b.kinds and (c := self.named(b.view({"tuple"}))) and "__contains__" in c.methods:
                    raise Refused(L, "'in' on one of several types with its own __contains__ is not supported yet")
                if "str" in b.kinds and a.kinds != {"str"}:
                    self.ob(x, "within", False, "TypeError", f"{ast.unparse(x)} is text if {ast.unparse(y)} is")
                for k in b.kinds - {"str", "range"}:
                    pb = b.p(k)
                    if k in ("dict", "set"):
                        flow(a, pb.k or pb.e)
                    else:
                        for t in pb.items if pb.items is not None else pb.shape if pb.shape is not None else [pb.e]:
                            align(a, t)
                return lambda p, q: f"({neg}std::visit([&](auto&& c) {{ return in_({p}, c, {L}); }}, ({q}).v))"
            k = next(iter(b.kinds))
            if k == "str":
                self.only(x, a, {"str"}, "'in' on text")
                return lambda p, q: f"({neg}in_({p}, {q}, {L}))"
            if k in ("dict", "set"):
                key = b.p(k).k if k == "dict" else b.p(k).e
                flow(a, key)
                return lambda p, q: f"({neg}in_(co<{ctype(key)}>({p}), {q}, {L}))"
            if k != "range":
                pb = b.p(k)
                for t in pb.items if pb.items is not None else pb.shape if pb.shape is not None else [pb.e]:
                    align(a, t)
            return lambda p, q: f"({neg}in_({p}, {q}, {L}))"
        self.plain_member(x, a), self.plain_member(y, b)
        align(a, b)
        self.call_lt(a)
        ok = self.orderable(a, b)
        self.ob(e, f"order{id(op)}", ok, "TypeError", f"{ast.unparse(x)} and {ast.unparse(y)} can be ordered")
        return {"Lt": lambda p, q: f"lt({p}, {q}, {L})", "Gt": lambda p, q: f"lt({q}, {p}, {L} | GT_)",
                "LtE": lambda p, q: f"le({p}, {q}, {L} | LE_)", "GtE": lambda p, q: f"le({q}, {p}, {L} | GE_)"}[n]

    def e_Compare(self, e):
        xs = [e.left] + e.comparators
        self.asset(e.left, self.ev(e.left))
        for c in e.comparators:
            self.ev(c)
        view = lambda x: self.asset(x, x.ty)
        fs = []
        for i, op in enumerate(e.ops):
            fs.append(self.compare(e, op, xs[i], xs[i + 1], view(xs[i]), view(xs[i + 1])))

        def cg():
            if len(e.ops) > 1 and any(getattr(f, "alone", False) for f in fs):
                raise Refused(e.lineno, "a chained comparison of objects is not supported yet")
            if len(e.ops) == 1 and getattr(fs[0], "alone", False):
                return fs[0](None, None)
            if len(e.ops) == 1:
                return self.seq(xs, [self.setcode(x) for x in xs], fs[0])
            if any(self.impure(x) for x in xs[2:]):
                raise Again(e, "a long comparison")
            if not any(self.impure(x) for x in xs):
                cs = [self.setcode(x) for x in xs]
                return "(" + " && ".join(f(cs[i], cs[i + 1]) for i, f in enumerate(fs)) + ")"
            self.n += 1
            q = [f"k{self.n}_{i}" for i in range(len(xs))]
            return "({ " + " ".join(f"auto {a} = {self.setcode(x)};" for a, x in zip(q, xs)) + " " + " && ".join(f(q[i], q[i + 1]) for i, f in enumerate(fs)) + "; })"
        e.cg = cg
        return T("bool")

    # ----- conditions -----
    def cond(self, e, st):
        """Evaluate e as a condition. Returns the states when it is true and when it is false."""
        old, self.st = self.st, st
        try:
            return self.cond_(e)
        finally:
            self.st = old

    def narrow(self, st, x, kinds):
        """State where x only has these kinds, or None if that is impossible."""
        v = self.var_of(x)
        if not kinds and x.ty.kinds:
            return None
        if v and not (v.captured and v.owner is not self.f and v.writers - {v.owner}):
            st.kinds[v] = frozenset(kinds)
        return st

    def cond_(self, e):
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            yes, no = self.cond(e.operand, self.st)
            e.nar, e.ty, e.ok = None, T("bool"), {}
            e.cg = lambda: f"(!{self.truth(e.operand)})"
            return no, yes
        if isinstance(e, ast.BoolOp):
            is_and = isinstance(e.op, ast.And)
            st, out, used, dead = self.st.copy(), None, 0, []
            for x in e.values:
                try:
                    yes, no = self.cond(x, st)
                except Dead as d:
                    if not used or out is None:
                        raise
                    self.dead_part(e, x, d)
                    dead, st = [x], None
                    break
                used += 1
                out = join(out, no if is_and else yes)
                st = yes if is_and else no
                if st is None:
                    break
            e.nar, e.ty = None, T("bool")
            vals = e.values[:used]
            e.cg = lambda: "(" + (" && " if is_and else " || ").join([self.truth(x) for x in vals] + [self.dead_code(x, "bool") for x in dead]) + ")"
            return (st, out) if is_and else (out, st)
        t = self.ev(e)
        yes, no = self.st.copy(), self.st.copy()
        if isinstance(e, ast.Constant):
            return (yes, None) if e.value else (None, no)
        if isinstance(e, ast.Compare):
            if len(e.ops) == 1:
                yes, no = self.test(e.ops[0], e.left, e.comparators[0], yes, no)
            else:
                xs = [e.left] + e.comparators
                for i, op in enumerate(e.ops):
                    if yes is not None:
                        yes, _ = self.test(op, xs[i], xs[i + 1], yes, no.copy())
            return yes, no
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "isinstance" and e.func.d is None:
            x, k = e.args[0], e.isin
            if getattr(e, "by_value", False):
                return self.narrow(yes, x, x.ty.kinds & k), no
            return self.narrow(yes, x, x.ty.kinds & k), self.narrow(no, x, x.ty.kinds - k)
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute) and e.func.attr in ("isdigit", "isdecimal", "isascii") and not e.args:
            s = self.term(e.func.value)
            if s:
                yes.f.add(({"isdigit": "dig", "isdecimal": "dec", "isascii": "asc"}[e.func.attr], s))
            return yes, no
        x = e
        if t.kinds - {"none"}:
            always = {k for k in t.kinds if k in ("func", "pat", "match") or k.startswith("obj:") and not {"__bool__", "__len__"} & set(t.p(k).cls.methods) and not getattr(t.p(k).cls.node, "plain", None)} | ({"tuple"} if "tuple" in t.kinds and t.p("tuple").items else set())
            yes = self.narrow(yes, x, t.kinds - {"none"})
            no = self.narrow(no, x, t.kinds - always)
        else:
            return None, no
        if self.final and yes is not None:
            s = self.term(x)
            if s and t.kinds - {"none"} <= {"int", "bool"}:
                yes.f.add(("ne0", s))
                if t.kinds <= {"int", "bool"}:
                    lo, hi = yes.range(s)
                    if lo == 0:
                        yes.add("0", s, -1)
                    if hi == 0:
                        yes.add(s, "0", -1)
                    if no is not None:
                        no.add(s, "0", 0), no.add("0", s, 0)
            elif t.kinds - {"none"} <= {"list", "dict", "set", "deque", "str"}:
                L = self.lenterm(x)
                if L:
                    yes.add("0", L, -1)
                    if no is not None and "none" not in t.kinds:
                        no.add(L, "0", 0)
        return yes, no

    def test(self, op, x, y, yes, no):
        n = type(op).__name__
        if n in ("NotEq", "NotIn", "IsNot"):
            flip = {"NotEq": ast.Eq(), "NotIn": ast.In(), "IsNot": ast.Is()}[n]
            no, yes = self.test(flip, x, y, no, yes)
            return yes, no
        if n == "Is" and isinstance(y, ast.Constant) and y.value is None:
            k = x.ty.kinds
            return self.narrow(yes, x, k & {"none"}), self.narrow(no, x, k - {"none"})
        if n == "Eq":
            if isinstance(y, ast.Constant) and y.value is not None:
                # x == constant rules out None and other unrelated kinds
                k = NUM if isinstance(y.value, (int, float)) else y.ty.kinds
                yes = self.narrow(yes, x, x.ty.kinds & k)
                if yes is None:
                    return None, no
            if isinstance(y, ast.Constant) and isinstance(y.value, str) and y.value.isascii() and y.value.isdigit() and self.term(x):
                yes.f.add(("dec", self.term(x)))
        if n == "In":
            k, c = self.term(x), self.cont(y)
            if k and c:
                yes.f.add(("in", k, c))
            return yes, no
        if not self.final:
            return yes, no
        a, b = self.lin(x), self.lin(y)
        if a and b and n in ("Lt", "LtE", "Gt", "GtE", "Eq"):
            if n in ("Gt", "GtE"):
                a, b, n = b, a, {"Gt": "Lt", "GtE": "LtE"}[n]
            c = b[1] - a[1]
            if n == "Eq":
                yes.add(a[0], b[0], c), yes.add(b[0], a[0], -c)
                if b == ("0", 0) or a == ("0", 0):
                    s, off = a if b == ("0", 0) else b
                    if off == 0:
                        no.f.add(("ne0", s))
                        if no.range(s)[0] == 0:
                            no.add("0", s, -1)
            else:
                s = 1 if n == "Lt" else 0
                yes.add(a[0], b[0], c - s)
                no.add(b[0], a[0], -c - 1 + s)
        return yes, no

    # ----- containers -----
    def e_List(self, e):
        t, p = self.fresh(e, "list")
        if any(isinstance(x, ast.Starred) for x in e.elts):
            p = resized(p)
            for x in e.elts:
                flow(self.elem(x.value, self.ev(x.value)) if isinstance(x, ast.Starred) else self.ev(x), p.e)
            e.cg = lambda: self.starred(e, t)
            return t
        ts = [self.item(x) for x in e.elts]
        if not hasattr(e, "shaped"):
            e.shaped = True
            p.n = len(ts)
            if ts:
                p.shape = [T() for _ in ts]
            ty.bump()
        p = p.find()
        if p.shape is not None:
            for a, b in zip(ts, p.shape):
                flow(a, b)
        else:
            for a in ts:
                flow(a, p.e)

        def cg():
            p = t.p("list")
            slots = p.shape if p.shape is not None else [p.e] * len(e.elts)
            cs = [self.gs(x, s) for x, s in zip(e.elts, slots)]
            if p.shape is not None:
                return self.seq(e.elts, cs, lambda *q: f"mk<{ctype(t)[4:-1]}>({', '.join(q)})")
            if not cs:
                return f"mk<{ctype(t)[4:-1]}>()"
            return f"({{ auto r = mk<{ctype(t)[4:-1]}>(); r->v.reserve({len(cs)}); " + " ".join(f"r->v.push_back({c});" for c in cs) + " r; })"
        e.cg = cg
        return t

    def item(self, x):
        t = self.ev(x)
        return t

    def starred(self, e, t):
        p = t.p("list")
        el = ctype(p.e)
        out = f"({{ auto r = mk<List<{el}>>(); "
        for x in e.elts:
            if isinstance(x, ast.Starred):
                out += f"each({self.itcode(x.value)}, {e.lineno}, [&](auto&& y) {{ r->v.push_back(co<{el}>(y)); return true; }}); "
            else:
                out += f"r->v.push_back({self.gs(x, p.e)}); "
        return out + "r; })"

    def e_Tuple(self, e):
        t, p = self.fresh(e, "tuple")
        if any(isinstance(x, ast.Starred) for x in e.elts):
            for x in e.elts:
                flow(self.elem(x.value, self.ev(x.value)) if isinstance(x, ast.Starred) else self.ev(x), p.e)
            lt = T()
            lt.ks["list"] = q = e.made.setdefault("list", P("list"))
            if q.find().e.find() is not p.e.find():
                merge(q.find().e, p.e)
            e.cg = lambda: f"{ctype(t)}{{{self.starred(e, lt)}}}"
            return t
        ts = [self.item(x) for x in e.elts]
        if p.items is None and not hasattr(e, "by_place"):
            p.items = [T() for _ in ts]
            ty.bump()
        e.by_place = True
        if p.items is None:
            # It met a tuple of any length, so its items have one type.
            for a in ts:
                flow(a, p.e)
            lt = of("list", P("list"))
            lt.p("list").e = p.e
            e.cg = lambda: f"{ctype(t)}{{{self.starred(e, lt)}}}"
            return t
        for a, b in zip(ts, p.items):
            flow(a, b)
        e.cg = lambda: self.seq(e.elts, [self.gs(x, s) for x, s in zip(e.elts, p.items)], lambda *q: f"{ctype(t)}({', '.join(q)})")
        return t

    def e_Set(self, e):
        t, p = self.fresh(e, "set")
        for x in e.elts:
            if isinstance(x, ast.Starred):
                raise Again(e, "* in a set")
            flow(self.ev(x), p.e)
        e.cg = lambda: f"({{ auto r = mk<{ctype(t)[4:-1]}>(); " + " ".join(f"r->set({self.gs(x, p.e)}, Unit());" for x in e.elts) + " r; })"
        return t

    def e_Dict(self, e):
        t, p = self.fresh(e, "dict")
        for k, v in zip(e.keys, e.values):
            if k is None:
                d = self.ev(v)
                if any(k.startswith("obj:") and {"keys", "__getitem__"} <= set(d.p(k).cls.methods) for k in d.kinds):
                    raise Again(v, "a dict from an object")
                d = self.only(v, d, {"dict"}, "** in a dict")
                flow(d.p("dict").k, p.k), flow(d.p("dict").v, p.v)
            else:
                flow(self.ev(k), p.k)
                key = text_const(k)
                p.store(key, self.ev(v)) if key is not None else flow(self.ev(v), p.v)

        def cg():
            if not e.keys:
                return f"mk<{ctype(t)[4:-1]}>()"
            out = f"({{ auto r = mk<{ctype(t)[4:-1]}>(); "
            for k, v in zip(e.keys, e.values):
                if k is None:
                    out += f"d_update(r, {self.g(v)}, {e.lineno}); "
                else:
                    out += f"{{ auto k = {self.gs(k, p.k)}; r->set(k, {self.gs(v, p.vals)}); }} "
            return out + "r; })"
        e.cg = cg
        return t

    def elem(self, e, t):
        """Element type when iterating over a value of type t."""
        e.via = None
        if any(k.startswith("obj:") for k in t.kinds):
            for name in ("__iter__",):
                if self.dunder_iter(e, t):
                    return e.via.ty.p("iter").e
        t = self.no_empty(e, t)
        if getattr(e, "nar", None) is None or not getattr(e, "empty_ok", False):
            t = self.only(e, t, {"list", "tuple", "set", "deque", "dict", "str", "iter", "range"}, "iteration")
        if len(t.kinds) != 1:
            if not hasattr(e, "elt"):
                e.elt = T()
            for k in sorted(t.kinds):
                if k == "tuple" and t.p(k).items is not None:
                    for x in t.p(k).items:
                        flow(x, e.elt)
                    continue
                flow(T("str") if k == "str" else T("int") if k == "range" else t.p(k).k if k == "dict" else collapse(t.p(k)).e, e.elt)
            return e.elt
        k = next(iter(t.kinds))
        if k == "str":
            return T("str")
        if k == "range":
            return T("int")
        p = t.p(k)
        if k == "dict":
            return p.k
        if k == "tuple" and p.items is not None:
            if not hasattr(e, "elt"):
                e.elt = T()
            for i in p.items:
                flow(i, e.elt)
            return e.elt
        return collapse(p).e

    def dunder_iter(self, e, t):
        node = getattr(e, "it_", None)
        if len(t.kinds) != 1 or "__iter__" not in t.p(next(iter(t.kinds))).cls.methods:
            return False
        if node is None:
            node = e.it_ = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(e, "__iter__", ast.Load()), e), [], []), e)
        if self.given({id(e): t}, lambda: self.ev(node)).kinds != {"iter"}:
            raise Refused(e.lineno, "this __iter__ is not supported yet")
        e.via = node
        return True

    def itcode(self, e):
        """C++ that can be passed to cur() or each()."""
        if getattr(e, "via", None) is not None:
            return self.g(e.via)
        c = self.g(e)
        t = e.nar if getattr(e, "nar", None) is not None else e.ty
        if t.kinds == {"tuple"} and t.p("tuple").items is not None:
            el = ctype(e.elt)
            if isinstance(e, ast.Tuple) and e.elts:
                return f"arr<{el}>({', '.join(self.g(x) for x in e.elts)})" if not any(self.impure(x) or self.fails(x) for x in e.elts) else f"std::apply([](auto... a) {{ return arr<{el}>(a...); }}, {c})"
            return f"std::apply([](auto... a) {{ return arr<{el}>(a...); }}, {c})" if t.p("tuple").items else f"mk<List<{el}>>()"
        if len(t.kinds) > 1:
            return f"any_cur<{ctype(e.elt)}>({c}, {e.lineno})"
        return c

    def slice_parts(self, s):
        for x in (s.lower, s.upper, s.step):
            if x is not None:
                self.only(x, self.ev(x), {"int", "bool", "none"}, "slicing")

    def slice_code(self, s):
        def one(x):
            if x is None or x.ty.kinds == {"none"}:
                return "OI()"
            if "none" in x.ty.kinds:
                return f"({{ auto o = {self.g(x)}; is_none(o) ? OI() : OI(int_(o, 0)); }})"
            return f"OI(num({self.g(x)}))"
        return ", ".join(one(x) for x in (s.lower, s.upper, s.step))

    def e_Subscript(self, e):
        b = self.ev(e.value)
        L = e.lineno
        if self.lazy(e.value):
            raise Refused(L, "indexing an iterator is not supported")
        if isinstance(e.slice, ast.Slice) and len(b.kinds) == 1 and (k := next(iter(b.kinds))).startswith("obj:") and "slice_" in b.p(k).cls.methods:
            # Slices of bytes.
            if not hasattr(e, "plain"):
                part = lambda x: ast.copy_location(ast.Constant(None), e) if x is None else x
                e.plain = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(e.value, "slice_", ast.Load()), e), [part(x) for x in (e.slice.lower, e.slice.upper, e.slice.step)], []), e)
            e.k = "obj"
            r = self.given({id(e.value): b}, lambda: self.ev(e.plain))
            e.cg = lambda: self.g(e.plain)
            return r
        if hasattr(e, "cuts") or not isinstance(e.slice, ast.Slice) and "slice_" in self.classes and b.kinds and not any(k.startswith("obj:") for k in b.kinds) and "obj:slice_" in self.ev(e.slice).kinds:
            # x[part], where part = slice(1, 3) was made before.
            if self.ev(e.slice).kinds != {"obj:slice_"} or not isinstance(e.slice, (ast.Name, ast.Attribute)):
                raise Refused(L, "a slice object can only be used here when it is a variable or field that always holds one")
            if not hasattr(e, "cuts"):
                e.cuts = ast.copy_location(ast.Subscript(e.value, ast.copy_location(ast.Slice(*(ast.copy_location(ast.Attribute(again(e.slice), k, ast.Load()), e) for k in ("start", "stop", "step"))), e), ast.Load()), e)
            r = self.given({id(e.value): b}, lambda: self.ev(e.cuts))
            e.k, e.cg = "obj", lambda: self.g(e.cuts)
            return r
        if not isinstance(e.slice, ast.Slice) and any(k.startswith("obj:") for k in b.kinds):
            self.ev(e.slice)
            own = {k for k in b.kinds if k.startswith("obj:") and "__getitem__" in b.p(k).cls.methods}
            if own and b.kinds & {"list", "dict", "str", "tuple", "deque"}:
                if b.kinds & {"obj:bytes", "obj:bytearray"} and b.kinds - {"obj:bytes", "obj:bytearray", "none"}:
                    raise Again(e, "a part of bytes or something else")
                b = self.only(e.value, b, {"list", "dict", "str", "tuple", "deque"} | own, "indexing")
                e.k = "arms"
                return self.arms(e, e.value, b, lambda x: ast.Subscript(x, again(e.slice), ast.Load()))
            r = self.dunder(e, e.value, b, "__getitem__", [e.slice])
            if r is not None:
                e.k = "obj"
                return r
        if len(b.kinds) == 1 and (k := next(iter(b.kinds))).startswith("obj:") and "astuple_" in b.p(k).cls.methods and "__getitem__" not in b.p(k).cls.methods:
            # A named tuple that is kept as an object.
            if not hasattr(e, "plain"):
                e.plain = ast.copy_location(ast.Subscript(ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(e.value, "astuple_", ast.Load()), e), [], []), e), e.slice, ast.Load()), e)
            e.k = "obj"
            r = self.given({id(e.value): b}, lambda: self.ev(e.plain))
            e.cg = lambda: self.g(e.plain)
            return r
        b = self.no_empty(e.value, b, True)
        ok = {"list", "dict", "str", "tuple", "deque", "match", "range"}
        if len(b.kinds & ok) > 1:
            # The index can rule out some of the types.
            i = {"slice"} if isinstance(e.slice, ast.Slice) else self.ev(e.slice).kinds
            ok = {k for k in b.kinds & ok if k == "match" or (b.p(k).k.kinds & i or not b.p(k).k.kinds if k == "dict" else i & {"int", "bool", "slice"})} or ok
        if e.value.nar is None or b.kinds - ok:
            e.value.empty_ok = False
            if b.kinds & {"obj:bytes", "obj:bytearray"} and b.kinds - {"obj:bytes", "obj:bytearray", "none"}:
                raise Again(e, "a part of bytes or something else")
            b = self.only(e.value, b, ok, "indexing")
        if len(b.kinds) > 1:
            e.k = "arms"
            # Each case has its own index, since they can need different types of it.
            return self.arms(e, e.value, b, lambda x: ast.Subscript(x, again(e.slice), ast.Load()))
        if b.kinds == {"match"}:
            import calls
            return calls.group(self, e, b, [e.slice])
        if len(b.kinds) != 1:
            raise Refused(L, f"indexing a value that may be {' or '.join(sorted(b.kinds))} is not supported yet")
        k = next(iter(b.kinds))
        e.k, e.at = k, None
        if k == "range" and isinstance(e.slice, ast.Slice):
            self.slice_parts(e.slice)
            e.cg = lambda: self.hoist([e.value, e.slice.lower, e.slice.upper, e.slice.step], lambda: f"slice({self.g(e.value)}, {self.slice_code(e.slice)}, {L})")
            return T("range")
        if k == "range":
            self.only(e.slice, self.ev(e.slice), {"int", "bool"}, "range index")
            self.ob(e, "index", False, "IndexError", f"{ast.unparse(e.slice)} is a valid index of {ast.unparse(e.value)}")
            e.cg = lambda: self.seq([e.value, e.slice], [self.g(e.value), self.g(e.slice)], lambda x, y: f"range_at({x}, num({y}), {L})")
            return T("int")
        p = b.p(k) if k != "str" else None
        if isinstance(e.slice, ast.Slice):
            self.slice_parts(e.slice)
            code = lambda: self.hoist([e.value, e.slice.lower, e.slice.upper, e.slice.step], lambda: f"slice({self.g(e.value)}, {self.slice_code(e.slice)}, {L})")
            e.cg = code
            if k == "str":
                return T("str")
            if k == "tuple" and p.items is not None and any(x is not None and const_int(x) is None for x in (e.slice.lower, e.slice.upper, e.slice.step)):
                p = collapse(p)
            if k == "tuple" and p.items is not None:
                lo, hi, st = (x and const_int(x) for x in (e.slice.lower, e.slice.upper, e.slice.step))
                idx = range(len(p.items))[slice(lo, hi, st)]
                t, r = self.fresh(e, "tuple")
                if r.items is None:
                    r.items = [T() for _ in idx]
                    ty.bump()
                for i, x in zip(idx, r.items):
                    flow(p.items[i], x)
                e.cg = lambda: f"({{ auto a = {self.g(e.value)}; {ctype(t)}({', '.join(f'at<{i}>(a)' for i in idx)}); }})"
                return t
            if k == "tuple":
                return b
            if k != "list":
                raise Refused(L, f"a {k} cannot be sliced")
            p = collapse(p)
            t, r = self.fresh(e, "list")
            r = collapse(r)
            merge(r.e, p.e)
            return t
        i = self.ev(e.slice)
        if k == "dict":
            flow(i, p.k)
            missing = "default" not in p.modes and "counter" not in p.modes or "plain" in p.modes
            c, kt = self.cont(e.value), self.term(e.slice)
            self.ob(e, "key", not missing or (c and kt and ("in", kt, c) in self.st.f), "KeyError", f"{ast.unparse(e.slice)} is a key of {ast.unparse(e.value)}")
            if "default" in p.modes:
                self.mutate(p, "grow")
            else:
                if c and kt:
                    self.st.f.add(("in", kt, c))
            proved = lambda: "true" if self.ok(e, "key") == "true" and not p.find().modes else "false"
            key = text_const(e.slice)
            r = p.load(key) if key is not None else p.vals

            def cg():
                code = self.seq([e.value, e.slice], [self.g(e.value), self.gs(e.slice, p.k)], lambda x, y: f"idx<{proved()}>({x}, {y}, {L})")
                return code if ctype(r) == ctype(p.vals) else f"co<{ctype(r)}>({code})"
            e.cg = cg
            return r
        self.only(e.slice, i, {"int", "bool"}, "text of the index" if k == "str" else f"{k} index")
        c = const_int(e.slice)
        items = p and (p.items if k == "tuple" else p.shape if k == "list" else None)
        if items is not None and c is not None:
            if not -len(items) <= c < len(items):
                d = Dead(f"index {c} is outside the {len(items)} items of {ast.unparse(e.value)}")
                d.node = e
                e.cg = lambda: f"({{ (void){self.g(e.value)}; fail(E_Index, \"{k} index out of range\", {L}); }})"
                raise d
            e.at = c % len(items)
            self.ob(e, "index", True, "IndexError", "index in range")
            e.cg = lambda: f"at<{e.at}>({self.g(e.value)})"
            return items[e.at]
        if k == "tuple" and p.items is not None:
            r = self.result(e)
            for x in p.items:
                flow(x, r)
            self.ob(e, "index", self.rng(e.slice)[0] >= 0 and self.rng(e.slice)[1] < len(p.items), "IndexError", f"{ast.unparse(e.slice)} is a valid index of {ast.unparse(e.value)}")
            e.cg = lambda: f"std::apply([&](auto... a) {{ {ctype(r)} z[] = {{co<{ctype(r)}>(a)...}}; return z[norm_idx<false>(num({self.g(e.slice)}), {len(p.items)}, {L}, \"tuple index out of range\")]; }}, {self.g(e.value)})"
            return r
        if p:
            p = collapse(p)
        ok = self.in_range(e.value, e.slice)
        self.ob(e, "index", ok, "IndexError", f"{ast.unparse(e.slice)} is a valid index of {ast.unparse(e.value)}")
        if not ok:
            self.learn_index(e)
        e.cg = lambda: self.seq([e.value, e.slice], [self.g(e.value), self.g(e.slice)], lambda x, y: f"idx<{self.ok(e, 'index')}>({x}, num({y}), {L})")
        return T("str") if k == "str" else p.e

    def learn_index(self, e):
        """After x[i] succeeds, i was in range."""
        L, c, l = self.lenterm(e.value), const_int(e.slice), self.lin(e.slice)
        if L and c is not None:
            self.st.add("0", L, -(c + 1) if c >= 0 else c)
        elif L and l and self.rng(e.slice)[0] >= 0:
            self.st.add(l[0], L, -1 - l[1])

    def e_Attribute(self, e):
        if isinstance(e.value, ast.Name) and self.is_module(e.value):
            m = f"{self.modname(e.value)}.{e.attr}"
            if m == "sys.stdin":
                t, p = self.fresh(e, "iter")
                flow(T("str"), p.e)
                e.lazy = True
                e.cg = lambda: f"StdinCur{{{e.lineno}, Str()}}"
                return t
            if m == "sys.argv":
                t, p = self.fresh(e, "list")
                flow(T("str"), p.e)
                resized(p)
                e.cg = lambda: "argv_()"
                return t
            if m in ("math.inf", "math.pi", "math.e", "math.nan"):
                e.cg = lambda: {"math.inf": "HUGE_VAL", "math.pi": "M_PI", "math.e": "M_E", "math.nan": "(double)NAN"}[m]
                return T("float")
            if m == "sys.maxsize":
                e.cg = lambda: "Int(9223372036854775807L)"
                return T("int")
            raise Refused(e.lineno, f"{m} is not supported yet")
        if e.attr == "__name__" and isinstance(e.value, ast.Call) and isinstance(e.value.func, ast.Name) and e.value.func.id == "type" and e.value.func.d is None and len(e.value.args) == 1:
            x = e.value.args[0]
            if self.ev(x).kinds & {"iter", "func", "pat", "match", "range"}:
                raise Refused(e.lineno, "the type name of this value is not supported yet")
            e.cg = lambda: f"{'fullname_' if getattr(e, 'whole', False) else 'tyname_'}({self.g(x)})"
            return T("str")
        b = self.ev(e.value)
        if hasattr(e, "unwrapped"):
            self.plain_member(e.value, b) if len(b.kinds) > 1 else None
        if b.kinds == {"cls"} and e.attr == "__name__":
            e.cg = lambda: f"bare_(({self.g(e.value)}).name)"
            return T("str")
        if b.kinds == {"cls"} and (f := next((f for f in self.r.funs.values() if f.name == f"class_attr_{e.attr}_"), None)):
            return self.call_fun(e, f, [(e.value, b)], [])
        if b.kinds == {"func"} and e.attr == "__name__":
            e.cg = lambda: f"fn_name(({self.g(e.value)}).name)"
            return T("str")
        if e.attr in ("real", "imag") and b.kinds and b.kinds <= {"int", "bool", "float"}:
            zero = lambda x: "0.0" if x == "float" else "Int(0)"
            if len(b.kinds) > 1:
                raise Refused(e.lineno, f".{e.attr} of one of several kinds of number is not supported yet")
            k = next(iter(b.kinds))
            e.cg = lambda: f"({{ auto n = {self.g(e.value)}; {'Int((long)n)' if k == 'bool' else 'n'}; }})" if e.attr == "real" else f"((void){self.g(e.value)}, {zero(k)})"
            return T("float" if k == "float" else "int")
        if e.attr in ("numerator", "denominator") and b.kinds & {"frac", "int"}:
            self.only(e.value, b, {"frac", "int"}, f".{e.attr}", "AttributeError")
            e.cg = lambda: f"una<Int>({self.g(e.value)}, [](auto x) {{ return frac_(x).{e.attr[0]}; }})"
            return T("int")
        if e.attr in ("start", "stop", "step") and "range" in b.kinds and b.kinds <= {"range", "none"}:
            self.only(e.value, b, {"range"}, f".{e.attr}", "AttributeError")
            e.cg = lambda: f"({self.g(e.value)}).{dict(start='a', stop='b', step='c')[e.attr]}"
            return T("int")
        if b.kinds & TIMES:
            import calls
            if any(hasattr(calls.real_[k], e.attr) for k in b.kinds & TIMES) or not b.kinds - TIMES:
                return calls.time_attr(self, e, b)
            b = self.only(e.value, b, b.kinds - TIMES, f".{e.attr}", "AttributeError")
        if "match" in b.kinds or "pat" in b.kinds:
            import calls
            return calls.rx_attr(self, e, b)
        if e.attr == "line_num" and b.kinds == {"iter"} and isinstance(e.value, ast.Name) and any(ast.unparse(n.func) in ("csv.reader", "csv.DictReader") for n in ast.walk(self.module) if isinstance(n, ast.Call)):
            e.cg = lambda: f"Int(*{self.g(e.value)}->lines)"
            return T("int")
        if b.kinds and b.kinds <= {"tuple", "none", "int", "bool", "float", "str", "list", "dict", "set", "deque"} and "tuple" in b.kinds:
            b = self.only(e.value, b, {"tuple"}, f".{e.attr}", "AttributeError")
            p = b.p("tuple")
            if p.names and p.names.owner is not None and e.attr in p.names.owner.props:
                if not hasattr(e, "alias"):
                    e.alias = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(e.value, e.attr, ast.Load()), e), [], []), e)
                t = self.ev(e.alias)
                e.cg = lambda: self.g(e.alias)
                return t
            if not p.names or p.items is None or e.attr not in p.names:
                raise Refused(e.lineno, f"a tuple has no attribute {e.attr}")
            i = p.names.index(e.attr)
            e.cg = lambda: f"at<{i}>({self.g(e.value)})"
            return p.items[i]
        if e.attr == "maxlen" and "deque" in b.kinds and not any(k.startswith("obj:") for k in b.kinds):
            self.only(e.value, b, {"deque"}, ".maxlen", "AttributeError")
            r = T("int", "none")
            e.cg = lambda: f"({{ auto c = {self.g(e.value)}->cap; c ? co<{ctype(r)}>(*c) : co<{ctype(r)}>(None()); }})"
            return r
        for k in b.kinds if len(b.kinds - {"none"}) == 1 else ():
            c = b.p(k).cls if k.startswith("obj:") else None
            if c is not None and e.attr == "__dict__" and getattr(e, "only_read", False) and not getattr(c.node, "late", ()) and "__getattr__" not in c.methods and not self.impure(e.value):
                names, first = [n for n, _ in c.order], c.methods.get("__init__")
                if first:  # in the order in which __init__ sets them, when it always sets all of them
                    this = first.node.args.args[0].arg
                    for y in first.node.body:
                        for t in y.targets if isinstance(y, ast.Assign) else [y.target] if isinstance(y, ast.AnnAssign) else []:
                            names += [x.attr for x in ([t] if not isinstance(t, ast.Tuple) else t.elts) if isinstance(x, ast.Attribute) and ast.unparse(x.value) == this and x.attr not in names]
                if set(names) == {*c.sure, *c.fields} and names:
                    if not hasattr(e, "alias"):
                        e.alias = ast.Dict([ast.Constant(n) for n in names], [ast.Attribute(again(e.value), n, ast.Load()) for n in names])
                        for x in ast.walk(e.alias):
                            ast.copy_location(x, e) if not hasattr(x, "lineno") and "lineno" in x._attributes else None
                    t = self.ev(e.alias)
                    e.cg = lambda: self.g(e.alias)
                    return t
            if c is not None and "__getattr__" in c.methods and not {e.attr} & {*c.sure, *c.fields, *c.methods, *c.props}:
                # Nothing else has this name, so the class is asked for it.
                if not hasattr(e, "alias"):
                    e.alias = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(e.value, "__getattr__", ast.Load()), e), [ast.copy_location(ast.Constant(e.attr), e)], []), e)
                t = self.ev(e.alias)
                e.cg = lambda: self.g(e.alias)
                return t
            if k.startswith("obj:") and e.attr in b.p(k).cls.props:
                if not hasattr(e, "alias"):
                    e.alias = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(e.value, e.attr, ast.Load()), e), [], []), e)
                t = self.ev(e.alias)
                e.cg = lambda: self.g(e.alias)
                return t
        if "tuple" in b.kinds and (b.p("tuple").lost or b.p("tuple").names):
            raise Refused(e.lineno, f"{e.attr} of a value that may be a named tuple or something else is not supported yet")
        objs = {k for k in b.kinds if k.startswith("obj:")}
        if len(objs) > 1 or objs and len(b.kinds - {"none"}) > 1 and e.attr in b.p(next(iter(objs))).cls.props:
            b = self.only(e.value, b, objs, f".{e.attr}", "AttributeError")
            return self.arms(e, e.value, b, lambda x: ast.Attribute(x, e.attr, ast.Load()))
        if b.kinds == {"exc"} and e.attr == "code":
            if self.exits.kinds - {"int", "str", "none"}:
                raise Refused(e.lineno, "the exit status is neither a whole number nor text, which is not supported here yet")
            if not self.exits.kinds:
                raise Dead("nothing ends the program with a status")
            e.cg = lambda: f"exit_code_<{ctype(self.exits)}>({self.g(e.value)}, {e.lineno})"
            return self.exits
        f = self.field(e, b)
        e.cg = lambda: f"{self.g(e.value)}->m_{e.attr}"
        if (c := (e.value.nar if getattr(e.value, "nar", None) is not None else b)) and any(e.attr in getattr(c.p(k).cls.node, "late", ()) for k in c.kinds if k.startswith("obj:")):
            # No method has to have set this one yet.
            if not f.kinds:
                raise Dead(f"{e.attr} is never set")
            self.ob(e, "late", False, "AttributeError", f"{ast.unparse(e)} has been set")
            name = next(iter(k for k in c.kinds if k.startswith("obj:")))[4:]
            e.cg = lambda: f"{self.g(e.value)}->m_{e.attr}.get({e.lineno}, \"'{name}' object has no attribute '{e.attr}'\")"
            return f
        return f

    def field(self, e, b, known=False):
        if not known:
            if b.kinds == {"func"} and not e.attr.startswith("__"):
                raise Again(e, f"note:{e.attr}")
            if e.attr.startswith("__") or b.kinds & {"func", "iter", "exc", "cls"} and not any(k.startswith("obj:") for k in b.kinds):
                raise Refused(e.lineno, f"the attribute {e.attr} of this value is not supported yet")
            b = self.only(e.value, b, {"obj"}, f".{e.attr}", "AttributeError")
        if len(b.kinds) != 1:
            raise Refused(e.lineno, "attributes on several classes are not supported yet")
        c = b.p(next(iter(b.kinds))).cls
        # Assigning a field that __init__ does not set is refused below, so a read of one can only fail.
        if e.attr not in c.sure and e.attr not in c.fields and isinstance(e.ctx, ast.Load) or e.attr not in c.sure and e.attr not in c.fields and not any(isinstance(n, ast.Attribute) and n.attr == e.attr and not isinstance(n.ctx, ast.Load) for n in ast.walk(self.module)):
            m = c.methods.get(e.attr)
            if isinstance(e.ctx, ast.Load) and m is not None and not any(h[0] == f"bound:{c.name}.{e.attr}" and h[1:4] == ty.place(e)[:3] for h in self.module.hints):
                raise Again(e, f"bound:{c.name}.{e.attr}")
            raise Dead(f"'{c.name}' object has no attribute '{e.attr}'")
        if e.attr not in c.sure:
            raise Again(e, f"late:{c.name}.{e.attr}")
        e.fld = c.fields.setdefault(e.attr, T())
        return e.fld

    def is_module(self, x):
        return self.modname(x) is not None

    def modname(self, x):
        if getattr(x, "d", None) is None:
            return None
        return getattr(x.d.find().var, "module", None)

    # ----- comprehensions -----
    def clauses(self, e, body):
        """Walk the clauses in order, then body, to a fixed point. Returns False if body never runs."""
        first = e.generators[0]
        for v in self.targets(e):
            v.local = True
        self.iterate(first.iter)
        ran = False
        head = self.st.copy()
        for _ in range(12):
            st = head.copy()
            old, self.st = self.st, st
            try:
                ran = True
                # Where the walk stopped, if the body can't run: which clause, how many of its conditions hold, and whether that point fails.
                for i, g in enumerate(e.generators):
                    e.stop = i, None, True
                    if i:
                        self.iterate(g.iter)
                    self.bind_loop(g.target, g.iter, False)
                    for j, c in enumerate(g.ifs):
                        e.stop = i, j, True
                        yes, _no = self.cond(c, self.st)
                        if yes is None:
                            e.stop = i, j + 1, False
                            raise Dead
                        self.st = yes
                e.stop = len(e.generators), 0, True
                body()
                e.dead = False
            except Dead as d:
                e.dead = True
                e.last = getattr(d, "node", e)
                self.stops(e.last, d)
                ran = False
            end, self.st = self.st, old
            new = self.widen(head, end)
            if new.same(head):
                break
            head = new
        self.st.become(head)
        return ran

    def widen(self, head, end):
        if end is None:
            return head
        new = join(head, end)
        new.d = {k: c for k, c in new.d.items() if head.d.get(k) == c}
        return new

    def iterate(self, x):
        t = self.ev(x)
        x.el = self.elem(x, t)
        if self.final and isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "range" and x.func.d is None:
            self.range_bounds(x)
        return x.el

    def bind_loop(self, target, x, mutated):
        """Bind a loop target to the next item of x, with what iteration tells us about it."""
        el = x.el
        if not el.kinds:
            raise Dead
        self.assign(target, el)
        if not self.final:
            return
        name = lambda y: isinstance(y, ast.Name)
        fn = x.func.id if isinstance(x, ast.Call) and name(x.func) and x.func.d is None else None
        if fn == "enumerate" and isinstance(target, ast.Tuple) and len(target.elts) == 2 and name(target.elts[0]):
            i = self.term(target.elts[0])
            start = const_int(x.args[1]) if len(x.args) > 1 else 0 if not x.keywords else const_int(x.keywords[0].value)
            if start is not None:
                self.st.add("0", i, -start)
                L = self.lenterm(x.args[0])
                if L and not self.lazy(x.args[0]) and self.terms.info[i][0].isdisjoint(self.terms.info[L][0]):
                    self.st.add(i, L, start - 1)
        elif fn == "range" and name(target):
            i = self.term(target)
            a = x.args
            step = const_int(a[2]) if len(a) > 2 else 1
            lo, hi = (None, a[0]) if len(a) == 1 else (a[0], a[1])
            if step and step < 0:
                lo, hi = hi, lo
            if step:
                # Bounds were evaluated before the loop, so only use terms the loop leaves alone.
                off = 1 if step < 0 else 0
                l = ("0", 0) if lo is None else self.lin(lo) if self.steady(lo, x) else None
                if l:
                    self.st.add(l[0], i, -l[1] - off)
                r = self.lin(hi) if self.steady(hi, x) else None
                if r:
                    self.st.add(i, r[0], r[1] - 1 + off)
                lo_, hi_ = x.bounds
                if lo_ is not None:
                    self.st.add("0", i, -lo_)
                if hi_ is not None:
                    self.st.add(i, "0", hi_)
        src, pairs = self.origin(x)
        key = target
        if pairs:
            key = target.elts[0] if isinstance(target, (ast.Tuple, ast.List)) else None
        if src is not None and key is not None and name(key):
            self.member(self.term(key), src, src is x)

    def origin(self, x):
        """The dict or set whose keys x yields, and whether x yields (key, value) pairs."""
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.d is None and x.func.id in ("sorted", "list", "reversed", "iter") and x.args:
            return self.origin(x.args[0])
        if isinstance(x, ast.Call) and isinstance(x.func, ast.Attribute) and x.func.attr in ("keys", "items") and hasattr(x.func.value, "ty") and x.func.value.ty.kinds == {"dict"}:
            return x.func.value, x.func.attr == "items"
        if hasattr(x, "ty") and x.ty.kinds and x.ty.kinds <= {"dict", "set"}:
            return x, False
        return None, False

    def member(self, k, src, live=False):
        c = self.cont(src)
        if c and k and self.terms.info[k][0].isdisjoint(self.terms.info[c][0]) and (live or not self.shrinks(src)):
            self.st.f.add(("in", k, c))

    def steady(self, e, loop):
        """No name or container in e changes inside the current loops."""
        if const_int(e) is not None:
            return True
        l = self.lin(e)
        if not l:
            return False
        vs, reads, sub = self.terms.info[l[0]]
        for w in self.writes_now:
            vars_, ps = w
            if vs & vars_:
                return False
            if any(p.find() is q.find() for p in list(reads) + ([sub] if sub else []) for q, _ in ps):
                return False
        return True

    def shrinks(self, src):
        ps = [src.ty.p(k) for k in src.ty.kinds & {"dict", "set"}]
        return any(q.find() is p and m == "any" for _, w in self.writes_now for q, m in w for p in ps)

    writes_now = ()

    def loops_code(self, e, body, depth=0):
        """Nested C++ loops for the clauses of e around body."""
        at, tests, fails = e.stop if e.dead else (None, None, None)
        stop = self.dead_code(e.last) + "; " if e.dead else ""
        if depth == len(e.generators):
            return stop if depth == at else body
        if depth == 0 and (boxes := "".join(self.decl(v) for v in self.targets(e) if v.boxed)):
            return f"{{ {boxes}{self.loops_code(e, body, None)} }}"
        depth = depth or 0
        g = e.generators[depth]
        self.n += 1
        c = f"c{self.n}"
        if depth == at and tests is None:
            # Its items have no known type, so there can't be any; or they don't fit the target.
            if depth and not hasattr(g.iter, "cg"):
                return stop
            return f"only_empty({self.itcode(g.iter)}, {g.iter.lineno});"
        # Only what runs for each item matters: the rest of the clauses and what is made of the item.
        parts = [e.key, e.value] if isinstance(e, ast.DictComp) else [e.elt]
        parts += [x for h in e.generators[depth:] for x in h.ifs] + [h.iter for h in e.generators[depth + 1:]]
        own = self.locals(g.target)
        room = f"ready({c}, r{id(e) % 99991}->v); " if isinstance(e, ast.ListComp) and len(e.generators) == 1 and not g.ifs and not e.dead else ""
        lent = not e.dead and not isinstance(e, ast.GeneratorExp) and all(map(self.still, parts)) and self.alias_of(g.target, g.iter.el, c + ".get()")
        out = f"{{ auto {c} = cur({self.itcode(g.iter)}, {g.iter.lineno}); {room}while ({c}.next()) {{ {lent or own + ' ' + self.put(g.target, g.iter.el, c + '.get()')} "
        for x in g.ifs[:tests] if depth == at else g.ifs:
            out += f"if (!{self.truth(x)}) continue; "
        if depth == at:
            return out + (stop if fails else "") + " } }"
        return out + self.loops_code(e, body, depth + 1) + " } }"

    def locals(self, target):
        """Declare what a clause binds, apart from what stored functions keep: that is shared by all items, and is declared before the loops."""
        return "".join(self.decl(v) for v in self.names_of(target) if not v.boxed)

    def names_of(self, target):
        return list(dict.fromkeys(n.d.find().var for n in ast.walk(target) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)))

    def targets(self, e):
        return [v for g in e.generators for v in self.names_of(g.target)]

    def decl(self, v, init=""):
        """Declare a local. One that a stored function captures lives in a shared box, which outlives this call."""
        if not v.boxed:
            return f"{ctype(v.t)} {v.c}{{{init}}}; "
        return f"auto {v.c}_b = hold<{ctype(v.t)}>({init}); auto& {v.c} = *{v.c}_b; "

    def held(self, e, f):
        """The locals that the function value e keeps after this call returns."""
        if isinstance(e, ast.Lambda):
            names = [n for n in ast.walk(e.body) if isinstance(n, ast.Name) and getattr(n, "d", None) is not None]
            inside = {n.d.find().var for n in names if not isinstance(n.ctx, ast.Load)} | set(f.params) | {v for x in ast.walk(e.body) if isinstance(x, ast.Lambda) for v in self.r.funs[x].params}
            vs = {n.d.find().var for n in names} - inside
            # An inner function that is called here, or used as a value, needs its own variables too.
            for g in [*f.direct, *(v.fun for v in vs if getattr(v, "fun", None) is not None)]:
                vs |= {v for v in g.uses if v.owner is not g and v.captured}
        else:
            vs = {v for v in f.uses if v.owner is not f and v.captured}
        return [v for v in sorted(vs, key=lambda v: v.id) if (v.owner is not self.main or v.local) and not hasattr(v, "fun") and not getattr(v, "module", None) and not getattr(v, "cls", None)]

    def boxes(self):
        for e, f in self.closures:
            for v in self.held(e, f):
                if v.flag:
                    raise Refused(e.lineno, f"{v.name} may not be assigned when this function uses it")
                v.boxed = True

        for f in self.r.funs.values():
            if f.live and f.gen and not isinstance(f.node, ast.Lambda):
                for v in f.uses:
                    if v.owner is not self.main and v.owner is not f and not hasattr(v, "fun") and v.captured:
                        if v.flag and getattr(f, "relied", False):
                            raise Refused(f.node.lineno, f"{v.name} may not be assigned when this generator uses it")
                        v.boxed = v.boxed or not v.flag

    def boxed(self, e, f):
        vs = self.held(e, f)
        return "[&" + "".join(f", {v.c}_b = held_by({v.c})" for v in vs) + "]", "".join(f"auto& {v.c} = *{v.c}_b; " for v in vs)

    def none_if_dead(self, e, code):
        """A comprehension whose body cannot run still evaluates its first iterable."""
        return code

    def e_ListComp(self, e):
        t, p = self.fresh(e, "list")
        p = resized(p)
        self.clauses(e, lambda: flow(self.item(e.elt), p.e))
        e.cg = lambda: f"({{ auto r{id(e) % 99991} = mk<{ctype(t)[4:-1]}>(); " + self.loops_code(e, "" if e.dead else f"r{id(e) % 99991}->v.push_back({self.gs(e.elt, p.e)});") + f" r{id(e) % 99991}; }})"
        return t

    def e_SetComp(self, e):
        t, p = self.fresh(e, "set")
        self.clauses(e, lambda: flow(self.item(e.elt), p.e))
        e.cg = lambda: f"({{ auto r{id(e) % 99991} = mk<{ctype(t)[4:-1]}>(); " + self.loops_code(e, "" if e.dead else f"r{id(e) % 99991}->set({self.gs(e.elt, p.e)}, Unit());") + f" r{id(e) % 99991}; }})"
        return t

    def e_DictComp(self, e):
        t, p = self.fresh(e, "dict")

        def body():
            flow(self.ev(e.key), p.k)
            flow(self.ev(e.value), p.v)
        self.clauses(e, body)
        e.cg = lambda: f"({{ auto r{id(e) % 99991} = mk<{ctype(t)[4:-1]}>(); " + self.loops_code(e, "" if e.dead else f"{{ auto k = {self.gs(e.key, p.k)}; r{id(e) % 99991}->set(k, {self.gs(e.value, p.v)}); }}") + f" r{id(e) % 99991}; }})"
        return t

    def e_GeneratorExp(self, e):
        t, p = self.fresh(e, "iter")
        e.lazy = True
        self.clauses(e, lambda: flow(self.item(e.elt), p.e))
        if self.f is self.main and not getattr(e, "nested", False):
            from calls import Free
            e.owned = Free  # the variables of the module live as long as the program

        def cg():
            el = ctype(p.e)
            if e.dead:
                return f"({{ {self.loops_code(e, '')} mk<List<{el}>>(); }})"
            if len(e.generators) == 1:
                g = e.generators[0]
                ifs = "".join(f"if (!{self.truth(x)}) return {{}}; " for x in g.ifs)
                it = self.itcode(g.iter)
                own = self.locals(g.target)
                put = all(map(self.still, [e.elt, *g.ifs])) and self.alias_of(g.target, g.iter.el, "x") or f"{own} {self.put(g.target, g.iter.el, 'x')}"
                code = ty.kept(f"[&](auto&& x) -> std::optional<{el}> {{ {''.join(f'auto& {v.c} = *{v.c}_b; ' for v in self.targets(e) if v.boxed)}{put} {ifs}return {self.gs(e.elt, p.e)}; }}")
                boxes = "".join(f", {v.c}_b = hold<{ctype(v.t)}>()" for v in self.targets(e) if v.boxed)
                return f"gen<{el}>(cur({it}, {e.lineno}), {code.replace('[&', '[&' + boxes, 1)})"
            return "push(" + ty.kept(f"[&](auto&& sink) {{ {self.loops_code(e, f'if (!sink({self.gs(e.elt, p.e)})) return;')} }}") + ")"
        e.cg = cg
        return t

    def e_Lambda(self, e):
        """A lambda kept as a value. Its body must hold for any later call."""
        f = self.r.funs[e]
        t, p = self.fresh(e, "func")
        self.join_function(p, f, None if not p.any else T())
        if getattr(e, "rest", False):
            e.rest_type, r = self.fresh(e, "tuple")
            flow((q := p.find().e).view(q.kinds - rules_out(f, len(f.params) - 1, q)), r.e)
            flow(e.rest_type, f.params[-1].t)
        if e.args.defaults:
            raise Refused(e.lineno, "lambda defaults are not supported yet")
        old = self.st
        self.st = State(self.terms)
        e.stuck = True
        try:
            if all(v.t.kinds for v in f.params):
                flow(self.lam(f), p.ret)
                e.stuck = False
        except Dead as d:
            self.dead_part(e, e.body, d)
        self.st = old
        self.closures.append((e, f))

        def cg():
            own = getattr(f.node, "called", None) or getattr(f.node, "same", None)
            return self.with_name(t, own.split(".")[-1], self.identity(t, e, f, code())) if own else self.identity(t, e, f, code())

        def code():
            box, get = self.boxed(e, f)
            made = "".join(self.decl(v) for v in {x.target.d.find().var: 0 for x in ast.walk(e.body) if isinstance(x, ast.NamedExpr)} if v in f.vars and v not in f.params)
            body = lambda: self.dead_code(e.body, ctype(p.ret)) if e.stuck else f"({{ {made}{self.gs(e.body, p.ret)}; }})" if made else self.gs(e.body, p.ret)
            if p.find().any:
                own = "".join(self.decl(v, f"a{i}") for i, v in enumerate(f.params))
                return self.loose_code(e, f, box, get, f"({{ {own}{body()}; }})", p.find())
            ps = [f"{ctype(v.t)} {v.c}{'_p' if v.boxed else ''}" for v in f.params]
            return f"{box}({', '.join(ps)}) -> {ctype(p.ret)} {{ {get}{''.join(self.decl(v, f'std::move({v.c}_p)') for v in f.params if v.boxed)}return {body()}; }}"
        e.cg = cg
        return t

    def lam(self, f, reset=True):
        self.lams = getattr(self, "lams", []) + [f]
        for v in f.params:
            if reset:
                self.st.kinds.pop(v, None)
                self.st.kill_var(v)
            v.local = True
        try:
            return self.ev(f.node.body)
        finally:
            self.lams = self.lams[:-1]

    def apply(self, fn, args, at, source=None):
        """Type of fn(*args) for a function-valued expression. Sets fn.fcode, C++ for a callable."""
        L = at.lineno
        if isinstance(fn, ast.Lambda):
            f = self.r.funs[fn]
            if len(f.params) != len(args):
                raise Refused(L, "wrong number of lambda parameters")
            for v, a in zip(f.params, args):
                flow(a, v.t)
            if not all(a.kinds for a in args):
                raise Dead
            st = self.st.copy()
            old, self.st = self.st, st
            res = self.result(fn)
            for v in f.params:
                self.st.kinds.pop(v, None)
                self.st.kill_var(v)
            if source is not None and self.final:
                d, pairs = self.origin(source)
                if d is not None and not pairs:
                    self.member(self.terms.add(f"v{f.params[0].id}", {f.params[0]}, ()), d)
            try:
                flow(self.lam(f, False), res)
            finally:
                self.st = old
            fn.fcode = lambda: f"[&]({', '.join(f'const auto& p{i}_{f.id}' for i in range(len(args)))}) {{ {' '.join(self.decl(v, f'co<{ctype(v.t)}>(p{i}_{f.id})') for i, v in enumerate(f.params))} return {self.gs(fn.body, res)}; }}"
            return res
        params = [ast.copy_location(Slot(f"p{i}", ast.Load()), at) for i in range(len(args))]
        # Named functions, builtins and methods such as str.split: type them as a call on placeholders.
        if not hasattr(fn, "probe"):
            fn.probe = ast.copy_location(ast.Call(fn, params, []), at)
            fn.probe.pure = False
        call = fn.probe
        for x, a in zip(call.args, args):
            x.fixed = a
            if "iter" in a.kinds:
                from calls import Free
                x.owned = Free  # an item of a collection
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) and fn.value.id == "str" and fn.value.d is None:
            if not hasattr(fn, "probe2"):
                fn.probe2 = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(call.args[0], fn.attr, ast.Load()), at), call.args[1:], []), at)
            call = fn.probe2
        r = self.ev(call)
        if self.lazy(call) and not (getattr(call, "owned", False) and not self.binds(call.owned)):
            raise Refused(L, "this function returns an iterator, which is not supported here")
        fn.fcode = lambda: f"[&]({', '.join(f'const auto& p{i}' for i in range(len(args)))}) {{ return {self.gs(call, r)}; }}"
        return r

    def e_Compiled(self, e):
        import calls
        return calls.compiled(self, e)

    def e_FormatCases(self, e):
        return self.arms(e, e.args[0], self.ev(e.args[0]), e.made)

    def e_IsSet(self, e):
        t = self.ev(e.args[0])
        c = t.p(next(iter(t.kinds))).cls
        e.cg = lambda: f"{self.g(e.args[0])}->m_{e.func.id}.set" if e.func.id in c.fields and c.fields[e.func.id].kinds else "false"
        return T("bool")

    def e_Slot(self, e):
        e.cg = lambda: f"co<{ctype(e.fixed)}>({e.id})"
        return e.fixed

    # ----- calls -----
    def e_Call(self, e):
        import calls
        e.lazy = e.never = False
        if getattr(e, "method_of", None) and self.ev(e.args[0]).kinds - {e.method_of, "none"}:
            # Written out for one type, before it was known that there are more.
            raise Again(e, "a method of several types")
        # Library rules may ask for an argument's type more than once, but it is computed once.
        once = [x for x in [*e.args, *(k.value for k in e.keywords), *([e.func.value] if isinstance(e.func, ast.Attribute) else [])] if not self.known.get(id(x))]
        return self.given({id(x): None for x in once if not isinstance(x, (ast.Lambda, ast.Starred))}, lambda: calls.call(self, e))

    def arms(self, e, x, b, make):
        """One case for each class that x may belong to. make builds the expression for one of them."""
        # An operator may ask for the cases of its left side in one pass and of its right side in the next.
        if not hasattr(e, "sides"):
            e.sides = {}
        e.arm = e.sides.setdefault(id(x), {})
        st, out, res = self.st, None, self.result(e)
        for k in sorted(b.kinds):
            if k not in e.arm:
                self.arm_kind = k
                slot = ast.copy_location(Slot(f"o{id(e) % 9999991}", ast.Load()), e)
                e.arm[k] = slot, ast.copy_location(make(slot), e)
            slot, node = e.arm[k]
            slot.fixed = b.view({k})
            self.st = st.copy()
            node.dead = node.runs = False
            try:
                t = self.ev_open(node)
            except Dead as d:
                node.dead = True
                self.stops(node, d)
                continue
            if self.lazy(node):
                raise Refused(e.lineno, "an iterator from one of several classes is not supported yet")
            flow(t, res)
            out = join(out, self.st)
        self.st = st
        if out is None:
            raise Dead
        st.become(out)
        self.ob(e, "arm", not any(node.dead and not node.runs for _, node in (e.arm[k] for k in b.kinds)), "AttributeError", f"every class of {ast.unparse(x)} supports {ast.unparse(e)}")

        def cg():
            r = ctype(res)
            o = next(iter(e.arm.values()))[0].id
            parts = [f"if constexpr (std::is_same_v<D<decltype({o})>, {ctype(slot.fixed)}>) return {self.dead_code(node, r) if node.dead else self.gs(node, res)};" for slot, node in (e.arm[k] for k in sorted(b.kinds)) if not node.dead or node.runs]
            if len(b.kinds) == 1:
                return f"[&](auto&& {o}) -> {r} {{ {parts[0]} else __builtin_trap(); }}({self.g(x)})"
            return f"visit_([&](auto&& {o}) -> {r} {{ {' else '.join(parts)} else fail(E_Attr, \"this class does not support the operation\", {e.lineno}); }}, {self.g(x)})"
        e.cg = cg
        return res

    @staticmethod
    def derived(a, b, name):
        """Whether b is of a class derived from a's with its own version of the method, which then goes first."""
        x, y = next(iter(a.kinds), ""), next(iter(b.kinds), "")
        if len(a.kinds) != 1 or len(b.kinds) != 1 or not x.startswith("obj:") or not y.startswith("obj:") or x == y:
            return False
        f, c = b.p(y).cls.methods.get(name), b.p(y).cls.node
        return f is not None and not getattr(f.node, "inherited", False) and not getattr(f.node, "unsure", False) and a.p(x).cls.name in getattr(c, "family", ())

    def dunder(self, e, x, b, name, args, key="dun"):
        """An operator that a class defines, as a method call; None if x has no such method."""
        setattr(e, key, None)
        objs = {k for k in b.kinds if k.startswith("obj:")}
        if not any(name in b.p(k).cls.methods for k in objs):
            return None
        if name not in ("__setitem__", "__delitem__") and b.kinds - objs - {"none"} and isinstance(e, (ast.Call, ast.BinOp, ast.UnaryOp, ast.Subscript, ast.Compare)) and (e.func if name == "__call__" else e.args[0] if isinstance(e, ast.Call) and e.args else x) is x and not (isinstance(e, ast.Compare) and len(e.ops) > 1):
            before = [y for y in ast.iter_child_nodes(e) if isinstance(y, ast.expr)]
            if not (x is not before[0] and name != "__contains__" and not isinstance(e, ast.Call) and self.impure(before[0])):
                return self.whole(e, x, b, name)
        # An early pass may know too few types, and choose the method of the other side.
        if not hasattr(e, "dunders"):
            e.dunders = {}
        node = e.dunders.get((name, id(x)))
        if node is None:
            node = e.dunders[name, id(x)] = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(x, name, ast.Load()), e), list(args), []), e)
        setattr(e, key, node)
        t = self.given({id(y): y.ty for y in [x, *args] if getattr(y, "ty", None) is not None and id(y) not in self.known}, lambda: self.ev(node))
        e.cg = lambda: self.g(node)
        return t

    def may_decline(self, a, name):
        """Whether the method of the only class in a can return NotImplemented."""
        k = next(iter(a.kinds), "")
        return len(a.kinds) == 1 and k.startswith("obj:") and name in a.p(k).cls.methods and declines(a.p(k).cls.methods[name])

    def mix(self, e, why):
        """What an operator does with two types that never go together."""
        d = Dead(why)
        if isinstance(e, ast.BinOp):
            d.node, e.declined = e, True
            sign = getattr(e, "sign", SIGN[type(e.op).__name__])
            e.cg = lambda: self.seq([e.left, e.right], [self.g(e.left), self.g(e.right)], lambda x, y: f"bad_op(\"{sign}\", {x}, {y}, {e.lineno})")
        return d

    def other_side(self, e, t, first, ask, bad, truth=False):
        """What an operator does after its first method: ask the other operand, or fail."""
        r = self.result(e)
        second = None
        flow(t, r)
        try:
            u = ask()
            second = getattr(e, "back", None) if u is not None else None
            if u is not None:
                flow(u, r)
        except Dead:
            u = second = None
        if not r.kinds:
            e.declined = True
            e.cg = lambda: f"ask_<None>([&] {{ (void)({self.g(first)}); return None(); }}, [&] {{ {bad()}; return None(); }})"
            d = Dead()
            d.node = e
            raise d
        self.ob(e, "declined", False, "TypeError", f"{ast.unparse(e)} is supported by one of its operands")
        one, two = (lambda: self.g(first)), (lambda: self.g(second)) if second is not None else (lambda: f"({{ {bad()}; None(); }})")
        if truth:
            e.cg = lambda: f"ask_<bool>([&] {{ return truth({one()}); }}, [&] {{ return {f'truth({two()})' if second is not None else two()}; }})"
            return T("bool")
        e.cg = lambda: f"ask_<{ctype(r)}>([&] {{ return {one()}; }}, [&] {{ return {two()}; }})"
        return r

    def taken(self, e, parts, make):
        """An operator of a class may run its operands in another order: compute them first, from left to right."""
        if not hasattr(e, "taken"):
            if not any(self.impure(x) for x in parts) or any(isinstance(x, (Slot, ast.Constant)) or self.lazy(x) for x in parts):
                return False
            e.held = [ast.copy_location(Slot(f"{n}{id(e) % 9999991}", ast.Load()), e) for n in "uv"]
            e.made = {}
        now = tuple(frozenset(x.ty.kinds) for x in parts)
        if now not in e.made:
            e.made[now] = ast.copy_location(make(*e.held), e)
        e.taken = e.made[now]  # a loop may look at e with other types each time
        for x, slot in zip(parts, e.held):
            slot.fixed = x.ty
        self.ev_open(e.taken)
        code = lambda: "({ " + " ".join(f"{ctype(slot.fixed)} {slot.id} = {self.g(x)};" for x, slot in zip(parts, e.held)) + f" {self.g(e.taken)}; }})"
        e.cg = code
        e.taken_code = code
        return True

    def whole(self, e, x, b, name):
        """x may be an object or a value of a built-in type: the whole expression once for each."""
        if name == "__contains__" and self.impure(e.left):
            raise Refused(e.lineno, "'in' on one of several types is not supported yet")

        def make(slot):
            put = lambda y: slot if y is x else again(y) if isinstance(y, ast.expr) else [put(z) for z in y] if isinstance(y, list) else ast.copy_location(ast.keyword(y.arg, again(y.value)), y) if isinstance(y, ast.keyword) else y
            return type(e)(**{f: put(getattr(e, f)) for f in e._fields if hasattr(e, f)})
        e.ordered = True
        return self.arms(e, x, b, make)

    def once(self, v):
        """Whether a module variable is assigned by exactly one statement outside loops."""
        return sum(isinstance(n, ast.Name) and n.id == v.name and not isinstance(n.ctx, ast.Load) for n in ast.walk(self.module)) == 1 and any(isinstance(s, (ast.Assign, ast.AnnAssign)) and any(isinstance(n, ast.Name) and n.id == v.name and not isinstance(n.ctx, ast.Load) for n in ast.walk(s)) for s in self.module.body)

    def fixed(self, d):
        """Whether a default value can be computed again at each call."""
        if isinstance(d, ast.Name):
            v = self.var_of(d)
            return v and v.owner is self.main and (getattr(v, "cls", None) or getattr(v, "fun", None) or self.once(v))
        parts = [d.operand] if isinstance(d, ast.UnaryOp) else d.elts if isinstance(d, ast.Tuple) else [d.left, d.right] if isinstance(d, ast.BinOp) else None
        return all(map(self.fixed, parts)) if parts is not None else isinstance(d, (ast.Constant, ast.Lambda)) or isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == "native_cls"

    def call_fun(self, e, f, given, kws, self_arg=None):
        """Direct call of a user function. given: list of (expr, type)."""
        a = f.node.args
        e.ordered = True
        names = [x.arg for x in [*a.posonlyargs, *a.args, *([a.vararg] if a.vararg else []), *a.kwonlyargs, *([a.kwarg] if a.kwarg else [])]]
        npos = len(a.posonlyargs + a.args)
        defaults = dict(zip([x.arg for x in (a.posonlyargs + a.args)][npos - len(a.defaults):], a.defaults))
        defaults.update({x.arg: d for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None})
        slots = {}
        if len(given) > npos:
            raise Refused(e.lineno, f"{f.name} takes {npos} arguments but {len(given)} were given")
        for n, g in zip(names, given):
            slots[n] = g
        if a.vararg:
            for x in getattr(getattr(e, "tail", None), "elts", ()):
                x.stored = True
            slots[a.vararg.arg] = e.more
        if a.kwarg:
            # The keywords that name no parameter go into a dictionary.
            other = [k for k in kws if k.arg is None or k.arg not in names or k.arg == a.kwarg.arg]
            kws = [k for k in kws if k not in other]
            if not hasattr(e, "named"):
                text = lambda x: ast.copy_location(ast.Constant(x), e)
                e.named = ast.copy_location(ast.Dict([k.arg and text(k.arg) for k in other], [k.value for k in other]), e)
            slots[a.kwarg.arg] = e.named, self.ev(e.named)
        for k in kws:
            if k.arg is None or k.arg not in names or k.arg in slots:
                raise Refused(e.lineno, f"unexpected argument {k.arg} for {f.name}")
            slots[k.arg] = (k.value, self.ev(k.value))
        for n in names:
            if n not in slots:
                if n not in defaults:
                    raise Refused(e.lineno, f"{f.name} needs an argument for {n}")
                d = defaults[n]
                if not self.fixed(d):
                    raise Again(d, "a computed default")
                slots[n] = (d, self.ev(d))
        f.live = True
        for n, v in zip(names, f.params):
            x, t = slots[n]
            flow(t, v.t)
            self.lend(v, t, x)
            if x is not None and self.lazy(x):
                pass
        self.uses_of(f)
        for v in f.uses:
            if v.owner is self.f and v in self.st.unbound and self.final and not hasattr(v, "fun"):
                if v.owner is self.main and not getattr(v, "cls", None) and not getattr(v, "module", None):
                    v.unsure = v.flag = True  # looked at where it is used
                    continue
                raise Refused(e.lineno, f"{v.name} may not be assigned before {f.name} uses it")
        self.effects(f)
        cover = [] if f.gen else [c for cs in self.cover for c in cs]
        if f.gen:
            # Its body runs later, whenever the caller asks for an item.
            self.vol |= {p for p, _ in f.effects}
            self.volv |= f.assigns
            mine = lambda x, t: getattr(x, "owned", False) and not self.binds(x.owned) or t.kinds == {"func"} and self.apart(t)
            e.owned = not any(x is not None and (self.lazy(x) or t.kinds & {"iter", "func"}) and not mine(x, t) for x, t in slots.values()) and f
        elif "iter" in f.ret.kinds:
            # What it returns holds at most the iterators that it was given.
            from calls import Free
            e.owned = not self.caps(f) and not any(x is not None and (self.lazy(x) or t.kinds & {"iter", "func"}) and not (getattr(x, "owned", False) and not self.binds(x.owned) or t.kinds == {"func"} and self.apart(t)) for x, t in slots.values()) and Free
        self.sites.append((self.f, f, cover))
        order = [slots[n] for n in names]

        def cg():
            es = [x for x, _ in order]
            cs = [self.gs(x, v.t) if x is not None else self_arg() for (x, _), v in zip(order, f.params)]
            return self.seq([x if x is not None else ast.Constant(0) for x in es], cs, lambda *q: f"{f.c}{'_x' if getattr(e, 'soft', False) else ''}({', '.join(self.caps(f) + list(q))})", [x for x, _ in given] + [k.value for k in kws])
        e.cg, e.callee = cg, f
        self.f.reach.add(f)
        return f.ret

    # ----- statements -----
    def block(self, body, st):
        self.st = st
        for s in body:
            s.live = False
        for s in body:
            if st is None:
                break
            s.live = True
            s.cut = False
            self.st = st
            keep = self.quiet, getattr(self, "handling", 0), self.cover, list(self.cover), self.brk, len(self.brk), self.f
            try:
                st = self.stmt(s)
            except Dead as d:
                s.cut, s.why, s.says, s.at = True, str(d), getattr(d, "says", None), getattr(d, "node", None)
                if s.why:
                    self.ob(s, "fails", False, s.says[1] if s.says else "TypeError" if hasattr(s.at, "declined") else "RuntimeError", s.why)
                st = None
            except Refused as d:
                if self.final:
                    raise
                if isinstance(d, Again):
                    # Go on, to find what else must be written in another way, and then start again.
                    self.again.append(d)
                else:
                    # Perhaps the types are only not known yet: go on, and come back in the next walk.
                    self.refused = self.refused or d
                self.quiet, self.handling, self.cover, self.cover[:], self.brk, n, self.f = keep
                del self.brk[n:]
        self.st = st
        return st

    def stmt(self, s):
        m = getattr(self, "s_" + type(s).__name__, None)
        if not m:
            raise Refused(s.lineno, f"{type(s).__name__.lower()} statements are not supported yet")
        return m(s)

    def s_Expr(self, s):
        if isinstance(s.value, ast.Yield):
            s.value.stmt = True
        if not isinstance(s.value, ast.Constant):
            self.ev(s.value)
        return self.st

    def s_Pass(self, s):
        return self.st

    s_Global = s_Nonlocal = s_Pass

    def s_Import(self, s):
        for a in s.names:
            m = a.name
            if m not in MODULES:
                raise Refused(s.lineno, f"module {m} is not supported yet")
            v = a.d.find().var
            v.module = m
            self.st.unbound.discard(v)
        return self.st

    def s_ImportFrom(self, s):
        if s.module not in MODULES:
            raise Refused(s.lineno, f"module {s.module} is not supported yet")
        for a in s.names:
            if hasattr(a, "d"):
                v = a.d.find().var
                v.module = f"{s.module}.{a.name}"
                self.st.unbound.discard(v)
        return self.st

    def s_FunctionDef(self, s):
        if s.decorator_list:
            raise Refused(s.lineno, "decorators are not supported yet")
        if hasattr(s, "wraps") and (t := self.ev(s.wraps)).kinds and t.kinds != {"func"}:
            raise Refused(s.lineno, "@wraps for this value is not supported yet")
        v = s.d.find().var
        if getattr(v, "fun", None) not in (None, self.r.funs[s]):
            raise Refused(s.lineno, f"{s.name} is defined twice")
        v.fun = self.r.funs[s]
        self.st.unbound.discard(v)
        return self.st

    def s_ClassDef(self, s):
        v = s.d.find().var
        v.cls = s.name
        self.st.unbound.discard(v)
        return self.st

    def s_Assign(self, s):
        t = self.ev(s.value)
        if self.lazy(s.value) and (len(s.targets) > 1):
            raise Refused(s.lineno, "assigning an iterator to several names is not supported yet")
        for x in s.targets:
            self.assign(x, t, s.value)
        return self.st

    def s_AnnAssign(self, s):
        if s.value is None:
            return self.st
        self.assign(s.target, self.ev(s.value), s.value)
        return self.st

    def s_AugAssign(self, s):
        op = type(s.op).__name__
        t = s.target
        if isinstance(t, ast.Name):
            cur = self.ev(s.read)
            src = s.read
        else:
            load = getattr(s, "load", None)
            if load is None:
                load = s.load = ast.copy_location(type(t)(**{f: getattr(t, f) for f in t._fields if f != "ctx"}, ctx=ast.Load()), t)
            cur, src = self.ev(load), load
        val = self.ev(s.value)
        k = cur.kinds
        s.how = "op"
        own = f"__i{ {'BitAnd': 'and', 'BitOr': 'or', 'BitXor': 'xor', 'Mult': 'mul', 'Div': 'truediv'}.get(op, op.lower())}__"
        if any(x.startswith("obj:") and own in cur.p(x).cls.methods for x in k):
            if len(k) > 1:
                raise Refused(s.lineno, f"{own} on one of several types is not supported yet")
            if self.may_decline(cur, own):
                raise Refused(s.lineno, f"{own} that returns NotImplemented is not supported yet")
            if not isinstance(getattr(s, "bin", None), ast.Call):
                s.bin = ast.copy_location(ast.Call(ast.copy_location(ast.Attribute(src, own, ast.Load()), s), [s.value], []), s)
            s.bin.func.value = src
            r = s.res = self.given({id(src): cur, id(s.value): val}, lambda: self.ev(s.bin))
            s.fast = False
            if isinstance(t, ast.Name):
                self.set_var(t.d.find().var, r, s.bin)
            else:
                self.given({id(x): x.ty for x in ast.iter_child_nodes(t) if isinstance(x, ast.expr)}, lambda: self.assign(t, r))
            return self.st
        both = k & val.kinds  # What the left side may be besides a container that changes in place.
        if op == "Add" and "list" in k and both & {"str", "tuple"} or op == "BitOr" and both >= {"set", "dict"} or k & {"set", "dict"} and both & NUM and op in ("BitOr", "BitAnd", "Sub", "BitXor"):
            raise Refused(s.lineno, f"{ast.unparse(t)} may be {' or '.join(sorted(k))} here, and {ast.unparse(s)} works differently for each. {ty.MIXED}")
        if op == "Add" and "list" in k and not k & NUM and (not isinstance(t, ast.Attribute) or k == {"list"} or val.kinds == {"list"} and k <= {"list", "none", "str"}):
            b = self.only(src, cur, {"list"}, "+=")
            if "str" in k and getattr(src, "nar", None) is not None:
                if "none" in k:
                    raise Refused(s.lineno, f"{ast.unparse(t)} may be {' or '.join(sorted(k))} here, and {ast.unparse(s)} works differently for each. {ty.MIXED}")
                src.nar_msg = 'can only concatenate str (not \\"list\\") to str'
            p = resized(b.p("list"))
            el = self.elem(s.value, val)
            self.same_or_flow(el, p.e, s.value)
            self.mutate(p, "grow")
            s.how = "extend"
            return self.st
        if self.counters(cur, val) and op in COUNTER_OPS:
            unify(cur.p("dict"), val.p("dict"))
            self.mutate(cur.p("dict"), "any")
            s.how, s.cop = "counter", COUNTER_OPS[op]
            return self.st
        if "set" in k and op in ("BitOr", "BitAnd", "Sub", "BitXor") or "dict" in k and op == "BitOr":
            kind = "set" if "set" in k else "dict"
            b = self.only(src, cur, {kind}, "this operation")
            v = self.asset(s.value, val)
            v = self.only(s.value, v, {kind}, "this operation")
            unify(v.p(kind), b.p(kind)) if kind == "dict" else merge(v.p(kind).e, b.p(kind).e)
            self.mutate(b.p(kind), "grow" if op == "BitOr" else "any")
            s.how = op
            return self.st
        if isinstance(t, ast.Attribute) and "list" in k and not (len(k) > 1 and val.kinds and val.kinds <= NUM):
            names = " or ".join(sorted("object of the program" if x.startswith("obj:") else x for x in k))
            raise Refused(s.lineno, f"{ast.unparse(t)} may be {names} here, and += is not supported for that" + (f". {ty.MIXED}" if len(k) > 1 else "; use extend"))
        # Reuse the binary operator rules on a synthetic expression.
        if not hasattr(s, "bin"):
            s.bin = ast.copy_location(ast.BinOp(src, s.op, s.value), s)
            s.bin.sign = SIGN[op] + "="
        s.bin.left = src
        r = self.ev_bin(s, src, cur, val)
        s.bin.ty = r
        s.res = r
        s.fast = op == "Add" and k == {"str"} and isinstance(t, ast.Name)
        if isinstance(t, ast.Name):
            self.set_var(t.d.find().var, r, s.bin)
        else:
            # The parts of the target were already checked by the load, and are computed once. Checking
            # them again would prove them with facts that hold only because the load succeeded.
            self.given({id(x): x.ty for x in ast.iter_child_nodes(t) if isinstance(x, ast.expr)}, lambda: self.assign(t, r))
        return self.st

    def given(self, types, f):
        """Run f while some expressions are computed once: their type is known, or is kept from the first walk (None)."""
        old, self.known = self.known, {**self.known, **types}
        try:
            return f()
        finally:
            self.known = old

    def ev_bin(self, s, src, cur, val):
        """Type s.bin using operand types that were already computed."""
        s.bin.nar = None
        return self.given({id(src): cur, id(s.value): val}, lambda: self.e_BinOp(s.bin))

    def same_or_flow(self, a, b, e):
        flow(a, b)

    def loop(self, s, step, st):
        """Walk a loop body until the state at its head is stable. Returns (head, break states)."""
        head = st
        for i in range(30):
            self.brk.append(([], []))
            w = (set(), set())
            keep, self.writes_now = self.writes_now, self.writes_now + (self.loop_writes(s),)
            try:
                end = step(head.copy())
            except Dead:
                end = None
            self.writes_now = keep
            brk, cont = self.brk.pop()
            new = head
            for x in [end] + cont:
                if x is not None:
                    new = self.widen(new, x)
            if new.same(head):
                return head, brk
            head = new
        raise Refused(s.lineno, "this loop is too complex to analyse")

    def loop_writes(self, s):
        """Variables and containers a loop body may change, from the previous walk."""
        vs, ps = set(), set()
        for n in ast.walk(s):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and getattr(n, "d", None) is not None:
                vs.add(n.d.find().var)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and getattr(n.func, "d", None) is not None:
                f = getattr(n.func.d.find().var, "fun", None)
                if f:
                    vs |= f.assigns
        # Any container effect recorded for this function counts, which is conservative.
        ps |= self.f.effects
        return vs, ps

    def s_For(self, s):
        self.iterate(s.iter)
        x = s.iter

        def step(st):
            self.st = st
            s.unfit = True
            self.bind_loop(s.target, s.iter, True)
            s.unfit = False
            return self.block(s.body, self.st)
        head, brk = self.loop(s, step, self.st)
        # A for loop ends unless its body keeps feeding the sequence it walks.
        src = x.args[0] if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id == "enumerate" and x.args else x
        grows = hasattr(src, "ty") and src.ty.kinds & {"list", "deque"} and any(p.find() is src.ty.p(k) and m == "grow" for k in src.ty.kinds & {"list", "deque"} for p, m in self.body_effects(s, head))
        self.loops_open[s] = (not grows, s.lineno, f"for loop over {ast.unparse(x)}, which its body extends")
        after = self.block(s.orelse, head.copy()) if s.orelse else head
        for b in brk:
            after = join(after, b)
        return after

    def range_bounds(self, x):
        a = x.args
        step = const_int(a[2]) if len(a) > 2 else 1
        lo, hi = ((0, 0), self.rng(a[0])) if len(a) == 1 else (self.rng(a[0]), self.rng(a[1]))
        x.bounds = (None, None)
        if step and step > 0:
            x.bounds = (lo[0] if lo[0] > -INF else None, hi[1] - 1 if hi[1] < INF else None)
        elif step:
            x.bounds = (hi[0] + 1 if hi[0] > -INF else None, lo[1] if lo[1] < INF else None)

    def body_effects(self, s, head):
        """Container effects of the calls and assignments inside a loop body."""
        keep, self.f.effects = self.f.effects, set()
        st, cover, brk, obs, loops, sites = head.copy(), self.cover, self.brk, dict(self.obs), dict(self.loops_open), list(self.sites)
        self.brk = [([], [])]
        self.quiet += 1
        try:
            self.st = st
            try:
                self.bind_loop(s.target, s.iter, True) if isinstance(s, ast.For) else None
                self.block(s.body, self.st)
            except Dead:
                pass
            return self.f.effects
        finally:
            self.quiet -= 1
            self.f.effects = keep | self.f.effects
            self.brk, self.cover, self.st = brk, cover, st
            self.obs, self.loops_open, self.sites = obs, loops, sites

    def s_While(self, s):
        always = [False]
        outs = []

        def step(st):
            yes, no = self.cond(s.test, st)
            outs[:] = [no]
            if yes is None:
                return None
            return self.block(s.body, yes)
        head, brk = self.loop(s, step, self.st)
        self.loops_open[s] = (self.ends(s, head), s.lineno, f"while {ast.unparse(s.test)}")
        if not outs:
            raise Dead
        after = outs[0]
        if after is not None and s.orelse:
            after = self.block(s.orelse, after)
        for b in brk:
            after = join(after, b)
        return after

    def ends(self, s, head):
        """Simple measures that show a while loop finishes."""
        if not self.final:
            return False
        tests = s.test.values if isinstance(s.test, ast.BoolOp) and isinstance(s.test.op, ast.And) else [s.test]
        top = [x for b in s.body for x in self.always_runs(b)]
        if any(isinstance(n, ast.Continue) for b in s.body for n in ast.walk(b)):
            top = [x for b in s.body[:1] for x in self.always_runs(b)]
        for t in tests:
            if isinstance(t, ast.Name) and hasattr(t, "ty") and t.ty.kinds & {"list", "deque", "set", "dict"} and len(t.ty.kinds) == 1:
                p = t.ty.p(next(iter(t.ty.kinds)))
                pops = any(isinstance(n, ast.Call) and (isinstance(n.func, ast.Attribute) and n.func.attr in ("pop", "popleft", "popitem") and isinstance(n.func.value, ast.Name) and n.func.value.id == t.id and len(n.args) < 2
                           or ast.unparse(n.func) in ("heapq.heappop", "heappop") and ast.unparse(n.args[0]) == t.id) for x in top for n in ast.walk(x))
                v = self.var_of(t)
                if pops and v not in self.loop_writes(s)[0] and not any(q.find() is p and m == "grow" for q, m in self.body_effects(s, head)):
                    return True
            if isinstance(t, ast.Compare) and len(t.ops) == 1 and isinstance(t.ops[0], (ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
                up = isinstance(t.ops[0], (ast.Lt, ast.LtE))
                for x, y, sign in ((t.left, t.comparators[0], 1 if up else -1), (t.comparators[0], t.left, -1 if up else 1)):
                    if isinstance(x, ast.Name) and self.is_steady(y, s):
                        steps = [b for b in top if isinstance(b, ast.AugAssign) and isinstance(b.target, ast.Name) and b.target.id == x.id]
                        writes = [n for b in s.body for n in ast.walk(b) if isinstance(n, ast.Name) and n.id == x.id and isinstance(n.ctx, ast.Store)]
                        if len(steps) == 1 and len(writes) == 1 and isinstance(steps[0].op, (ast.Add, ast.Sub)):
                            c = const_int(steps[0].value)
                            if c is not None and c * (1 if isinstance(steps[0].op, ast.Add) else -1) * sign > 0 and x.ty.kinds == {"int"} and not self.var_of(x).captured:
                                return True
        return False

    def is_steady(self, y, s):
        self.writes_now, keep = (self.loop_writes(s),), self.writes_now
        try:
            return self.steady(y, s)
        finally:
            self.writes_now = keep

    @staticmethod
    def always_runs(b):
        return [b] if isinstance(b, (ast.Assign, ast.AugAssign, ast.Expr, ast.AnnAssign)) else []

    def s_If(self, s):
        yes, no = self.cond(s.test, self.st)
        for b in s.body + s.orelse:
            b.live = False
        a = self.block(s.body, yes) if yes is not None else None
        b = self.block(s.orelse, no) if no is not None else None
        return join(a, b)

    def s_Break(self, s):
        self.brk[-1][0].append(self.st)
        return None

    def s_Continue(self, s):
        self.brk[-1][1].append(self.st)
        return None

    def s_Return(self, s):
        if self.f is self.main:
            raise Refused(s.lineno, "return outside a function")
        if self.f.gen:
            if s.value is not None and not (isinstance(s.value, ast.Constant) and s.value.value is None):
                raise Refused(s.lineno, "returning a value from a generator is not supported yet")
        elif s.value is None:
            flow(T("none"), self.f.ret)
        else:
            t = self.ev(s.value)
            own = getattr(s.value, "owned", False)
            if own and self.final and self.binds(own):
                own = False
            if "iter" in t.kinds and not own:
                raise Again(s.value, "returning an iterator") if self.final else ty.Late(s.value, lambda: Again(s.value, "returning an iterator"), "returning this iterator is not supported here")
            flow(t, self.f.ret)
        return None

    def s_Assert(self, s):
        yes, no = self.cond(s.test, self.st)
        if s.msg and no is not None:
            try:
                self.ev(s.msg, no)
            except Dead:
                pass
        # The author wrote this stop, so it counts as intended behavior.
        return yes

    def s_Raise(self, s):
        s.exc_name = None
        if s.exc is None:
            if not getattr(self, "handling", 0):
                raise Refused(s.lineno, "raise without an active exception")
            return None
        x, args = (s.exc.func, s.exc.args) if isinstance(s.exc, ast.Call) else (s.exc, [])
        if not isinstance(s.exc, ast.Call) and not (isinstance(x, ast.Name) and x.id in self.excs):
            # An exception that was caught or made before.
            self.only(s.exc, self.ev(s.exc), {"exc"}, "raise", "TypeError")
            s.exc_name = "?"
            return None
        if not isinstance(x, ast.Name) or x.id not in self.excs or len(args) > 1 and (x.id == "SystemExit" or any(isinstance(a, ast.Starred) for a in args)) or isinstance(s.exc, ast.Call) and s.exc.keywords:
            raise Refused(s.lineno, "this raise is not supported yet")
        for a in args:
            t = self.ev(a)
            if x.id == "SystemExit":
                flow(t, self.exits)
        if x.id == "SystemExit" and not args:
            flow(T("none"), self.exits)
        s.exc_name, s.arg, s.args = x.id, args[0] if args else None, args
        return None

    def s_Try(self, s):
        catches = []
        for h in s.handlers:
            ts = h.type.elts if isinstance(h.type, ast.Tuple) else [h.type] if h.type else []
            h.names = [t.id if isinstance(t, ast.Name) else "?" for t in ts] or ["BaseException"]
            for n in h.names:
                if n not in self.excs:
                    raise Refused(s.lineno, f"catching {n} is not supported yet")
            catches += h.names
        before = self.st
        self.cover.append(catches)
        eff = set(self.f.effects)
        body = self.block(s.body, before.copy())
        self.cover.pop()
        out = body
        if s.orelse and body is not None:
            out = self.block(s.orelse, body)
        # A handler may start after any part of the body ran, so forget what the body can change.
        for h in s.handlers:
            st = before.copy()
            for n in ast.walk(ast.Module(s.body, [])):
                if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)) and getattr(n, "d", None) is not None:
                    v = n.d.find().var
                    st.kill_var(v)
                    st.kinds.pop(v, None)
            for v in list(self.f.assigns) + [v for g in self.f.calls for v in g.assigns]:
                st.kill_var(v)
                st.kinds.pop(v, None)
            for p, m in self.f.effects:
                st.kill_p(p.find(), "any")
            if h.name:
                self.st = st
                h.var = h.d.find().var
                self.set_var(h.var, T("exc"))
            self.handling = getattr(self, "handling", 0) + 1
            end = self.block(h.body, st)
            self.handling -= 1
            out = join(out, end)
        return out

    def s_Delete(self, s):
        for t in s.targets:
            if isinstance(t, ast.Name):
                v = t.d.find().var
                self.st.unbound.add(v)
                self.st.kill_var(v)
                continue
            if isinstance(t, ast.Attribute):
                b = self.only(t.value, self.ev(t.value), {"obj"}, "del")
                if len(b.kinds) != 1 or t.attr in (c := b.p(next(iter(b.kinds))).cls).methods or t.attr in dict(c.order):
                    raise Refused(s.lineno, "this del is not supported yet")
                if t.attr not in getattr(c.node, "late", ()):
                    raise Again(t, f"late:{c.name}.{t.attr}")
                t.fld = self.field(t, b, True)
                self.ob(t, "late", False, "AttributeError", f"{ast.unparse(t)} has been set")
                continue
            if not isinstance(t, ast.Subscript):
                raise Refused(s.lineno, "this del is not supported yet")
            b = self.ev(t.value)
            if isinstance(t.slice, ast.Slice) and any(k.startswith("obj:") and "del_slice_" in b.p(k).cls.methods for k in b.kinds):
                if not hasattr(t, "bounds"):
                    t.bounds = [x or ast.copy_location(ast.Constant(None), t) for x in (t.slice.lower, t.slice.upper, t.slice.step)]
                for x in t.bounds:
                    self.ev(x)
                t.own = self.dunder(t, t.value, b, "del_slice_", t.bounds) is not None
            else:
                t.own = self.dunder(t, t.value, b, "__delitem__", [t.slice]) is not None
            if t.own:
                continue
            b = self.only(t.value, b, {"list", "dict"} if isinstance(t.slice, ast.Slice) else {"list", "dict", "deque"}, "del")
            if b.kinds == {"list", "dict"} and not isinstance(t.slice, ast.Slice) and "str" in (k := self.ev(t.slice).kinds):
                # As in setitem: a list has no index of these types, or the program stops.
                b = self.only(t.value, b, {"dict"}, "del")
                if not k <= {"str", "tuple", "float", "none"}:
                    t.value.nar_exc, t.value.nar_msg = "-1", "del on what may be a list or a dictionary is not supported here by the experiment"
            if len(b.kinds) > 1:
                raise Refused(s.lineno, f"{ast.unparse(t.value)} may be a list or a dict, and del needs to know which")
            k = next(iter(b.kinds))
            p, t.k = b.p(k), k
            if isinstance(t.slice, ast.Slice):
                self.slice_parts(t.slice)
                p = resized(p)
            elif k == "dict":
                flow(self.ev(t.slice), p.k)
                c, kt = self.cont(t.value), self.term(t.slice)
                self.ob(t, "key", c and kt and ("in", kt, c) in self.st.f, "KeyError", f"{ast.unparse(t.slice)} is a key of {ast.unparse(t.value)}")
            else:
                p = resized(p)
                self.only(t.slice, self.ev(t.slice), {"int", "bool"}, "list index")
                self.ob(t, "index", self.in_range(t.value, t.slice), "IndexError", f"{ast.unparse(t.slice)} is a valid index of {ast.unparse(t.value)}")
            self.mutate(p, "any")
        return self.st


def shape(f):
    """How many arguments a function value needs, how many it names, whether it takes more, and the default values."""
    node = f.node
    optional = getattr(node, "optional", None) or node.args.defaults
    n = len(f.params) - bool(getattr(node, "rest", False)) - len(node.args.kwonlyargs)
    return n - len(optional), n, getattr(node, "rest", False), optional


def alone(code):
    """A comparison whose C++ computes both sides itself."""
    f = lambda p, q: code()
    f.alone = True
    return f


class FormatCases(ast.Call):
    """format(x) where x has one of several types."""


class IsSet(ast.Call):
    """Has the attribute that func names been set on the object args[0]?"""


class Open(Exception):
    """A placeholder stands for an object where the value inside it is needed."""
    def __init__(self, slot):
        self.slot = slot


class Slot(ast.Name):
    """A placeholder argument whose type is already known. Copies follow the first one."""
    d = first = None

    @property
    def fixed(self):
        return self.first.fixed if self.first is not None else self.known

    @fixed.setter
    def fixed(self, t):
        self.known = t
