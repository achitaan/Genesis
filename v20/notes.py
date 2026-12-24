"""What parameter annotations rule out.

A table of functions is often called with a list of values of several types: handler(state, *args). Then every
parameter of every handler could be given every type in that list. The annotation says which one is meant. The compiler
believes it for such calls only, and the program checks it at run time: another value ends the program with exit
code 70, since from there on the compiled program could not do what Python does.
"""
import ast

ALL = {"int", "float", "bool", "str", "bytes", "list", "dict", "set", "tuple", "deque", "func", "obj", "date", "dtm", "delta", "dec", "frac"}
MEANS = {"int": {"int", "bool"}, "float": {"float", "int", "bool"}, "bool": {"bool"}, "str": {"str"},
         "list": {"list"}, "List": {"list"}, "dict": {"dict"}, "Dict": {"dict"}, "set": {"set"}, "Set": {"set"}, "frozenset": {"set"},
         "tuple": {"tuple", "obj"}, "Tuple": {"tuple", "obj"}, "None": set()}
IMPORTED = {"datetime.date": {"date", "dtm"}, "datetime.datetime": {"dtm"}, "datetime.timedelta": {"delta"}, "decimal.Decimal": {"dec"}, "fractions.Fraction": {"frac"}}


def names(tree):
    """The module's own classes and type aliases; other names that it assigns or imports mean nothing here."""
    out = {}
    for s in tree.body:
        if isinstance(s, ast.ClassDef):
            plain = all(isinstance(b, ast.Name) and isinstance(out.get(b.id), set) or ast.unparse(b) in ("ABC", "object") for b in s.bases)
            out[s.name] = {"obj:" + s.name} if plain and not s.keywords else {"obj", "tuple"} if [ast.unparse(b) for b in s.bases] == ["NamedTuple"] else None
        elif isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
            out[s.targets[0].id] = s.value
        elif isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name):
            out[s.target.id] = s.value if ast.unparse(s.annotation).endswith("TypeAlias") else None
        elif isinstance(s, ast.ImportFrom):
            out.update({a.asname or a.name: IMPORTED[f"{s.module}.{a.name}"] for a in s.names if f"{s.module}.{a.name}" in IMPORTED})
        elif type(s).__name__ == "TypeAlias":
            out[s.name.id] = s.value
    return out


def means(x, known, deep=0):
    """The kinds of value that the annotation x allows, or None when it does not say."""
    if deep > 9 or x is None:
        return None
    again = lambda y: means(y, known, deep + 1)
    if isinstance(x, ast.Constant):
        if x.value is None:
            return set()
        try:
            return again(ast.parse(x.value, mode="eval").body) if isinstance(x.value, str) else None
        except SyntaxError:
            return None
    if isinstance(x, ast.Name):
        if x.id in known:
            y = known[x.id]
            return y if y is None or isinstance(y, set) else again(y)
        return MEANS.get(x.id)
    if isinstance(x, ast.BinOp) and isinstance(x.op, ast.BitOr):
        a, b = again(x.left), again(x.right)
        return None if a is None or b is None else a | b
    if isinstance(x, ast.Subscript) and isinstance(x.value, ast.Name):
        if x.value.id in ("Optional", "Union"):
            parts = [again(y) for y in (x.slice.elts if isinstance(x.slice, ast.Tuple) else [x.slice])]
            return None if None in parts else set().union(*parts)
        if x.value.id not in known:
            return MEANS.get(x.value.id)
    return None


def mark(tree):
    """Give each annotated parameter the kinds that its annotation rules out."""
    known, up = names(tree), {}
    for s in tree.body:
        if isinstance(s, ast.ClassDef) and known.get(s.name) == {"obj:" + s.name}:
            up[s.name] = {"obj:" + s.name}.union(*(up.get(ast.unparse(b), ()) for b in s.bases))
    for f in ast.walk(tree):
        if isinstance(f, ast.FunctionDef):
            for a in f.args.posonlyargs + f.args.args + [f.args.vararg] * bool(f.args.vararg):
                kinds = means(a.annotation, known)
                if kinds:
                    # An object of a derived class is an object of its base class.
                    objects = {"obj:" + c for c in up if not up[c] & kinds} if "obj" not in kinds else set()
                    a.never = frozenset(ALL - kinds - ({"obj"} if any(k.startswith("obj:") for k in kinds) else set()) | objects)


def spread(tree):
    """A lambda that only calls a function takes over what is known about that function's parameters."""
    found = {}
    for c in ast.walk(tree):
        for f in getattr(c, "body", None) if isinstance(getattr(c, "body", None), list) else []:
            if isinstance(f, ast.FunctionDef):
                found.setdefault(f.name, []).append([getattr(a, "never", None) for a in f.args.posonlyargs + f.args.args][isinstance(c, ast.ClassDef):] + [("*", getattr(f.args.vararg, "never", None))] * bool(f.args.vararg))
    for f in ast.walk(tree):
        call = f.body if isinstance(f, ast.Lambda) else f.body[0].value if isinstance(f, ast.FunctionDef) and f.name == "call_" and isinstance(f.body[0], ast.Return) else None
        if not isinstance(call, ast.Call):
            continue
        those = found.get(getattr(call.func, "attr", getattr(call.func, "id", None)), [])
        mine = {a.arg: a for a in f.args.args + [f.args.vararg] * bool(f.args.vararg)}
        for i, x in enumerate(call.args):
            says = {t[i] if i < len(t) else None for t in those}
            if len(says) != 1 or not (one := next(iter(says))):
                break
            if isinstance(x, ast.Starred) != isinstance(one, tuple):
                break
            if isinstance(x, ast.Starred):
                x, one = x.value, one[1]
            if isinstance(x, ast.Name) and x.id in mine and one:
                mine[x.id].never = one
    return tree


def rules_out(f, i, t):
    """The kinds in t that the annotation of parameter i of f rules out, if it leaves any."""
    a = [*f.node.args.posonlyargs, *f.node.args.args, *([f.node.args.vararg] if f.node.args.vararg else [])]
    never = getattr(a[i], "never", None) if i < len(a) else None
    out = {k for k in t.kinds if k in never or k.split(":")[0] in never} if never else set()
    return out if len(out) < len(t.kinds) else set()
