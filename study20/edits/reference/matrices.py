from fractions import Fraction as F
from math import gcd
import re
import sys


class Bad(Exception):
    def __init__(self, text, line=None):
        super().__init__(text)
        self.text, self.line = text, line


def num(low, high):
    def check(field):
        if not (field.isdigit() and low <= int(field) <= high):
            raise ValueError
        return int(field)
    return check


def word(*choices):
    def check(field):
        if field not in choices:
            raise ValueError
        return field
    return check


def fields_of(form, rest):
    """form: list of checkers; a list in the last place means one or more; None: anything."""
    least = len(form)
    if form and isinstance(form[-1], tuple):
        checker, low, high = form[-1]
        if not least - 1 + low <= len(rest) <= least - 1 + high:
            raise Bad("wrong number of fields")
        checks = form[:-1] + [checker] * (len(rest) - least + 1)
    else:
        if len(rest) != least:
            raise Bad("wrong number of fields")
        checks = form
    out = []
    for check, field in zip(checks, rest):
        try:
            out.append(check(field))
        except ValueError:
            raise Bad("bad field " + field) from None
    return out


def drive(forms, blocks, texts, app):
    """forms: word -> form; blocks: words with a block; texts: words whose handler gets (line, column)."""
    lines = sys.stdin.read().split("\n")
    out = []
    app.out = out
    at = 0
    while at < len(lines):
        number, line = at + 1, lines[at]
        at += 1
        words = line.split()
        if not words or words[0][0] == "#":
            continue
        name = words[0]
        block, closed = [], False
        if name in blocks:
            while at < len(lines):
                inner = lines[at].split()
                at += 1
                if inner == ["end"]:
                    closed = True
                    break
                if inner and inner[0][0] != "#":
                    block.append((at, inner))
        mark = len(out)
        try:
            if name in texts:
                if len(words) == 1:
                    raise Bad("wrong number of fields")
                getattr(app, "do_" + name)(line.rstrip(), line.index(name) + len(name))
                continue
            if name not in forms:
                raise Bad("unknown command " + name)
            args = fields_of(forms[name], words[1:])
            if name in blocks:
                if not closed:
                    raise Bad(name + " without end")
                args.append(block)
            app.line = number
            getattr(app, "do_" + name)(*args)
        except Bad as bad:
            del out[mark:]
            out.append("line %d: %s" % (bad.line or number, bad.text))
    if out:
        sys.stdout.write("\n".join(out) + "\n")

ARGS = {"part": "mrchw", "det": "m", "inv": "m", "rank": "m", "trace": "m", "sum": "m", "id": "n", "zero": "nn", "row": "mr", "col": "mc", "minor": "mrc",
        "beside": "mm", "below": "mm"}
SCAN = re.compile(r"\s*(?:([A-Za-z0-9_]+)|([-+*/^'(),;\[\]])|(\S))")
HUGE = 10 ** 40


def name(field):
    if not re.fullmatch("[a-z][a-z0-9_]*", field) or field in ARGS:
        raise ValueError
    return field


def shape(v):
    return "number" if isinstance(v, F) else "%dx%d" % (len(v), len(v[0]))


