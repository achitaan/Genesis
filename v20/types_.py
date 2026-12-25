"""Types for the Genesis 2 experiment: sets of possible kinds plus shared container payloads."""
import ast
import itertools
import re

ORDER = ["none", "bool", "int", "float", "str", "list", "tuple", "dict", "set", "deque", "iter", "range", "func", "exc", "dec", "frac", "pat", "match", "date", "dtm", "delta", "cls"]
TIMES = {"date", "dtm", "delta"}
EXACT = {"dec", "frac"}
NUM = {"bool", "int", "float"} | EXACT
changes = 0


trace = None


def bump():
    global changes
    if trace is not None:
        import traceback
        trace.append([x.lineno for x in traceback.extract_stack()[-9:-1]])
    changes += 1


class Refused(Exception):
    def __init__(self, line, msg, file=None):
        super().__init__(msg)
        self.line, self.msg, self.file = line, msg, file  # file: only for lines that are not those of the joined program


# Said where values of several types meet in one variable, because the line where that shows is seldom the one that causes it.
MIXED = ("If it only ever holds one of these, then values of different types were mixed on their way to it, "
         "for example in f(*values), in a list of different things or in a call through a table; pass that value separately there")


def why(kind):
    if kind.startswith("late:"):
        return f"{kind[5:]} may not have been set yet where it is read here, for example in an object that is made without __init__ or filled with setattr; that is not supported"
    return f"{kind} is not supported here"


class Again(Refused):
    """The types show that a call must be written out in another way: start again, knowing that."""
    def __init__(self, e, kind):
        super().__init__(e.lineno, why(kind))
        self.hint = kind, *place(e)


class Late(Refused):
    """Like Again, for a hint that needs every type to be known."""
    def __init__(self, e, make, why="this call is not supported yet"):
        super().__init__(e.lineno, why)
        self.make = make


def place(e):
    """Where an expression stands in the source, told apart from its first part."""
    return type(e).__name__, e.lineno, e.col_offset, getattr(e, "end_col_offset", None)


class Names(tuple):
    """Field names of a named tuple, together with its class."""
    def __new__(cls, names, owner=None):
        self = super().__new__(cls, names)
        self.owner = owner
        return self

    def __eq__(self, other):
        return isinstance(other, Names) and tuple(self) == tuple(other) and self.owner is other.owner

    def __ne__(self, other):
        return not self == other

    __hash__ = tuple.__hash__


class P:
    """Payload of one container kind. Two values that may be the same object share a P."""
    ids = itertools.count()

    def __init__(self, kind):
        self.kind, self.up, self.id = kind, None, next(P.ids)
        self.e = T() if kind in ("list", "set", "deque", "iter", "tuple", "func") else None
        self.k, self.vals = (T(), T()) if kind == "dict" else (None, None)
        self.keys, self.open = {}, False  # kinds stored under each constant key, unless other code may store there
        self.shape = None      # list literal with one type per position
        self.items = None      # fixed-length tuple
        self.n = None          # known length, while nothing resizes the list
        self.varies = False    # no single length, for good
        self.params, self.ret, self.fs = [], None, set()
        self.any = False       # function: may take different numbers of arguments; e is the type of any argument
        self.modes = set()     # dict: "default", "counter"
        self.cls = None
        self.names = None      # field names of a named tuple
        self.lost = False      # it may be a named tuple or a plain one, which prints differently

    def find(self):
        p = self
        while p.up:
            p = p.up
        return p

    @property
    def v(self):
        """The value type of a dict, for code that may store anything of that type."""
        if not self.open and self.vals is not None:
            self.open = True
            bump()
        return self.vals

    def store(self, key, t):
        """Record that a value of type t is stored under a constant key."""
        flow(t, self.vals)
        if not self.keys.get(key, frozenset()) >= t.kinds:
            self.keys[key] = self.keys.get(key, frozenset()) | t.kinds
            bump()

    def load(self, key):
        p = self.find()
        if p.open or key not in p.keys or p.modes or p.keys[key] >= p.vals.kinds:
            return p.vals
        return p.vals.view(p.keys[key])


class T:
    def __init__(self, *kinds):
        self.up, self.ks = None, {k: None for k in kinds}

    def find(self):
        t = self
        while t.up:
            t = t.up
        return t

    @property
    def kinds(self):
        return frozenset(self.find().ks)

    def p(self, kind):
        q = self.find().ks[kind]
        return q.find()

    def view(self, kinds):
        t = T()
        t.ks = {k: p for k, p in self.find().ks.items() if k in kinds}
        return t


def of(kind, p):
    t = T()
    t.ks[kind] = p
    return t


