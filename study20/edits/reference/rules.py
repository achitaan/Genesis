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

LOW, HIGH, MOST = -999999, 999999, 2000
SHOWN = 20                  # so many answers are printed
RESERVED = ("if", "not", "is", "mod", "then", "by")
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

    def term(self, blank):
        if self.kind() == "-":
            self.at += 1
            return ("n", -int(self.take("num")[1]))
        kind, text, _ = self.take("name", "num", "var", *(["_"] if blank else []))
        return {"name": ("s", text), "var": ("v", text), "_": ("_",)}.get(kind) or ("n", int(text))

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
            if op == "is" and self.toks[self.at][:2] == ("name", "count"):
                self.at += 1
                return ("num", self.atom(), left)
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
        while self.kind() in ("*", "/", "mod"):
            op = self.take("*", "/", "mod")[0]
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

    def many(self, one, *stops):
        out = [one()]
        while self.take(",", *stops)[0] == ",":
            out.append(one())
        return out


def show_expr(e, need=0):
    if e[0] in "nv":
        return str(e[1])
    level = 1 if e[0] in "+-" else 2
    text = "%s %s %s" % (show_expr(e[1], level), e[0], show_expr(e[2], level + 1))
    return "(%s)" % text if level < need else text


def atom_of(c):
    """The ATOM of a COND, or None."""
    return c[1] if c[0] in ("atom", "not", "num") else None


def show_cond(c):
    if c[0] == "atom":
        return show_atom(c[1])
    if c[0] == "not":
        return "not " + show_atom(c[1])
    if c[0] == "num":
        return "%s is count %s" % (show(c[2]), show_atom(c[1]))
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
    if a is None or b is None or (e[0] in ("/", "mod") and b == 0):
        return None
    r = a + b if e[0] == "+" else a - b if e[0] == "-" else a * b if e[0] == "*" else a // b if e[0] == "/" else a % b
    return r if LOW <= r <= HIGH else None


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
        if c[0] == "num":
            v, target = sum(1 for _ in model.get(c[1][0], EMPTY).match(c[1][1], env)), c[2]
        else:
            v, target = value(c[2], env), c[1]
        if v is None:
            return
        old = env.get(target[1])
        if old is None:
            env = {**env, target[1]: ("n", v)}
        elif old != ("n", v):
            return
    yield from solutions(conds, model, delta, at + 1, env, used)


def names_in(conds):
    out = {}
    for c in conds:
        if c[0] in ("atom", "not"):
            got = [t[1] for t in c[1][1] if t[0] == "v"]
        elif c[0] == "num":
            got = [t[1] for t in (c[2],) + c[1][1] if t[0] == "v"]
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
        elif c[0] in ("not", "num"):
            need(c[1][1], True)
            if c[0] == "num":
                known.add(c[2][1])
        elif c[0] == "cmp":
            need(c[2:])
        else:
            need([("v", v) for v in expr_vars(c[2])])
            known.add(c[1][1])
    for atom in heads:
        need(atom[1])
    need([("v", n) for n in names])