# ------------------------------------------------------------- reading
class Parser:
    def __init__(self, line, start, stop=()):
        self.toks, self.at = [], 0
        at = start
        while m := SCAN.match(line, at):
            at = m.end()
            text = m.group().strip()
            col = at - len(text) + 1
            if m.group(3):
                raise Bad("column %d: unexpected character %s" % (col, text))
            kind = text
            if m.group(1):
                if text.isdigit():
                    kind = "num"
                    if len(text) > 12:
                        raise Bad("column %d: number too long" % col)
                elif text in ARGS:
                    kind = "func"
                elif re.fullmatch("[a-z][a-z0-9_]*", text):
                    kind = "name"
                else:
                    raise Bad("column %d: bad word %s" % (col, text))
            self.toks.append((kind, text, col))
        self.toks.append(("end", "end", len(line) + 1))
        self.counts = []

    def kind(self):
        return self.toks[self.at][0]

    def take(self, *kinds):
        k, text, col = self.toks[self.at]
        if k not in kinds:
            raise Bad("column %d: unexpected %s" % (col, text))
        self.at += 1
        return text

    def whole(self):
        tree = self.sum()
        self.take("end")
        for col, title, count in sorted(self.counts):
            if count != len(ARGS[title]):
                raise Bad("column %d: %s takes %d values" % (col, title, len(ARGS[title])))
        return tree

    def sum(self):
        left = self.product()
        while self.kind() in ("+", "-"):
            left = (self.take("+", "-"), left, self.product())
        return left

    def product(self):
        left = self.unary()
        while self.kind() in ("*", "/"):
            left = (self.take("*", "/"), left, self.unary())
        return left

    def unary(self):
        if self.kind() == "-":
            self.at += 1
            return ("neg", self.unary())
        left = self.postfix()
        if self.kind() == "^":
            self.at += 1
            sign = 1
            if self.kind() == "-":
                self.at += 1
                sign = -1
            left = ("^", left, sign * int(self.take("num")))
        return left

    def postfix(self):
        k = self.kind()
        if k == "num":
            tree = ("num", F(int(self.take("num"))))
        elif k == "name":
            tree = ("name", self.take("name"))
        elif k == "(":
            self.at += 1
            tree = self.sum()
            self.take(")")
        elif k == "[":
            self.at += 1
            rows = [[self.sum()]]
            while (sep := self.take(",", ";", "]")) != "]":
                if sep == ";":
                    rows.append([])
                rows[-1].append(self.sum())
            tree = ("list", rows)
        else:
            col = self.toks[self.at][2]
            title = self.take("func")
            self.take("(")
            args = [self.sum()]
            while self.take(",", ")") == ",":
                args.append(self.sum())
            self.counts.append((col, title, len(args)))
            tree = ("call", title, args)
        while self.kind() in ("'", "["):
            if self.take("'", "[") == "'":
                tree = ("'", tree)
                continue
            row = self.sum()
            self.take(",")
            tree = ("entry", [tree, row, self.sum()])
            self.take("]")
        return tree


# ------------------------------------------------------------- calculating
def identity(n):
    return [[F(i == j) for j in range(n)] for i in range(n)]


def times(a, b):
    cols = list(zip(*b))
    return [[sum((x * y for x, y in zip(r, c)), F(0)) for c in cols] for r in a]


def reduce(m, steps=None, width=None):
    """Reduced form and the pivot columns."""
    m = [list(r) for r in m]
    r, pivots = 0, []
    for c in range(width or len(m[0])):
        k = next((i for i in range(r, len(m)) if m[i][c]), None)
        if k is None:
            continue
        if k != r:
            m[k], m[r] = m[r], m[k]
            if steps is not None:
                steps.append("swap rows %d and %d" % (r + 1, k + 1))
        if m[r][c] != 1:
            f = 1 / m[r][c]
            m[r] = [x * f for x in m[r]]
            if steps is not None:
                steps.append("row %d * %s" % (r + 1, f))
        for i in range(len(m)):
            f = m[i][c]
            if i != r and f:
                m[i] = [x - f * y for x, y in zip(m[i], m[r])]
                if steps is not None:
                    steps.append("row %d %s %srow %d" % (i + 1, "-" if f > 0 else "+", "" if abs(f) == 1 else "%s * " % abs(f), r + 1))
        pivots.append(c)
        r += 1
        if r == len(m):
            break
    return m, pivots


def rounded(x, digits):
    """x as a text with so many digits after the point, halves away from 0."""
    size = (2 * abs(x) * 10 ** digits + 1) // 2
    whole, rest = divmod(size, 10 ** digits)
    return "-" * (x < 0 < size) + str(whole) + (".%0*d" % (digits, rest) if digits else "")


def det(m):
    m, out = [list(r) for r in m], F(1)
    for c in range(len(m)):
        k = next((i for i in range(c, len(m)) if m[i][c]), None)
        if k is None:
            return F(0)
        if k != c:
            m[k], m[c] = m[c], m[k]
            out = -out
        out *= m[c][c]
        for i in range(c + 1, len(m)):
            f = m[i][c] / m[c][c]
            if f:
                m[i] = [x - f * y for x, y in zip(m[i], m[c])]
    return out


