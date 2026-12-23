"""What is known at one program point: possible kinds, difference bounds and simple facts."""
import ast

INF = float("inf")


class Terms:
    """A term names a value that stays put until one of its variables or containers changes."""

    def __init__(self):
        self.info = {"0": (frozenset(), frozenset(), None)}

    def add(self, key, vs, reads, subject=None):
        self.info[key] = (frozenset(vs), frozenset(reads), subject)
        return key


class State:
    def __init__(self, terms):
        self.terms = terms
        self.kinds, self.unbound, self.d, self.f = {}, set(), {}, set()

    def copy(self):
        s = State(self.terms)
        s.kinds, s.unbound, s.d, s.f = dict(self.kinds), set(self.unbound), dict(self.d), set(self.f)
        return s

    def become(self, o):
        self.kinds, self.unbound, self.d, self.f = o.kinds, o.unbound, o.d, o.f

    def same(self, o):
        return self.kinds == o.kinds and self.unbound == o.unbound and self.d == o.d and self.f == o.f

    # ----- bounds: d[a, b] = c means a - b <= c -----
    def bound(self, a, b, extra=()):
        """Least c with a - b <= c that follows from the known bounds."""
        if a == b:
            return 0
        best, todo = {a: 0}, [a]
        edges = {}
        for (x, y), c in list(self.d.items()) + list(extra):
            edges.setdefault(x, []).append((y, c))
        for t in list(edges) + [y for x, y in self.d] + [a, b]:
            if t.startswith("len("):
                edges.setdefault("0", []).append((t, 0))
                n = self.terms.info[t][2]
                n = n.find().n if n else None
                if n is not None:
                    edges["0"].append((t, -n))
                    edges.setdefault(t, []).append(("0", n))
        steps = 0
        while todo and steps < 400:
            steps += 1
            x = todo.pop(0)
            for y, c in edges.get(x, ()):
                if best[x] + c < best.get(y, INF):
                    best[y] = best[x] + c
                    todo.append(y)
        return best.get(b, INF)

    def add(self, a, b, c):
        if a != b and c < self.d.get((a, b), INF):
            self.d[a, b] = c

    def range(self, t, c=0):
        lo, hi = -self.bound("0", t), self.bound(t, "0")
        return lo + c, hi + c

    # ----- forgetting -----
    def _drop(self, dead):
        self.d = {k: c for k, c in self.d.items() if not (dead(k[0]) or dead(k[1]))}
        self.f = {f for f in self.f if not any(dead(t) for t in f[1:] if t)}

    def kill_var(self, v):
        info = self.terms.info
        self._drop(lambda t: v in info[t][0])

    def kill_p(self, p, mode):
        """mode: grow (nothing is removed), set (length and keys keep), any."""
        info = self.terms.info

        def dead(t):
            _, reads, subject = info[t]
            if any(r.find() is p for r in reads):
                return True
            return subject is not None and subject.find() is p and (mode == "any" or (mode == "grow" and t.startswith("len(")))
        if mode == "grow":
            keep = {}
            for (a, b), c in self.d.items():
                x, y = info[a][2], info[b][2]
                # Growing keeps lower bounds on the length: 0 - len <= c.
                if b.startswith("len(") and y and y.find() is p and not dead(a) and not any(r.find() is p for r in info[b][1]):
                    keep[a, b] = c
            self._drop(dead)
            self.d.update(keep)
        else:
            self._drop(dead)


def join(a, b):
    if a is None or b is None:
        return (a or b) and (a or b).copy()
    s = State(a.terms)
    s.unbound = a.unbound | b.unbound
    for v in a.kinds.keys() | b.kinds.keys():
        x, y = a.kinds.get(v), b.kinds.get(v)
        if x is not None and y is not None:
            s.kinds[v] = x | y
        elif v in a.unbound or v in b.unbound:
            s.kinds[v] = x or y
    s.f = a.f & b.f
    if a.d == b.d:
        s.d = dict(a.d)
    else:
        for (x, y) in a.d.keys() | b.d.keys():
            c = max(a.bound(x, y), b.bound(x, y))
            if c < INF:
                s.d[x, y] = c
    return s


def const_int(e):
    if isinstance(e, ast.Constant) and type(e.value) is int:
        return e.value
    if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.USub):
        c = const_int(e.operand)
        return None if c is None else -c
    if isinstance(e, ast.BinOp) and isinstance(e.op, (ast.Pow, ast.Mult, ast.Add, ast.Sub)):
        a, b = const_int(e.left), const_int(e.right)
        if a is not None and b is not None and abs(a) < 10**40 and 0 <= b < 200:
            return {ast.Pow: a**b if isinstance(e.op, ast.Pow) else 0, ast.Mult: a * b, ast.Add: a + b, ast.Sub: a - b}[type(e.op)]
    return None