def collapse(p):
    """Give a list or tuple one element type instead of one per position."""
    p = p.find()
    if p.shape is not None:
        items, p.shape = p.shape, None
        bump()
        for t in items:
            merge(p.e, t)
    if p.items is not None:
        items, p.items = p.items, None
        bump()
        for t in items:
            flow(t, p.e)
    return p


def resized(p):
    p = collapse(p)
    p.varies = True
    if p.n is not None:
        p.n = None
        bump()
    return p


def unify(p, q):
    p, q = p.find(), q.find()
    if p is q:
        return
    assert p.kind == q.kind
    if p.kind == "tuple":
        if p.items is None or q.items is None or len(p.items) != len(q.items):
            collapse(p), collapse(q)
    if (p.shape is None) != (q.shape is None) or (p.shape is not None and len(p.shape) != len(q.shape)):
        collapse(p), collapse(q)
    p, q = p.find(), q.find()
    if p is q:
        return
    bump()
    p.up = q
    q.varies |= p.varies or None not in (p.n, q.n) and p.n != q.n
    if p.n != q.n:
        q.n = None
    q.lost |= p.lost or p.names != q.names
    if p.names != q.names:
        q.names = None
    q.modes |= p.modes
    q.fs |= p.fs
    if p.shape is not None:
        for a, b in zip(p.shape, q.shape):
            merge(a, b)
    elif p.items is not None:
        for a, b in zip(p.items, q.items):
            merge(a, b)
    elif p.e:
        merge(p.e, q.e)
    if p.k:
        merge(p.k, q.k)
        if p.open and not q.open:
            q.open = True
        for key, ks in p.keys.items():
            q.keys[key] = q.keys.get(key, frozenset()) | ks
        merge(p.vals, q.vals)
    if p.ret:
        if p.any or q.any or len(p.params) != len(q.params):
            loose(q)
            for a in p.params:
                flow(a, q.e)
        for a, b in zip(p.params, q.params):
            merge(a, b)
        merge(p.ret, q.ret)


def loose(p):
    """Let a function type hold functions with different parameters. A call then passes a list of arguments."""
    p = p.find()
    if not p.any:
        p.any = True
        for a in p.params:
            flow(a, p.e)
        p.params = []
        bump()
    return p


def merge(a, b):
    a, b = a.find(), b.find()
    if a is b:
        return
    bump()
    a.up = b
    for k, p in list(a.ks.items()):
        b = b.find()  # which an earlier step can have merged into another type
        if k not in b.ks:
            b.ks[k] = p
        elif p is not None:
            unify(p, b.ks[k])


def tuple_parent(t):
    """The outermost type that t is nested in, once tuples nest too deeply to be finite."""
    chain, x = [], t
    while x is not None and len(chain) < 99:
        x = x.find()
        if x in chain:
            break
        chain.append(x)
        x = getattr(x, "inside", None)
    return chain if len(chain) > DEPTH else None


DEPTH = 5
folding = False  # Whether infer.run calls fold, for programs whose types keep growing.
shown = {}  # the __name__ of a decorated function, where it is the name of the wrapper
flowing = set()


def flow(src, dst):
    src, dst = src.find(), dst.find()
    if src is dst or (src, dst) in flowing:
        return
    flowing.add((src, dst))
    try:
        flow_(src, dst)
    finally:
        flowing.discard((src, dst))


def flow_(src, dst):
    for k, p in list(src.ks.items()):
        dst = dst.find()
        if k == "cls" and k in dst.ks:
            q = dst.ks[k].find()
            if not p.find().fs <= q.fs:
                q.fs |= p.find().fs
                bump()
        elif k == "cls":
            q = dst.ks[k] = P("cls")
            q.fs |= p.find().fs
            bump()
        elif k == "tuple":
            p = p.find()
            if k not in dst.ks:
                chain = tuple_parent(dst)
                if chain and "tuple" in chain[-1].ks:
                    # A tuple built recursively: every level gets one type, which contains itself.
                    top = chain[-1]
                    merge(collapse(top.p("tuple")).e, top)
                    for x in chain:
                        x = x.find()
                        if x is not top.find():
                            if "tuple" in x.ks:
                                collapse(x.p("tuple"))
                            merge(x, top)
                    top = top.find()
                    flow(src, top)
                    continue
                if p.items is None and (loops(src) or loops(src, dst)):
                    dst.ks[k] = p
                    bump()
                    continue
                q = P("tuple")
                if p.items is not None:
                    q.items, q.names = [T() for _ in p.items], p.names
                    for t in q.items:
                        t.inside = dst
                dst.ks[k] = q
                bump()
            q = dst.ks[k].find()
            if p is q:
                continue
            if (p.lost or p.names != q.names) and not q.lost:
                q.names, q.lost = None, True
                bump()
            if q.items is not None and p.items is not None and len(p.items) == len(q.items):
                for a, b in zip(p.items, q.items):
                    flow(a, b)
            else:
                q = collapse(q)
                for a in (p.items if p.items is not None else [p.e]):
                    flow(a, q.e)
        elif k not in dst.ks:
            dst.ks[k] = p
            bump()
        elif p is not None:
            unify(p, dst.ks[k])