def inverse(m):
    n = len(m)
    full, pivots = reduce([r + e for r, e in zip(m, identity(n))], width=n)
    if len(pivots) < n:
        raise Bad("matrix has no inverse")
    return [r[n:] for r in full]


def square(v):
    return not isinstance(v, F) and len(v) == len(v[0])


def checked(v):
    for x in [v] if isinstance(v, F) else [x for r in v for x in r]:
        if abs(x.numerator) >= HUGE or x.denominator >= HUGE:
            raise Bad("number too large")
    if not isinstance(v, F) and (len(v) > 12 or len(v[0]) > 12):
        raise Bad("matrix too large")
    return v


class App:
    def __init__(self):
        self.mats = {}
        self.digits = None     # or how many digits after the point are printed
        self.past = []         # for every change the old values of its names, None for no value

    def change(self, new):
        """Gives new values to names, None to drop them."""
        self.past.append({n: self.mats.get(n) for n in new})
        self.replace(new)

    def replace(self, new):
        self.mats.update(new)
        self.mats = {n: v for n, v in self.mats.items() if v is not None}

    def known(self, *names):
        for n in names:
            if n not in self.mats:
                raise Bad("%s is not known" % n)
            if isinstance(self.mats[n], F):
                raise Bad("%s is a number" % n)
        return [self.mats[n] for n in names]

    def value(self, t):
        op = t[0]
        if op == "num":
            return t[1]
        if op == "name":
            if t[1] not in self.mats:
                raise Bad("%s is not known" % t[1])
            return self.mats[t[1]]
        if op == "list":
            rows = []
            for line in t[1]:
                row = []
                for e in line:
                    v = self.value(e)
                    if not isinstance(v, F):
                        raise Bad("[] cannot take " + shape(v))
                    row.append(v)
                rows.append(row)
                if len(row) != len(rows[0]):
                    raise Bad("row %d has %d entries instead of %d" % (len(rows), len(row), len(rows[0])))
            return checked(rows)
        if op == "entry":
            m, r, c = args = [self.value(a) for a in t[1]]
            self.check_args("entry", "mrc", args)
            return m[int(r) - 1][int(c) - 1]
        if op == "call":
            return checked(self.call(t[1], [self.value(a) for a in t[2]]))
        a = self.value(t[1])
        if op == "neg":
            return -a if isinstance(a, F) else [[-x for x in r] for r in a]
        if op == "'":
            if isinstance(a, F):
                raise Bad("' cannot take number")
            return [list(c) for c in zip(*a)]
        if op == "^":
            return checked(self.power(a, t[2]))
        return checked(self.binary(op, a, self.value(t[2])))

    @staticmethod
    def power(a, n):
        if not isinstance(a, F) and not square(a):
            raise Bad("^ cannot take " + shape(a))
        if abs(n) > 100:
            raise Bad("exponent too large")
        if isinstance(a, F):
            if n < 0 and a == 0:
                raise Bad("division by zero")
            return a ** n
        if n < 0:
            a, n = inverse(a), -n
        out = identity(len(a))
        for _ in range(n):
            out = times(out, a)
        return out

    @staticmethod
    def binary(op, a, b):
        na, nb = isinstance(a, F), isinstance(b, F)
        if op in "+-" and shape(a) == shape(b):
            s = 1 if op == "+" else -1
            return a + s * b if na else [[x + s * y for x, y in zip(r, q)] for r, q in zip(a, b)]
        if op == "/" and nb:
            if b == 0:
                raise Bad("division by zero")
            return a / b if na else [[x / b for x in r] for r in a]
        if op == "*":
            if na and nb:
                return a * b
            if na or nb:
                k, m = (a, b) if na else (b, a)
                return [[k * x for x in r] for r in m]
            if len(a[0]) == len(b):
                return times(a, b)
        raise Bad("%s cannot take %s and %s" % (op, shape(a), shape(b)))

    @staticmethod
    def check_args(f, wants, args):
        m = args[0]
        for want, v in zip(wants, args):
            if want == "m":
                if isinstance(v, F) or (f in ("det", "inv", "trace") and not square(v)):
                    raise Bad("%s cannot take %s" % (f, shape(v)))
            else:
                if not isinstance(v, F):
                    raise Bad("%s cannot take %s" % (f, shape(v)))
                most = 12 if want == "n" else len(m) if want in "rh" else len(m[0])
                if want in "hw":
                    most -= args["rchw".index(want) - 1] - 1
                if v.denominator != 1 or not 1 <= v <= most:
                    raise Bad("%s cannot take %s" % (f, v))

    @classmethod
    def call(cls, f, args):
        cls.check_args(f, ARGS[f], args)
        m = args[0]
        n = [int(v) if isinstance(v, F) else 0 for v in args]
        if f == "det":
            return det(m)
        if f == "inv":
            return inverse(m)
        if f == "rank":
            return F(len(reduce(m)[1]))
        if f == "trace":
            return sum((m[i][i] for i in range(len(m))), F(0))
        if f == "sum":
            return sum((x for r in m for x in r), F(0))
        if f == "id":
            return identity(n[0])
        if f == "zero":
            return [[F(0)] * n[1] for _ in range(n[0])]
        if f == "row":
            return [m[n[1] - 1]]
        if f == "col":
            return [[r[n[1] - 1]] for r in m]
        if f == "minor":
            if len(m) == 1 or len(m[0]) == 1:
                raise Bad("minor cannot take " + shape(m))
            return [r[:n[2] - 1] + r[n[2]:] for i, r in enumerate(m) if i != n[1] - 1]
        if f == "part":
            return [r[n[2] - 1:n[2] - 1 + n[4]] for r in m[n[1] - 1:n[1] - 1 + n[3]]]
        a, b = args
        if f == "beside" and len(a) == len(b):
            return [r + q for r, q in zip(a, b)]
        if f == "below" and len(a[0]) == len(b[0]):
            return a + b
        raise Bad("%s cannot take %s and %s" % (f, shape(a), shape(b)))

    # ------------------------------------------------- output
    def text(self, x):
        return str(x) if self.digits is None else rounded(x, self.digits)

    def show(self, v):
        if isinstance(v, F):
            self.out.append(self.text(v))
            return
        cells = [[self.text(x) for x in r] for r in v]
        wide = [max(map(len, c)) for c in zip(*cells)]
        self.out += ["  ".join(x.rjust(w) for x, w in zip(r, wide)) for r in cells]

    # ------------------------------------------------- commands
    def do_matrix(self, title, block):
        rows = []
        for number, words in block:
            row = []
            for w in words:
                if not re.fullmatch("-?[0-9]{1,12}(/[0-9]{1,12})?", w) or ("/" in w and int(w.split("/")[1]) == 0):
                    raise Bad("bad entry " + w, number)
                row.append(F(w))
            if len(row) > 12:
                raise Bad("more than 12 entries", number)
            if rows and len(row) != len(rows[0]):
                raise Bad("%d entries instead of %d" % (len(row), len(rows[0])), number)
            if len(rows) == 12:
                raise Bad("more than 12 rows", number)
            rows.append(row)
        if not rows:
            raise Bad("no rows")
        self.change({title: rows})

    def do_let(self, line, col):
        words = line.split()
        if len(words) < 4:
            raise Bad("wrong number of fields")
        try:
            name(words[1])
        except ValueError:
            raise Bad("bad field " + words[1])
        if words[2] != "=":
            raise Bad("bad field " + words[2])
        at = line.index(words[1], col) + len(words[1])
        self.change({words[1]: self.value(Parser(line, line.index("=", at) + 1).whole())})

    def do_print(self, line, col):
        self.show(self.value(Parser(line, col).whole()))

    def do_drop(self, *names):
        for k, n in enumerate(names):
            if n not in self.mats:
                raise Bad("%s is not known" % n)
            if n in names[:k]:
                raise Bad("%s is there twice" % n)
        self.change(dict.fromkeys(names))

    def do_undo(self):
        if not self.past:
            raise Bad("nothing to undo")
        old = self.past.pop()
        self.replace(old)
        for n in sorted(old):
            self.out.append("%s is gone" % n if old[n] is None else self.summary(n))

    def do_digits(self, n):
        self.digits = n

    def summary(self, n):
        v = self.mats[n]
        return "%s: %s" % (n, v if isinstance(v, F) else shape(v))

    def do_list(self):
        for n in sorted(self.mats):
            self.out.append(self.summary(n))
        if not self.mats:
            self.out.append("nothing known")

    def do_reduce(self, title):
        m, = self.known(title)
        steps = []
        m, _ = reduce(m, steps)
        self.out += steps + ["%d steps" % len(steps)]
        self.show(m)

    def do_solve(self, a, b):
        m, v = self.known(a, b)
        if len(v[0]) != 1 or len(v) != len(m):
            raise Bad("%s is %s, not %dx1" % (b, shape(v), len(m)))
        n = len(m[0])
        full, pivots = reduce([r + q for r, q in zip(m, v)])
        if n in pivots:
            self.out.append("no solution")
            return
        for c in range(n):
            if c in pivots:
                r = full[pivots.index(c)]
                self.out.append("x%d = %s" % (c + 1, combine([(r[n], "")] + [(-r[k], "x%d" % (k + 1)) for k in range(n) if k not in pivots])))
            else:
                self.out.append("x%d is free" % (c + 1))

    def do_kernel(self, title):
        m, = self.known(title)
        basis = kernel(m)
        self.out.append("dimension %d" % len(basis))
        self.out += [vector(v) for v in basis]

    def need_square(self, title):
        m, = self.known(title)
        if not square(m):
            raise Bad("%s is %s, not square" % (title, shape(m)))
        return m

    def do_factor(self, title):
        m = [list(r) for r in self.need_square(title)]
        n = len(m)
        order, low = list(range(1, n + 1)), [[F(0)] * n for _ in range(n)]
        for c in range(n):
            k = next((i for i in range(c, n) if m[i][c]), None)
            if k is None:
                raise Bad("%s has no inverse" % title)
            for t in (m, order, low):
                t[k], t[c] = t[c], t[k]
            for i in range(c + 1, n):
                f = m[i][c] / m[c][c]
                low[i][c] = f
                m[i] = [x - f * y for x, y in zip(m[i], m[c])]
        for i in range(n):
            low[i][i] = F(1)
        self.out.append("rows " + " ".join(map(str, order)))
        self.out.append("lower")
        self.show(low)
        self.out.append("upper")
        self.show(m)

    def do_eigen(self, title):
        m = self.need_square(title)
        n = len(m)
        poly, k = [F(1)], identity(n)           # highest power first
        for i in range(1, n + 1):
            am = times(m, k)
            c = -sum((am[j][j] for j in range(n)), F(0)) / i
            poly.append(c)
            k = [[x + (c if r == s else 0) for s, x in enumerate(row)] for r, row in enumerate(am)]
        self.out.append("polynomial " + poly_text(poly))
        for x in range(-999, 1000):
            count = 0
            while len(poly) > 1:
                down = [poly[0]]
                for c in poly[1:]:
                    down.append(c + x * down[-1])
                if down[-1]:
                    break
                poly, count = down[:-1], count + 1
            if count:
                basis = kernel([[v - (x if i == j else 0) for j, v in enumerate(r)] for i, r in enumerate(m)])
                self.out.append("value %d, %d times: %s" % (x, count, " ".join(map(vector, basis))))
        if len(poly) > 1:
            self.out.append("rest " + poly_text(poly))

    def do_express(self, goal, *names):
        mats = self.known(goal, *names)
        for n, m in zip(names, mats[1:]):
            if shape(m) != shape(mats[0]):
                raise Bad("%s is %s, not %s" % (n, shape(m), shape(mats[0])))
        flat = [[x for r in m for x in r] for m in mats]
        full, pivots = reduce([list(col[1:]) + [col[0]] for col in zip(*flat)])
        if len(names) in pivots:
            self.out.append("not possible")
        else:
            self.out.append("%s = %s" % (goal, combine([(full[i][-1], names[c]) for i, c in enumerate(pivots)])))

    def do_orbit(self, a, v):
        m = self.need_square(a)
        x, = self.known(v)
        if len(x) != len(m) or len(x[0]) != 1:
            raise Bad("%s is %s, not %dx1" % (v, shape(x), len(m)))
        seen = {}
        for step in range(101):
            key = tuple(r[0] for r in x)
            if key in seen:
                self.out.append("back after %d steps to step %d: %s" % (step, seen[key], vector(key, False)))
                return
            seen[key] = step
            x = times(m, x)
        self.out.append("never back in 100 steps")

    def do_traits(self, title):
        m, = self.known(title)
        n, w = len(m), len(m[0])
        words = []
        if n == w:
            r = range(n)
            t = [list(c) for c in zip(*m)]
            low = all(not m[i][j] for i in r for j in r if j > i)
            up = all(not m[i][j] for i in r for j in r if j < i)
            p = m
            for _ in range(n - 1):
                p = times(p, m)
            ones = all(sorted(line) == [0] * (n - 1) + [1] for line in m + t)
            tests = [("square", True), ("symmetric", m == t), ("skew", all(m[i][j] == -t[i][j] for i in r for j in r)), ("diagonal", low and up),
                     ("upper", up), ("lower", low), ("invertible", det(m) != 0), ("orthogonal", times(m, t) == identity(n)), ("permutation", ones),
                     ("idempotent", times(m, m) == m), ("nilpotent", not any(x for q in p for x in q))]
            words = [w_ for w_, yes in tests if yes]
        if all(x >= 0 for q in m for x in q) and all(sum(q) == 1 for q in m):
            words.append("stochastic")
        self.out.append(", ".join(["%s: %s" % (title, shape(m)), "rank %d" % len(reduce(m)[1])] + words))

    def do_chain(self, *names):
        mats = self.known(*names)
        for i in range(len(names) - 1):
            if len(mats[i][0]) != len(mats[i + 1]):
                raise Bad("%s is %s and %s is %s" % (names[i], shape(mats[i]), names[i + 1], shape(mats[i + 1])))
        size = [len(m) for m in mats] + [len(mats[-1][0])]
        n, best = len(names), {}
        for i in range(n):
            best[i, i] = (0, i)
        for span in range(1, n):
            for i in range(n - span):
                j = i + span
                best[i, j] = min((best[i, k][0] + best[k + 1, j][0] + size[i] * size[k + 1] * size[j + 1], k) for k in range(i, j))

        def text(i, j, outer=False):
            if i == j:
                return names[i]
            k = best[i, j][1]
            inner = "%s * %s" % (text(i, k), text(k + 1, j))
            return inner if outer else "(%s)" % inner
        left = sum(size[0] * size[k] * size[k + 1] for k in range(1, n))
        self.out.append(text(0, n - 1, True))
        self.out.append("%d multiplications instead of %d" % (best[0, n - 1][0], left))


