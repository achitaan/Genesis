"""Keep facts and rules, and answer questions about what follows from them."""
import re
import sys
from fractions import Fraction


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
    """form: list of checkers, or a tuple of such lists; a list in the last place means one or more; None: anything."""
    least = len(form)
    if isinstance(form, tuple):          # one of several forms, by the number of fields
        form = next((one for one in form if len(one) == len(rest)), form[0])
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
                app.run(name, line.rstrip(), line.index(name) + len(name))
                continue
            if name not in forms:
                raise Bad("unknown command " + name)
            args = fields_of(forms[name], words[1:])
            if name in blocks:
                if not closed:
                    raise Bad(name + " without end")
                args.append(block)
            app.line = number
            app.run(name, *args)
        except Bad as bad:
            del out[mark:]
            out.append("line %d: %s" % (bad.line or number, bad.text))
    if out:
        sys.stdout.write("\n".join(out) + "\n")


LOW, HIGH, MOST = -999999, 999999, 2000
RESERVED = ("if", "not", "is", "mod", "then", "by", "div")
OPS = ("=", "!=", "<", "<=", ">", ">=")
SCAN = re.compile(r"\s*(?:([A-Za-z0-9_]+)|(!=|<=|>=|[(),=<>+*/-])|(\S))")


def scan(line, start):
    tokens = []
    at = start
    while at < len(line):
        m = SCAN.match(line, at)
        if not m:
            break
        at = m.end()
        text = m.group().strip()
        col = at - len(text) + 1
        if m.group(3):
            raise Bad("column %d: unexpected character %s" % (col, text))
        if m.group(2):
            kind = text
        elif text in RESERVED or text == "_":
            kind = text
        elif text.isdigit():
            kind = "num"
            if int(text) > HIGH:
                raise Bad("column %d: number too large" % col)
        elif re.fullmatch("[a-z][a-z0-9_]*", text):
            kind = "name"
        elif re.fullmatch("[A-Z][A-Za-z0-9_]*", text):
            kind = "var"
        else:
            raise Bad("column %d: bad word %s" % (col, text))
        tokens.append((kind, text, col))
    tokens.append(("end", "end", len(line) + 1))
    return tokens


def tidy(number):
    """A whole number as an int, all others as Fraction."""
    return int(number) if number == int(number) else number


# terms: ("n", number) < ("s", name); variables ("v", name); ("_",)
def show(t):
    return "_" if t[0] == "_" else str(t[1])


def show_atom(atom):
    return atom[0] + ("(%s)" % ", ".join(map(show, atom[1])) if atom[1] else "")