class App:
    def __init__(self):
        self.arity, self.given, self.rules, self.nevers = {}, {}, {}, {}
        self.count = {"rule": 0, "never": 0}
        self.cache = None
        self.marks = []

    # ------------------------------------------------- marks
    def state(self):
        """Copies of everything that commands change."""
        given = {rel: Given(facts) for rel, facts in self.given.items()}
        return dict(self.arity), given, dict(self.rules), dict(self.nevers), dict(self.count)

    def do_mark(self):
        self.marks.append(self.state())
        self.out.append("mark %d" % len(self.marks))

    def last_mark(self):
        if not self.marks:
            raise Bad("no mark")
        return self.marks.pop()

    def do_back(self):
        self.arity, self.given, self.rules, self.nevers, self.count = self.last_mark()
        self.cache = None
        self.out.append("back at mark %d" % (len(self.marks) + 1))

    def do_keep(self):
        self.last_mark()
        self.out.append("%d marks left" % len(self.marks))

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
                    if atom_of(c):
                        least = layer.get(c[1][0], 0) + (c[0] != "atom")
                        if layer[head[0]] < least:
                            layer[head[0]] = least
                            changed = True
                            if least > len(layer) + 1:
                                return None
        return layer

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

    def build(self, extra):
        model = {}
        for rel, facts in self.given.items():
            store = model.setdefault(rel, Store())
            for fact in facts:
                store.add(fact)
        for rel, fact in extra:
            model.setdefault(rel, Store()).add(fact)
        rules = list(self.rules.values())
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
        p = Parser(line, col)
        atoms = p.many(p.atom, "end")
        fresh = self.relations_ok(atoms, True)
        check_known([], atoms)
        self.arity.update(fresh)
        self.out.append("%d new facts" % sum(self.given_store(rel).add(f) for rel, f in atoms))
        self.cache = None

    def given_store(self, rel):
        return self.given.setdefault(rel, Given())

    def do_forget(self, line, col):
        p = Parser(line, col)
        atoms = p.many(p.atom, "end")
        self.relations_ok(atoms, False)
        gone = 0
        for rel, terms in atoms:
            store = Store()
            for fact in self.given_store(rel):
                store.add(fact)
            for fact in [f for f, _ in store.match(terms, {})]:
                self.given[rel].remove(fact)
                gone += 1
        self.out.append("%d facts gone" % gone)
        self.cache = None

    def do_rule(self, line, col):
        p = Parser(line, col)
        head = p.atom()
        p.take("if")
        conds = p.many(p.cond, "end")
        fresh = self.relations_ok([head] + [c[1] for c in conds if atom_of(c)], True)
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
        return conds, [c[1] for c in conds if atom_of(c)]

    def do_never(self, line, col):
        p = Parser(line, col)
        conds, atoms = self.conds(p, "end")
        fresh = self.relations_ok(atoms, True)
        check_known(conds)
        self.arity.update(fresh)
        self.keep("never", self.nevers, conds)

    def do_drop(self, kind, n):
        where = self.rules if kind == "rule" else self.nevers
        if n not in where:
            raise Bad("no %s %d" % (kind, n))
        del where[n]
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
        self.out += [self.binding(names, row) for row in rows[:SHOWN]]
        if len(rows) > SHOWN:
            self.out.append("%d more" % (len(rows) - SHOWN))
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
        self.answer(conds, self.model(extra))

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

    def do_facts(self, rel, which=None):
        if rel not in self.arity:
            raise Bad("no relation " + rel)
        facts = self.model().get(rel, EMPTY).all
        given = self.given.get(rel, ())
        if which:
            facts = [fact for fact in facts if (fact in given) == (which == "given")]
        for fact in sorted(facts):
            self.out.append(show_atom((rel, fact)) + (", given" if fact in given else ""))
        self.out.append("%d facts" % len(facts))

    def do_rules(self):
        for n, (head, conds) in self.rules.items():
            self.out.append("rule %d: %s if %s" % (n, show_atom(head), ", ".join(map(show_cond, conds))))
        for n, conds in self.nevers.items():
            self.out.append("never %d: %s" % (n, ", ".join(map(show_cond, conds))))
        if not self.rules and not self.nevers:
            self.out.append("no rules")

    def do_check(self):
        model = self.model()
        for n, conds in self.nevers.items():
            names = names_in(conds)
            rows = self.answers(conds, model, names)
            if not rows:
                self.out.append("never %d: holds" % n)
            for row in rows:
                self.out.append("never %d: %s" % (n, self.binding(names, row) or "broken"))
        if not self.nevers:
            self.out.append("nothing to check")

    def do_relations(self):
        model, layer = self.model(), self.layers(list(self.rules.values()))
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
                self.out.append(text + ", given")
            elif what in shown:
                self.out.append(text + ", see above")
            else:
                shown.add(what)
                best = min(u for u in uses[what] if max([height[f] for f in u[2]], default=0) + 1 == height[what])
                number, row, used = best
                self.out.append(text + ", by rule %d" % number)
                conds = self.rules[number][1]
                env, used = dict(zip(names_in(conds), row)), list(used)
                parts = [(used.pop(0) if c[0] == "atom" else show_cond(self.filled(c, env)), depth + 1) for c in conds]
                stack += parts[::-1]

    @staticmethod
    def filled(c, env):
        def deep(e):
            return e if e[0] == "n" else env[e[1]] if e[0] == "v" else (e[0], deep(e[1]), deep(e[2]))
        if c[0] in ("not", "num"):
            return (c[0], (c[1][0], tuple(fill(t, env) for t in c[1][1])), *(env[t[1]] for t in c[2:]))
        if c[0] == "cmp":
            return ("cmp", c[1], fill(c[2], env), fill(c[3], env))
        return ("is", env[c[1][1]], deep(c[2]))

    def heights(self, model):
        height = {(rel, f): 0 for rel, fs in self.given.items() for f in fs}
        uses = {}
        for n, (head, conds) in self.rules.items():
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
    def add(self, fact):
        if fact in self:
            return False
        self[fact] = True
        return True

    def remove(self, fact):
        del self[fact]


def relation(field):
    if not re.fullmatch("[a-z][a-z0-9_]*", field) or field in RESERVED:
        raise ValueError
    return field


if __name__ == "__main__":
    drive({"drop": [word("rule", "never"), num(1, 9999)], "facts": [relation, (word("given", "derived"), 0, 1)], "mark": [], "back": [], "keep": [], "rules": [], "check": [], "relations": []},
          (), ("fact", "forget", "rule", "never", "ask", "suppose", "count", "why"), App())