def combine(terms):
    """terms: (factor, name), name "" for a plain number"""
    text = ""
    for f, n in terms:
        if f == 0:
            continue
        size = abs(f)
        body = n if n and size == 1 else "%s * %s" % (size, n) if n else str(size)
        text += (" - " if f < 0 else " + ") + body if text else ("-" if f < 0 else "") + body
    return text or "0"


def poly_text(poly):
    n = len(poly) - 1
    return combine([(c, "" if n == i else "x" if n - i == 1 else "x^%d" % (n - i)) for i, c in enumerate(poly)])


def vector(v, clean=True):
    if clean:
        v = whole(v)
    return "(%s)" % ", ".join(map(str, v))


def whole(v):
    low = 1
    for x in v:
        low = low * x.denominator // gcd(low, x.denominator)
    v = [int(x * low) for x in v]
    g = 0
    for x in v:
        g = gcd(g, x)
    if next(x for x in v if x) < 0:
        g = -g
    return [x // g for x in v]


def kernel(m):
    full, pivots = reduce(m)
    basis = []
    for free in range(len(m[0])):
        if free not in pivots:
            v = [F(0)] * len(m[0])
            v[free] = F(1)
            for r, c in enumerate(pivots):
                v[c] = -full[r][free]
            basis.append(v)
    return basis


def digits(field):
    return None if field == "off" else num(0, 9)(field)


if __name__ == "__main__":
    forms = {"matrix": [name], "drop": [(name, 1, 20)], "undo": [], "digits": [digits], "list": [], "reduce": [name], "solve": [name, name], "kernel": [name], "factor": [name], "eigen": [name],
             "express": [name, (name, 1, 12)], "orbit": [name, name], "traits": [name], "chain": [(name, 2, 20)]}
    drive(forms, ("matrix",), ("let", "print"), App())