aligning = set()


def align(a, b):
    """Make containers in two compared values share one representation."""
    for k in a.kinds & b.kinds:
        if k == "tuple":
            p, q = a.p(k), b.p(k)
            if p is q or (p, q) in aligning:
                continue
            aligning.add((p, q))
            if p.items is not None and q.items is not None:
                for x, y in zip(p.items, q.items):
                    align(x, y)
            else:
                x, y = collapse(p).e, collapse(q).e
                flow(x, y), flow(y, x)
                align(x, y)
            aligning.discard((p, q))
        elif a.find().ks[k] is not None and not k.startswith("obj"):
            unify(a.p(k), b.p(k))


named = {}  # types that contain themselves, and the C++ structures that stand for them


def inner(p):
    p = p.find()
    return [t.find() for t in ([p.e] if p.e is not None else []) + [x for x in (p.k, p.vals, p.ret) if x is not None] + (p.items or []) + (p.shape or []) + p.params]


def loops(t, end=None):
    """Does a value of type t contain values of type t, or of type end?"""
    end = end or t
    seen, todo = set(), [t]
    while todo:
        for k, p in todo.pop().ks.items():
            if p is None or k.startswith("obj:"):
                continue
            for x in inner(p):
                if x is end:
                    return True
                if x not in seen:
                    seen.add(x)
                    todo.append(x)
    return False


def depth(roots, most=60):
    """How deeply tuples nest, up to a limit."""
    seen, best = set(), 0

    def visit(t, n, above):
        nonlocal best
        t = t.find()
        n += "tuple" in t.ks
        best = max(best, n)
        if t in above or (t, n) in seen or n > most:
            return
        seen.add((t, n))
        for k, p in t.ks.items():
            for x in inner(p) if p is not None and not k.startswith("obj:") else ():
                visit(x, n, above | {t})
    for t in roots:
        visit(t, 0, frozenset())
    return best


def fold(roots, deep=4):
    """Make types finite: where tuples nest more than `deep` levels, one type stands for all the levels."""
    done = {}  # how many levels of tuples there are below each type

    def look(t):
        p = t.find().p("tuple").find()
        return frozenset(t.find().ks), None if p.items is None else tuple(frozenset(x.find().ks) for x in p.items)

    def visit(t, above):
        """Whether something was merged; the search then starts again."""
        t = t.find()
        if t in above:
            return False
        holders = [x for x in above if "tuple" in x.ks]
        if t in done and len(holders) + done[t] <= deep:
            return False
        if "tuple" in t.ks:
            if len(holders) >= deep:
                # A pair that only holds the type at its first level is left alone.
                levels = [*holders, t]
                looks = [look(x) for x in levels]
                first = next((i for i, x in enumerate(looks) if x in looks[i + 1:]), 0)
                top = levels[first]
                for x in levels[first + 1:]:
                    collapse(top.find().p("tuple")), collapse(x.find().p("tuple"))
                    merge(x, top)
                return True
        below = 0
        for k, p in list(t.ks.items()):
            for x in inner(p) if p is not None and not k.startswith("obj:") else ():
                if visit(x, above + [t]):
                    return True
                below = max(below, done.get(x.find(), 0))
        done[t] = below + ("tuple" in t.ks)
        return False

    for t in roots:
        while visit(t, []):
            done.clear()


def ctype(t, busy=()):
    t = t.find()
    if t not in named and loops(t):
        named[t] = None
        named[t] = body(t)
    return f"R_{list(named).index(t)}$" if t in named else body(t)


def alike():
    """Types that contain themselves and have the same shape are one type in C++: the name to use for each of them."""
    names = [f"R_{i}$" for i in range(len(named))]
    bodies = list(named.values())
    group = dict.fromkeys(names, 0)
    while True:
        shapes = {}
        new = {n: shapes.setdefault((group[n], re.sub(r"R_\d+\$", lambda m: f"<{group[m[0]]}>", b)), len(shapes)) for n, b in zip(names, bodies)}
        if len(set(new.values())) == len(set(group.values())):
            break
        group = new
    first = {}
    return {n: first.setdefault(group[n], n) for n in names}


def merged(code):
    """The program with one name for types of the same shape."""
    use = alike()
    return re.sub(r"R_\d+\$", lambda m: use.get(m[0], m[0]), code) if any(k != v for k, v in use.items()) else code


def body(t):
    out = [ckind(k, t.ks[k] and t.ks[k].find(), ()) for k in sorted(t.ks, key=lambda k: ORDER.index(k) if k in ORDER else 99)]
    if not out:
        return "None"
    return out[0] if len(out) == 1 else f"Un<{', '.join(out)}>"


