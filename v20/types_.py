"""Types for the Genesis 2 experiment: sets of possible kinds plus shared container payloads."""
import itertools

ORDER = ["none", "bool", "int", "float", "str", "list", "tuple", "dict", "set", "deque", "iter", "range", "func", "exc", "dec", "frac", "pat", "match", "date", "dtm", "delta"]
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
    def __init__(self, line, msg):
        super().__init__(msg)
        self.line, self.msg = line, msg


class P:
    """Payload of one container kind. Two values that may be the same object share a P."""
    ids = itertools.count()

    def __init__(self, kind):
        self.kind, self.up, self.id = kind, None, next(P.ids)
        self.e = T() if kind in ("list", "set", "deque", "iter", "tuple") else None
        self.k, self.v = (T(), T()) if kind == "dict" else (None, None)
        self.shape = None      # list literal with one type per position
        self.items = None      # fixed-length tuple
        self.n = None          # known length, while nothing resizes the list
        self.params, self.ret, self.fs = [], None, set()
        self.modes = set()     # dict: "default", "counter"
        self.cls = None
        self.names = None      # field names of a named tuple

    def find(self):
        p = self
        while p.up:
            p = p.up
        return p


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
    if p.n != q.n:
        q.n = None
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
        merge(p.v, q.v)
    if p.ret:
        if len(p.params) != len(q.params):
            raise Refused(0, "functions with different parameter counts share a variable")
        for a, b in zip(p.params, q.params):
            merge(a, b)
        merge(p.ret, q.ret)


def merge(a, b):
    a, b = a.find(), b.find()
    if a is b:
        return
    bump()
    a.up = b
    for k, p in a.ks.items():
        if k not in b.ks:
            b.ks[k] = p
        elif p is not None:
            unify(p, b.ks[k])


def flow(src, dst):
    src, dst = src.find(), dst.find()
    if src is dst:
        return
    for k, p in list(src.ks.items()):
        if k == "tuple":
            p = p.find()
            if k not in dst.ks:
                q = P("tuple")
                if p.items is not None:
                    q.items, q.names = [T() for _ in p.items], p.names
                dst.ks[k] = q
                bump()
            q = dst.ks[k].find()
            if p is q:
                continue
            if p.names != q.names and q.names is not None:
                q.names = None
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


def align(a, b):
    """Make containers in two compared values share one representation."""
    for k in a.kinds & b.kinds:
        if k == "tuple":
            p, q = a.p(k), b.p(k)
            if p.items is not None and q.items is not None:
                for x, y in zip(p.items, q.items):
                    align(x, y)
            else:
                m = T()
                flow(a.view({k}), m), flow(b.view({k}), m)
                align(collapse(p).e, collapse(q).e)
        elif a.find().ks[k] is not None and not k.startswith("obj"):
            unify(a.p(k), b.p(k))


def ctype(t, busy=()):
    t = t.find()
    if t in busy:
        raise Refused(0, "a container that can hold itself is not supported yet")
    busy = busy + (t,)
    out = [ckind(k, t.ks[k] and t.ks[k].find(), busy) for k in sorted(t.ks, key=lambda k: ORDER.index(k) if k in ORDER else 99)]
    if not out:
        return "None"
    return out[0] if len(out) == 1 else f"Un<{', '.join(out)}>"


def ckind(k, p, busy=()):
    simple = {"none": "None", "bool": "Bool", "int": "Int", "float": "double", "str": "Str", "range": "RangeCur", "exc": "PyErr", "dec": "Dec", "frac": "Frac", "pat": "RxP", "match": "Ref<Mo>", "date": "Date", "dtm": "Dtm", "delta": "Delta"}
    if k in simple:
        return simple[k]
    c = lambda t: ctype(t, busy)
    if k == "list":
        return f"Ref<Rec<{', '.join(map(c, p.shape))}>>" if p.shape is not None else f"Ref<List<{c(p.e)}>>"
    if k == "tuple":
        return f"Tup<{', '.join(map(c, p.items))}>" if p.items is not None else f"Vt<{c(p.e)}>"
    if k == "dict":
        return f"Ref<Dict<{c(p.k)}, {c(p.v)}>>"
    if k == "func":
        return f"Fn<{c(p.ret)}({', '.join(map(c, p.params))})>"
    if k.startswith("obj:"):
        return f"Ref<O_{k[4:]}>"
    return f"Ref<{ {'set': 'Set', 'deque': 'Deque', 'iter': 'Iter'}[k]}<{c(p.e)}>>"