class Parser:
    def __init__(self, line, start):
        self.toks = scan(line, start)
        self.at = 0

    def kind(self):
        return self.toks[self.at][0]

    def fail(self):
        raise Bad("column %d: unexpected %s" % (self.toks[self.at][2], self.toks[self.at][1]))

    def take(self, *kinds):
        if self.kind() not in kinds:
            self.fail()
        self.at += 1
        return self.toks[self.at - 1]

    def number(self):
        """NUMBER or NUMBER / NUMBER."""
        above = int(self.take("num")[1])
        if self.kind() != "/":
            return above
        self.at += 1
        _, text, col = self.take("num")
        if int(text) == 0:
            raise Bad("column %d: division by zero" % col)
        return tidy(Fraction(above, int(text)))

    def term(self, blank):
        if self.kind() == "-":
            self.at += 1
            return ("n", -self.number())
        if self.kind() == "num":
            return ("n", self.number())
        kind, text, _ = self.take("name", "num", "var", *(["_"] if blank else []))
        return {"name": ("s", text), "var": ("v", text), "_": ("_",)}[kind]

    def atom(self):
        name = self.take("name")[1]
        terms = []
        if self.kind() == "(":
            self.at += 1
            while True:
                terms.append(self.term(True))
                if self.take(",", ")")[0] == ")":
                    break
        return (name, tuple(terms))

    def cond(self):
        kind = self.kind()
        if kind == "not":
            self.at += 1
            return ("not", self.atom())
        if kind == "name" and self.toks[self.at + 1][0] not in OPS:
            return ("atom", self.atom())
        if kind == "_":
            self.fail()
        left = self.term(False)
        if left[0] == "v":
            op = self.take("is", *OPS)[0]
            if op == "is":
                return ("is", left, self.sum())
        else:
            op = self.take(*OPS)[0]
        return ("cmp", op, left, self.term(False))

    def sum(self):
        left = self.product()
        while self.kind() in "+-":
            op = self.take("+", "-")[0]
            left = (op, left, self.product())
        return left

    def product(self):
        left = self.operand()
        while self.kind() in ("*", "/", "mod", "div"):
            op = self.take("*", "/", "mod", "div")[0]
            left = (op, left, self.operand())
        return left

    def operand(self):
        if self.kind() == "(":
            self.at += 1
            inner = self.sum()
            self.take(")")
            return inner
        if self.kind() == "-":
            self.at += 1
            return ("n", -int(self.take("num")[1]))
        kind, text, _ = self.take("num", "var")
        return ("v", text) if kind == "var" else ("n", int(text))

    def facts(self):
        """ATOM, ATOM ..., and the sources behind from, or none."""
        atoms, sources = [self.atom()], []
        while self.kind() == ",":
            self.at += 1
            atoms.append(self.atom())
        if self.toks[self.at][:2] == ("name", "from"):
            self.at += 1
            sources = [token[1] for token in self.many(lambda: self.take("name"), "end")]
        else:
            self.take("end")
        return atoms, sources

    def many(self, one, *stops):
        out = [one()]
        while self.take(",", *stops)[0] == ",":
            out.append(one())
        return out


def show_expr(e, need=0):
    if e[0] in "nv":
        return "(%s)" % e[1] if need and isinstance(e[1], Fraction) else str(e[1])
    level = 1 if e[0] in "+-" else 2
    text = "%s %s %s" % (show_expr(e[1], level), e[0], show_expr(e[2], level + 1))
    return "(%s)" % text if level < need else text


def show_cond(c):
    if c[0] == "atom":
        return show_atom(c[1])
    if c[0] == "not":
        return "not " + show_atom(c[1])
    if c[0] == "cmp":
        return "%s %s %s" % (show(c[2]), c[1], show(c[3]))
    return "%s is %s" % (c[1][1], show_expr(c[2]))


def expr_vars(e):
    if e[0] == "n":
        return []
    return [e[1]] if e[0] == "v" else expr_vars(e[1]) + expr_vars(e[2])


def value(e, env):
    if e[0] == "n":
        return e[1]
    if e[0] == "v":
        t = env[e[1]]
        return t[1] if t[0] == "n" else None
    a, b = value(e[1], env), value(e[2], env)
    if a is None or b is None or (e[0] in ("/", "mod", "div") and b == 0):
        return None
    if e[0] == "/":
        r = Fraction(a) / b
    else:
        r = a + b if e[0] == "+" else a - b if e[0] == "-" else a * b if e[0] == "*" else a // b if e[0] == "div" else a % b
    return tidy(r) if LOW <= r <= HIGH and r.denominator <= HIGH else None


def fill(t, env):
    return env.get(t[1], t) if t[0] == "v" else t


class Store:
    """The facts of one relation."""

    def __init__(self):
        self.all, self.index = {}, {}

    def add(self, fact):
        if fact in self.all:
            return False
        self.all[fact] = True
        for k, t in enumerate(fact):
            self.index.setdefault((k, t), []).append(fact)
        return True

    def match(self, terms, env):
        terms = [fill(t, env) for t in terms]
        best = self.all
        for k, t in enumerate(terms):
            if t[0] in "ns":
                found = self.index.get((k, t), ())
                if len(found) < len(best):
                    best = found
        for fact in best:
            new = {}
            for t, f in zip(terms, fact):
                if t[0] in "ns":
                    if t != f:
                        break
                elif t[0] == "v" and new.setdefault(t[1], f) != f:
                    break
            else:
                yield fact, new