def structures():
    """C++ for the types that contain themselves."""
    use = alike()
    names = {t: f"R_{i}$" for i, t in enumerate(named)}
    kept = {t: b for t, b in named.items() if use[names[t]] == names[t]}
    out = [f"struct {names[t]};" for t in kept]
    for t, b in kept.items():
        n = names[t]
        if not b.startswith("Un<"):
            out.append(f"template <> struct base_of<{n}> {{ using type = {b}; }};")
        out.append(f"template <> struct is_un<{n}> : std::true_type {{}}; template <class Y> struct in_un<Y, {n}> : in_un<Y, {b}> {{}};" + f" template <> struct un_of<{n}> {{ using type = {b}; }};" if b.startswith("Un<") else f"template <> struct is_ref<{n}> : std::true_type {{}};" if b.startswith("Ref<") else f"template <> struct is_vt<{n}> : std::true_type {{}};")
    def held(b):
        """Named types that are stored inside b, and not behind a reference."""
        todo, depth, i, found = [], 0, 0, set()
        while i < len(b):
            m = re.compile(r"(Ref|Vt|std::function)<|R_\d+\$|[<>]").match(b, i)
            if not m:
                i += 1
                continue
            i = m.end()
            if m[0][-1] == "<":
                todo.append(depth)
                depth += m[1] is not None
            elif m[0] == ">" and todo:
                depth = todo.pop()
            elif not depth and m[0] != ">":
                found.add(m[0])
        return found
    order, left = [], list(kept)
    while left:
        ready = [t for t in left if not {use[x] for x in held(named[t])} & {names[x] for x in left}] or left[:1]
        order += ready
        left = [t for t in left if t not in ready]
    for t in order:
        b = named[t]
        n = names[t]
        out.append(f"struct {n} : {b} {{ using Base = {b}; {n}() {{}} {n}(const Base &x) : Base(x) {{}} " + (f"template <class Y> requires(in_un<D<Y>, {b}>::value) {n}(Y &&y) : Base{{std::forward<Y>(y)}} {{}} " if b.startswith("Un<") else "") + "};")
    return out


def ckind(k, p, busy=()):
    simple = {"none": "None", "bool": "Bool", "int": "Int", "float": "double", "str": "Str", "range": "RangeCur", "exc": "PyErr", "dec": "Dec", "frac": "Frac", "pat": "RxP", "match": "Ref<Mo>", "date": "Date", "dtm": "Dtm", "delta": "Delta", "cls": "Cls"}
    if k in simple:
        return simple[k]
    c = lambda t: ctype(t, busy)
    if k == "list":
        return f"Ref<Rec<{', '.join(map(c, p.shape))}>>" if p.shape is not None else f"Ref<List<{c(p.e)}>>"
    if k == "tuple":
        return f"Tup<{', '.join(map(c, p.items))}>" if p.items is not None else f"Vt<{c(p.e)}>"
    if k == "dict":
        return f"Ref<Dict<{c(p.k)}, {c(p.vals)}>>"
    if k == "func" and p.any:
        return f"Fn<{c(p.ret)}(const Vec<{c(p.e)}>&, int)>"
    if k == "func":
        return f"Fn<{c(p.ret)}({', '.join(map(c, p.params))})>"
    if k.startswith("obj:"):
        return f"Ref<O_{k[4:]}>"
    return f"Ref<{ {'set': 'Set', 'deque': 'Deque', 'iter': 'Iter'}[k]}<{c(p.e)}>>"


def again(x):
    """A second copy of an expression, or of a list of them, that refers to the same variables."""
    if any(isinstance(y, (ast.Lambda, ast.NamedExpr)) for z in (x if isinstance(x, list) else [x]) if isinstance(z, ast.AST) for y in ast.walk(z)):
        return x
    if isinstance(x, list):
        return [again(y) for y in x]
    if not isinstance(x, ast.AST):
        return x
    y = type(x)(**{f: again(v) for f, v in ast.iter_fields(x)})
    if "lineno" in x._attributes:
        ast.copy_location(y, x)
    for k in ("d", "id"):
        if hasattr(x, k):
            setattr(y, k, getattr(x, k))
    if type(x).__name__ == "Slot":
        y.first = x if x.first is None else x.first
    elif hasattr(x, "fixed"):
        y.fixed = x.fixed
    return y


def kept(code):
    """A C++ function that runs later than the statement around it: temporaries of that statement are copied into it."""
    names = set(re.findall(r"\b[kq]\d+_\d+\b", code)) - set(re.findall(r"\bauto ([kq]\d+_\d+)\b", code))
    return code.replace("[&]", f"[&, {', '.join(sorted(names))}]", 1) if names and code.startswith("[&]") else code