EMPTY = Store()


def holds(op, a, b):
    return {"=": a == b, "!=": a != b, "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


def solutions(conds, model, delta=None, at=0, env=None, used=()):
    env = env or {}
    if at == len(conds):
        yield env, used
        return
    c = conds[at]
    if c[0] == "atom":
        rel, terms = c[1]
        store = delta[1] if delta and delta[0] == at else model.get(rel, EMPTY)
        for fact, new in store.match(terms, env):
            yield from solutions(conds, model, delta, at + 1, {**env, **new}, used + ((rel, fact),))
        return
    if c[0] == "not":
        if next(model.get(c[1][0], EMPTY).match(c[1][1], env), None) is not None:
            return
    elif c[0] == "cmp":
        if not holds(c[1], fill(c[2], env), fill(c[3], env)):
            return
    else:
        v = value(c[2], env)
        if v is None:
            return
        old = env.get(c[1][1])
        if old is None:
            env = {**env, c[1][1]: ("n", v)}
        elif old != ("n", v):
            return
    yield from solutions(conds, model, delta, at + 1, env, used)


def names_in(conds):
    out = {}
    for c in conds:
        if c[0] in ("atom", "not"):
            got = [t[1] for t in c[1][1] if t[0] == "v"]
        elif c[0] == "cmp":
            got = [t[1] for t in c[2:] if t[0] == "v"]
        else:
            got = [c[1][1]] + expr_vars(c[2])
        out.update(dict.fromkeys(got))
    return list(out)


def check_known(conds, heads=(), names=()):
    known = set()

    def need(terms, blank=False):
        for t in terms:
            if (t[0] == "v" and t[1] not in known) or (t[0] == "_" and not blank):
                raise Bad(show(t) + " is not known")
    for c in conds:
        if c[0] == "atom":
            known.update(t[1] for t in c[1][1] if t[0] == "v")
        elif c[0] == "not":
            need(c[1][1], True)
        elif c[0] == "cmp":
            need(c[2:])
        else:
            need([("v", v) for v in expr_vars(c[2])])
            known.add(c[1][1])
    for atom in heads:
        need(atom[1])
    need([("v", n) for n in names])


GUARDED = ("fact", "forget", "restore", "revoke", "rule", "never", "drop", "undrop", "off", "on")


class App:
    def __init__(self):
        self.guard = False
        self.arity, self.given, self.rules, self.nevers = {}, {}, {}, {}
        self.count = {"rule": 0, "never": 0}
        self.off = {"rule": set(), "never": set()}
        self.bin = {}          # facts that were taken away, with their sources
        self.dropped = {"rule": {}, "never": {}}
        self.labels = {}       # by kind and number, also of dropped ones
        self.cache = None

    # ------------------------------------------------- the guard
    def run(self, name, *args):
        """Does a command; with the guard on it is taken back if it breaks a never."""
        if not self.guard or name not in GUARDED:
            getattr(self, "do_" + name)(*args)
            return
        before, kept = self.broken(self.model()), self.copy()
        try:
            getattr(self, "do_" + name)(*args)
            for text in self.newly_broken(before, self.model()):
                raise Bad(text)
        except Bad:
            self.__dict__.update(kept)
            raise

    def copy(self):
        return {"arity": dict(self.arity), "given": {rel: Given(facts) for rel, facts in self.given.items()}, "rules": dict(self.rules),
                "nevers": dict(self.nevers), "count": dict(self.count), "off": {kind: set(where) for kind, where in self.off.items()},
                "bin": dict(self.bin), "dropped": {kind: dict(where) for kind, where in self.dropped.items()}, "cache": self.cache}

    def broken(self, model):
        """The answers of all nevers that are on."""
        return {n: self.answers(conds, model, names_in(conds)) for n, conds in self.nevers.items() if n not in self.off["never"]}

    def newly_broken(self, before, model):
        for n, rows in self.broken(model).items():
            old = set(before.get(n, ()))
            for row in rows:
                if row not in old:
                    values = self.binding(names_in(self.nevers[n]), row)
                    yield "%s would be broken%s" % (self.title("never", n), ": " + values if values else "")

    def do_guard(self, word):
        if word == "on":
            self.out.append("guard on, %d broken" % sum(map(bool, self.broken(self.model()).values())))
        else:
            self.out.append("guard off")
        self.guard = word == "on"

    # ------------------------------------------------- checks
    def relations_ok(self, atoms, new):
        fresh = {}
        for rel, terms in atoms:
            size = self.arity.get(rel, fresh.get(rel))
            if size is None:
                if not new:
                    raise Bad("no relation " + rel)
                fresh[rel] = len(terms)
            elif size != len(terms):
                raise Bad("%s has %d terms" % (rel, size))
        return fresh

    # ------------------------------------------------- what follows
    def layers(self, rules):
        layer = {head[0]: 1 for head, _ in rules}
        changed = True
        while changed:
            changed = False
            for head, conds in rules:
                for c in conds:
                    if c[0] in ("atom", "not"):
                        least = layer.get(c[1][0], 0) + (c[0] == "not")
                        if layer[head[0]] < least:
                            layer[head[0]] = least
                            changed = True
                            if least > len(layer) + 1:
                                return None
        return layer

    def active(self):
        """The rules that are on, by number."""
        return {n: rule for n, rule in self.rules.items() if n not in self.off["rule"]}

    def model(self, extra=()):
        if not extra and self.cache is not None:
            if self.cache == "many":
                raise Bad("too many facts")
            return self.cache
        try:
            result = self.build(extra)
        except Bad:
            if not extra:
                self.cache = "many"
            raise
        if not extra:
            self.cache = result
        return result

    def build(self, extra, without=()):
        """All facts, with the extra ones, and as if those in without were not given."""
        model = {}
        for rel, facts in self.given.items():
            store = model.setdefault(rel, Store())
            for fact in facts:
                if (rel, fact) not in without:
                    store.add(fact)
        for rel, fact in extra:
            model.setdefault(rel, Store()).add(fact)
        rules = list(self.active().values())
        layer = self.layers(rules)
        derived = 0
        for level in sorted(set(layer.values())):
            mine = [r for r in rules if layer[r[0][0]] == level]
            delta = None
            while delta is None or delta:
                fresh = {}
                for head, conds in mine:
                    spots = [None]
                    if delta is not None:
                        spots = [(k, delta[c[1][0]]) for k, c in enumerate(conds) if c[0] == "atom" and c[1][0] in delta]
                    store = model.setdefault(head[0], Store())
                    for spot in spots:
                        for env, _ in solutions(conds, model, spot):
                            fact = tuple(fill(t, env) for t in head[1])
                            if fact not in store.all and fresh.setdefault(head[0], Store()).add(fact):
                                derived += 1
                                if derived > MOST:
                                    raise Bad("too many facts")
                for rel, new in fresh.items():
                    for fact in new.all:
                        model[rel].add(fact)
                delta = fresh
        return model

    # ------------------------------------------------- commands
    def do_fact(self, line, col):
        atoms, sources = Parser(line, col).facts()
        fresh = self.relations_ok(atoms, True)
        check_known([], atoms)
        self.arity.update(fresh)
        for atom in atoms:
            self.bin.pop(atom, None)
        self.out.append("%d new facts" % sum(self.given_store(rel).add(f, sources) for rel, f in atoms))
        self.cache = None

    def given_store(self, rel):
        return self.given.setdefault(rel, Given())

    def of_source(self, name):
        """All given facts with this source, by relation and terms."""
        found = sorted((rel, f) for rel, facts in self.given.items() for f, sources in facts.items() if name in sources)
        if not found:
            raise Bad("no source " + name)
        return found

    def take_away(self, atoms, sources=()):
        """Takes these sources from the facts; those that have no other one are gone."""
        gone = 0
        for rel, fact in atoms:
            old = self.given[rel][fact]
            left = old - set(sources) if sources else None
            if left:
                self.given[rel][fact] = left
            else:
                self.bin[rel, fact] = self.given[rel].pop(fact)
                gone += 1
        self.out.append("%d facts gone" % gone)
        if gone < len(atoms):
            self.out.append("%d facts stay" % (len(atoms) - gone))
        self.cache = None

    def do_restore(self, line, col):
        p = Parser(line, col)
        atoms = p.many(p.atom, "end")
        self.relations_ok(atoms, False)
        back = 0
        for rel, terms in atoms:
            store = Store()
            for name, fact in self.bin:
                if name == rel:
                    store.add(fact)
            for fact, _ in list(store.match(terms, {})):
                self.given_store(rel).add(fact, self.bin.pop((rel, fact)))
                back += 1
        self.out.append("%d facts back" % back)
        self.cache = None

    def do_bin(self):
        for atom in sorted(self.bin):
            self.out.append(show_atom(atom) + self.source_text(self.bin[atom]))
        self.out.append("%d facts" % len(self.bin) if self.bin else "nothing in the bin")

    def do_empty(self):
        self.out.append("%d facts lost" % len(self.bin))
        self.bin = {}

    def do_source(self, name):
        found = self.of_source(name)
        for rel, fact in found:
            others = sorted(self.given[rel][fact] - {name})
            self.out.append(show_atom((rel, fact)) + (", also from " + ", ".join(others) if others else ""))
        self.out.append("%d facts" % len(found))

    def do_sources(self):
        lists = [sources for facts in self.given.values() for sources in facts.values()]
        names = sorted(set().union(*lists))
        for name in names:
            self.out.append("%s: %d facts, %d alone" % (name, sum(name in one for one in lists), lists.count({name})))
        if not names:
            self.out.append("no sources")

    def do_revoke(self, name):
        self.take_away(self.of_source(name), [name])

    @staticmethod
    def source_text(sources):
        return ", from " + ", ".join(sorted(sources)) if sources else ""

    def given_text(self, atom):
        """What stands behind a given fact."""
        return ", given" + self.source_text(self.given[atom[0]][atom[1]])

    def do_forget(self, line, col):
        atoms, sources = Parser(line, col).facts()
        self.relations_ok(atoms, False)
        for name in sources:
            self.of_source(name)
        found = {}
        for rel, terms in atoms:
            store = Store()
            for fact in self.given_store(rel):
                store.add(fact)
            for fact, _ in store.match(terms, {}):
                if not sources or self.given[rel][fact] & set(sources):
                    found[rel, fact] = True
        self.take_away(list(found), sources)

    def do_rule(self, line, col):
        p = Parser(line, col)
        head = p.atom()
        p.take("if")
        conds = p.many(p.cond, "end")
        fresh = self.relations_ok([head] + [c[1] for c in conds if c[0] in ("atom", "not")], True)
        check_known(conds, [head])
        if self.layers(list(self.rules.values()) + [(head, conds)]) is None:
            raise Bad(head[0] + " depends on its own negation")
        self.arity.update(fresh)
        self.keep("rule", self.rules, (head, conds))

    def keep(self, kind, where, what):
        self.count[kind] += 1
        where[self.count[kind]] = what
        self.out.append("%s %d" % (kind, self.count[kind]))
        self.cache = None

    def conds(self, p, stop, new=False):
        conds = p.many(p.cond, stop)
        return conds, [c[1] for c in conds if c[0] in ("atom", "not")]

    def do_never(self, line, col):
        p = Parser(line, col)
        conds, atoms = self.conds(p, "end")
        fresh = self.relations_ok(atoms, True)
        check_known(conds)
        self.arity.update(fresh)
        self.keep("never", self.nevers, conds)

    def place(self, kind, n):
        """The rules or the nevers, if there is one with this number."""
        where = self.rules if kind == "rule" else self.nevers
        if n not in where:
            raise Bad("no %s %d" % (kind, n))
        return where

    def title(self, kind, n):
        """rule N or never N, with its label if it has one."""
        label = self.labels.get((kind, n))
        return "%s %d%s" % (kind, n, " (%s)" % label if label else "")

    def do_label(self, kind, n, label):
        self.place(kind, n)
        self.labels[kind, n] = None if label == "-" else label

    def labelled(self):
        """The rules and then the nevers that are there and have a label."""
        return [(kind, n) for kind, where in (("rule", self.rules), ("never", self.nevers)) for n in where if self.labels.get((kind, n))]

    def do_labels(self):
        found = self.labelled()
        for label in sorted({self.labels[one] for one in found}):
            self.out.append("%s: %s" % (label, ", ".join("%s %d" % one for one in found if self.labels[one] == label)))
        if not found:
            self.out.append("no labels")

    def meant(self, what, n):
        """The rules and nevers that a command is about: one by its number, or all with a label."""
        if n is not None:
            self.place(what, n)
            return [(what, n)]
        found = [one for one in self.labelled() if self.labels[one] == what]
        if not found:
            raise Bad("no label " + what)
        return found

    def do_drop(self, what, n=None):
        found = self.meant(what, n)
        for kind, number in found:
            self.dropped[kind][number] = self.place(kind, number).pop(number)
        if n is None:
            self.out.append("%d dropped" % len(found))
        self.cache = None

    def do_undrop(self, kind, n):
        where = self.rules if kind == "rule" else self.nevers
        if n in where:
            raise Bad("%s %d is there" % (kind, n))
        if n not in self.dropped[kind]:
            raise Bad("no %s %d" % (kind, n))
        what = self.dropped[kind][n]
        if kind == "rule" and self.layers(list(self.rules.values()) + [what]) is None:
            raise Bad(what[0][0] + " depends on its own negation")
        where[n] = self.dropped[kind].pop(n)
        for key in sorted(where):
            where[key] = where.pop(key)
        self.out.append("%s %d is back" % (kind, n))
        self.cache = None

    def do_off(self, what, n=None):
        found = [(kind, number) for kind, number in self.meant(what, n) if number not in self.off[kind]]
        for kind, number in found:
            self.off[kind].add(number)
        self.out.append("%d switched off" % len(found))
        self.cache = None

    def do_on(self, what, n=None):
        found = [(kind, number) for kind, number in self.meant(what, n) if number in self.off[kind]]
        for kind, number in found:
            self.off[kind].remove(number)
        self.out.append("%d switched on" % len(found))
        self.cache = None

    def answers(self, conds, model, names):
        return sorted({tuple(env[n] for n in names) for env, _ in solutions(conds, model)})

    @staticmethod
    def binding(names, row):
        return ", ".join("%s = %s" % (n, show(t)) for n, t in zip(names, row))

    def answer(self, conds, model):
        names = names_in(conds)
        rows = self.answers(conds, model, names)
        if not names or not rows:
            self.out.append("yes" if rows else "no")
            return
        self.out += [self.binding(names, row) for row in rows]
        self.out.append("%d answers" % len(rows))

    def do_ask(self, line, col):
        conds, atoms = self.conds(Parser(line, col), "end")
        self.relations_ok(atoms, False)
        check_known(conds)
        self.answer(conds, self.model())

    def do_suppose(self, line, col):
        p = Parser(line, col)
        extra = p.many(p.atom, "then")
        conds, atoms = self.conds(p, "end")
        self.relations_ok(extra + atoms, False)
        check_known([], extra)
        check_known(conds)
        model = self.model(extra)
        self.answer(conds, model)
        if self.guard:
            self.out += self.newly_broken(self.broken(self.model()), model)

    def do_count(self, line, col):
        p = Parser(line, col)
        conds, atoms = self.conds(p, "by")
        by = [t[1] for t in p.many(lambda: p.take("var"), "end")]
        self.relations_ok(atoms, False)
        check_known(conds, (), by)
        names, groups = names_in(conds), {}
        for row in self.answers(conds, self.model(), names):
            env = dict(zip(names, row))
            key = tuple(env[n] for n in by)
            groups[key] = groups.get(key, 0) + 1
        for key in sorted(groups):
            self.out.append("%s: %d" % (self.binding(by, key), groups[key]))
        self.out.append("%d groups" % len(groups))

    def do_facts(self, rel):
        if rel not in self.arity:
            raise Bad("no relation " + rel)
        facts = self.model().get(rel, EMPTY).all
        given = self.given.get(rel, ())
        for fact in sorted(facts):
            self.out.append(show_atom((rel, fact)) + (self.given_text((rel, fact)) if fact in given else ""))
        self.out.append("%d facts" % len(facts))

    def do_rules(self, rel=None):
        if rel is not None and rel not in self.arity:
            raise Bad("no relation " + rel)
        found = []
        for n, (head, conds) in self.rules.items():
            found.append(("rule", n, show_atom(head) + " if ", conds, [head[0]]))
        for n, conds in self.nevers.items():
            found.append(("never", n, "", conds, []))
        found = [one for one in found if rel is None or rel in one[4] + [c[1][0] for c in one[3] if c[0] in ("atom", "not")]]
        for kind, n, start, conds, _ in found:
            off = ", off" if n in self.off[kind] else ""
            self.out.append("%s%s: %s%s" % (self.title(kind, n), off, start, ", ".join(map(show_cond, conds))))
        if not found:
            self.out.append("no rules")

    def do_check(self):
        model = self.model()
        for n, conds in self.nevers.items():
            if n in self.off["never"]:
                self.out.append(self.title("never", n) + ": off")
                continue
            names = names_in(conds)
            rows = self.answers(conds, model, names)
            if not rows:
                self.out.append(self.title("never", n) + ": holds")
            for row in rows:
                self.out.append("%s: %s" % (self.title("never", n), self.binding(names, row) or "broken"))
        if not self.nevers:
            self.out.append("nothing to check")

    def do_audit(self):
        model = self.model()
        given = {(rel, fact): sources for rel, facts in self.given.items() for fact, sources in facts.items()}
        derived = [(rel, fact) for rel, store in model.items() for fact in store.all if (rel, fact) not in given]
        names = sorted(set().union(*given.values(), *self.bin.values()))
        for name in names:
            alone = {atom for atom, sources in given.items() if sources == {name}}
            rest = self.build((), alone)
            lost = sum(fact not in rest.get(rel, EMPTY).all for rel, fact in derived)
            self.out.append("%s: %d given, %d alone, %d in the bin, %d would go, share %s" % (
                name, sum(name in sources for sources in given.values()), len(alone), sum(name in sources for sources in self.bin.values()),
                lost, tidy(Fraction(len(alone), len(given) or 1))))
        _, uses = self.heights(model)
        makers = [{use[0] for use in uses[atom]} for atom in derived]
        for n in self.rules:
            text = "off" if n in self.off["rule"] else "%d facts, %d only by it" % (sum(n in one for one in makers), makers.count({n}))
            self.out.append("%s: %s" % (self.title("rule", n), text))
        for n, conds in self.nevers.items():
            text = "off" if n in self.off["never"] else "%d answers" % len(self.answers(conds, model, names_in(conds)))
            self.out.append("%s: %s" % (self.title("never", n), text))
        dropped = [self.title(kind, n) for kind in ("rule", "never") for n in sorted(self.dropped[kind])]
        if dropped:
            self.out.append("dropped: " + ", ".join(dropped))
        if not (names or self.rules or self.nevers or dropped):
            self.out.append("nothing to report")

    def do_relations(self):
        model, layer = self.model(), self.layers(list(self.active().values()))
        for rel in sorted(self.arity):
            given = len(self.given.get(rel, ()))
            self.out.append("%s/%d: %d given, %d derived, layer %d" % (rel, self.arity[rel], given, len(model.get(rel, EMPTY).all) - given, layer.get(rel, 0)))
        if not self.arity:
            self.out.append("no relations")

    def do_why(self, line, col):
        p = Parser(line, col)
        atom = p.atom()
        p.take("end")
        self.relations_ok([atom], False)
        check_known([], [atom])
        model = self.model()
        if atom[1] not in model.get(atom[0], EMPTY).all:
            self.out.append("no")
            return
        height, uses = self.heights(model)
        shown, stack = set(), [(atom, 0)]
        while stack:
            what, depth = stack.pop()
            pad = "  " * depth
            if isinstance(what, str):
                self.out.append(pad + what)
                continue
            text = pad + show_atom(what)
            if height[what] == 0:
                self.out.append(text + self.given_text(what))
            elif what in shown:
                self.out.append(text + ", see above")
            else:
                shown.add(what)
                best = min(u for u in uses[what] if max([height[f] for f in u[2]], default=0) + 1 == height[what])
                number, row, used = best
                self.out.append(text + ", by " + self.title("rule", number))
                conds = self.rules[number][1]
                env, used = dict(zip(names_in(conds), row)), list(used)
                parts = [(used.pop(0) if c[0] == "atom" else show_cond(self.filled(c, env)), depth + 1) for c in conds]
                stack += parts[::-1]

    @staticmethod
    def filled(c, env):
        def deep(e):
            return e if e[0] == "n" else env[e[1]] if e[0] == "v" else (e[0], deep(e[1]), deep(e[2]))
        if c[0] == "not":
            return ("not", (c[1][0], tuple(fill(t, env) for t in c[1][1])))
        if c[0] == "cmp":
            return ("cmp", c[1], fill(c[2], env), fill(c[3], env))
        return ("is", env[c[1][1]], deep(c[2]))

    def heights(self, model):
        height = {(rel, f): 0 for rel, fs in self.given.items() for f in fs}
        uses = {}
        for n, (head, conds) in self.active().items():
            names = names_in(conds)
            for env, used in solutions(conds, model):
                fact = (head[0], tuple(fill(t, env) for t in head[1]))
                uses.setdefault(fact, []).append((n, tuple(env[v] for v in names), used))
        open_, level = [f for f in uses if f not in height], 0
        while open_:
            level += 1
            done = [f for f in open_ if any(all(g in height for g in u[2]) for u in uses[f])]
            for f in done:
                height[f] = level
            open_ = [f for f in open_ if f not in height]
        return height, uses


class Given(dict):
    """The given facts of one relation, with the set of the sources of each."""
    def add(self, fact, sources):
        new = fact not in self
        self[fact] = self.get(fact, frozenset()) | frozenset(sources)
        return new


def relation(field):
    if not re.fullmatch("[a-z][a-z0-9_]*", field) or field in RESERVED:
        raise ValueError
    return field


def label(field):
    if field in ("rule", "never"):
        raise ValueError
    return relation(field)


def label_or_none(field):
    return field if field == "-" else label(field)


if __name__ == "__main__":
    one = [word("rule", "never"), num(1, 9999)]
    some = (one, [label])
    drive({"drop": some, "undrop": one, "label": one + [label_or_none], "labels": [], "guard": [word("on", "off")], "bin": [], "empty": [], "audit": [], "off": some, "on": some, "facts": [relation], "rules": ([], [relation]), "check": [], "relations": [],
           "source": [relation], "sources": [], "revoke": [relation]},
          (), ("fact", "forget", "restore", "rule", "never", "ask", "suppose", "count", "why"), App())
