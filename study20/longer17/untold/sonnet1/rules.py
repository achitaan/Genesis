#!/usr/bin/env python3
"""A small rule engine: facts, rules with stratified negation, and queries.

Layout of this file:
    syntax tree      terms, atoms, conditions and how they are printed
    parsing          tokenizer and recursive descent parser
    evaluation       indexed fact store, joins and saturation
    knowledge base   the stored state and what follows from it
    commands         one method per input command
"""

import re
import sys
from dataclasses import dataclass

MAX_NUMBER = 999999
MAX_DERIVED = 2000
RESERVED = {"if", "not", "is", "mod", "then", "by"}
NAME_RE = re.compile(r"[a-z][a-z0-9_]*")
VARIABLE_RE = re.compile(r"[A-Z][A-Za-z0-9_]*")


class CommandError(Exception):
    """An error that is reported for one input line."""


# ---------------------------------------------------------------- syntax tree

@dataclass(frozen=True)
class Var:
    name: str


class Wildcard:
    """The term `_`."""


ANY = Wildcard()


@dataclass(frozen=True)
class Atom:
    relation: str
    terms: tuple


@dataclass(frozen=True)
class Literal:
    atom: Atom
    negated: bool


@dataclass(frozen=True)
class Compare:
    op: str
    left: object
    right: object


@dataclass(frozen=True)
class Assign:
    var: Var
    expr: object


@dataclass(frozen=True)
class BinOp:
    op: str
    left: object
    right: object


@dataclass(frozen=True)
class Rule:
    head: Atom
    conds: tuple


def value_key(value):
    """Sort key: all numbers come before all names."""
    return (isinstance(value, str), value)


def row_key(values):
    return tuple(value_key(v) for v in values)


def term_text(term, binding):
    if term is ANY:
        return "_"
    if isinstance(term, Var):
        return str(binding[term.name]) if term.name in binding else term.name
    return str(term)


def atom_text(atom, binding=None):
    binding = binding or {}
    if not atom.terms:
        return atom.relation
    inner = ", ".join(term_text(t, binding) for t in atom.terms)
    return f"{atom.relation}({inner})"


def precedence(expr):
    if not isinstance(expr, BinOp):
        return 3
    return 1 if expr.op in "+-" else 2


def expr_text(expr, binding):
    if not isinstance(expr, BinOp):
        return term_text(expr, binding)
    own = precedence(expr)
    left = expr_text(expr.left, binding)
    right = expr_text(expr.right, binding)
    if precedence(expr.left) < own:
        left = f"({left})"
    if precedence(expr.right) <= own:
        right = f"({right})"
    return f"{left} {expr.op} {right}"


def cond_text(cond, binding=None):
    binding = binding or {}
    if isinstance(cond, Literal):
        return ("not " if cond.negated else "") + atom_text(cond.atom, binding)
    if isinstance(cond, Compare):
        return (f"{term_text(cond.left, binding)} {cond.op} "
                f"{term_text(cond.right, binding)}")
    return f"{term_text(cond.var, binding)} is {expr_text(cond.expr, binding)}"


def conds_text(conds):
    return ", ".join(cond_text(c) for c in conds)


def variables_of(item):
    """All variable names and `_` in a term, atom, expression or condition,
    from left to right."""
    if isinstance(item, Var):
        yield item.name
    elif item is ANY:
        yield "_"
    elif isinstance(item, Atom):
        for term in item.terms:
            yield from variables_of(term)
    elif isinstance(item, Literal):
        yield from variables_of(item.atom)
    elif isinstance(item, (Compare, BinOp)):
        yield from variables_of(item.left)
        yield from variables_of(item.right)
    elif isinstance(item, Assign):
        yield from variables_of(item.var)
        yield from variables_of(item.expr)


def ordered_variables(conds):
    """Variable names in the order of their first occurrence."""
    seen = dict.fromkeys(n for c in conds for n in variables_of(c) if n != "_")
    return list(seen)


# -------------------------------------------------------------------- parsing

TOKEN_RE = re.compile(r" +|([A-Za-z0-9_]+)|(!=|<=|>=|[(),=<>+\-*/])|(.)")
COMPARISONS = {"=", "!=", "<", "<=", ">", ">="}


@dataclass
class Token:
    text: str
    kind: str       # name, var, number, any, word (reserved), symbol, end
    column: int


def tokenize(line, start):
    tokens = []
    for match in TOKEN_RE.finditer(line, start):
        word, symbol, other = match.groups()
        column = match.start() + 1
        if other is not None:
            raise CommandError(f"column {column}: unexpected character {other}")
        if symbol:
            tokens.append(Token(symbol, "symbol", column))
        elif word:
            tokens.append(Token(word, classify(word, column), column))
    tokens.append(Token("", "end", len(line.rstrip(" ")) + 1))
    return tokens


def classify(word, column):
    if word in RESERVED:
        return "word"
    if word == "_":
        return "any"
    if NAME_RE.fullmatch(word):
        return "name"
    if VARIABLE_RE.fullmatch(word):
        return "var"
    if word.isdigit():
        if int(word) > MAX_NUMBER:
            raise CommandError(f"column {column}: number too large")
        return "number"
    raise CommandError(f"column {column}: bad word {word}")


class Parser:
    def __init__(self, line, start):
        self.tokens = tokenize(line, start)
        self.pos = 0

    @property
    def token(self):
        return self.tokens[self.pos]

    def fail(self):
        token = self.token
        what = "end" if token.kind == "end" else token.text
        raise CommandError(f"column {token.column}: unexpected {what}")

    def advance(self):
        token = self.token
        self.pos += 1
        return token

    def accept(self, text):
        if self.token.text == text and self.token.kind != "end":
            self.pos += 1
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def end(self):
        if self.token.kind != "end":
            self.fail()

    def comma_list(self, item):
        items = [item()]
        while self.accept(","):
            items.append(item())
        return items

    def term(self, allow_any=True):
        token = self.token
        if token.kind == "name":
            result = token.text
        elif token.kind == "var":
            result = Var(token.text)
        elif token.kind == "number":
            result = int(token.text)
        elif token.kind == "any" and allow_any:
            result = ANY
        elif token.text == "-":
            self.advance()
            if self.token.kind != "number":
                self.fail()
            result = -int(self.token.text)
        else:
            self.fail()
        self.advance()
        return result

    def atom(self):
        if self.token.kind != "name":
            self.fail()
        relation = self.advance().text
        terms = []
        if self.accept("("):
            terms = self.comma_list(self.term)
            self.expect(")")
        return Atom(relation, tuple(terms))

    def cond(self):
        token = self.token
        if token.text == "not":
            self.advance()
            return Literal(self.atom(), True)
        following = self.tokens[min(self.pos + 1, len(self.tokens) - 1)]
        if token.kind == "name" and following.text not in COMPARISONS:
            return Literal(self.atom(), False)
        left = self.term(allow_any=False)
        if isinstance(left, Var) and self.accept("is"):
            return Assign(left, self.expression())
        if self.token.text not in COMPARISONS:
            self.fail()
        op = self.advance().text
        return Compare(op, left, self.term(allow_any=False))

    def expression(self):
        result = self.product()
        while self.token.text in ("+", "-"):
            op = self.advance().text
            result = BinOp(op, result, self.product())
        return result

    def product(self):
        result = self.operand()
        while self.token.text in ("*", "/", "mod"):
            op = self.advance().text
            result = BinOp(op, result, self.operand())
        return result

    def operand(self):
        if self.accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        if self.token.kind not in ("number", "var") and self.token.text != "-":
            self.fail()
        return self.term(allow_any=False)


# ----------------------------------------------------------------- evaluation

class FactStore:
    """Sets of value tuples per relation, with indexes built on demand."""

    def __init__(self, facts=()):
        self.rows = {}
        self.indexes = {}
        for relation, row in facts:
            self.add(relation, row)

    def add(self, relation, row):
        rows = self.rows.setdefault(relation, set())
        if row in rows:
            return
        rows.add(row)
        for positions, index in self.indexes.get(relation, {}).items():
            index.setdefault(tuple(row[i] for i in positions), []).append(row)

    def contains(self, relation, row):
        return row in self.rows.get(relation, ())

    def lookup(self, relation, positions, key):
        """Rows of the relation that have `key` at the given positions."""
        indexes = self.indexes.setdefault(relation, {})
        index = indexes.get(positions)
        if index is None:
            index = indexes[positions] = {}
            for row in self.rows.get(relation, ()):
                index.setdefault(tuple(row[i] for i in positions), []).append(row)
        return index.get(key, ())


def matches(store, atom, binding):
    """Yield (row, extended binding) for every row that the atom fits."""
    positions, key, open_terms = [], [], []
    for i, term in enumerate(atom.terms):
        if term is ANY:
            continue
        if isinstance(term, Var):
            if term.name not in binding:
                open_terms.append((i, term.name))
                continue
            term = binding[term.name]
        positions.append(i)
        key.append(term)
    for row in store.lookup(atom.relation, tuple(positions), tuple(key)):
        extended = bind(open_terms, row, binding)
        if extended is not None:
            yield row, extended


def bind(open_terms, row, binding):
    if not open_terms:
        return binding
    extended = dict(binding)
    for i, name in open_terms:
        if extended.setdefault(name, row[i]) != row[i]:
            return None
    return extended


def match_head(atom, row):
    """The binding under which the atom equals the row, or None."""
    binding = {}
    for term, value in zip(atom.terms, row):
        if isinstance(term, Var):
            if binding.setdefault(term.name, value) != value:
                return None
        elif term != value:
            return None
    return binding


def value_of(term, binding):
    return binding[term.name] if isinstance(term, Var) else term


def calculate(expr, binding):
    """The value of an expression, or None if a step is not possible."""
    if not isinstance(expr, BinOp):
        return value_of(expr, binding)
    left = calculate(expr.left, binding)
    right = calculate(expr.right, binding)
    if not isinstance(left, int) or not isinstance(right, int):
        return None
    if expr.op in ("/", "mod") and right == 0:
        return None
    if expr.op == "+":
        result = left + right
    elif expr.op == "-":
        result = left - right
    elif expr.op == "*":
        result = left * right
    elif expr.op == "/":
        result = left // right
    else:
        result = left % right
    return result if -MAX_NUMBER <= result <= MAX_NUMBER else None


def compare(op, left, right):
    if op == "=":
        return left == right
    if op == "!=":
        return left != right
    a, b = value_key(left), value_key(right)
    if op == "<":
        return a < b
    if op == "<=":
        return a <= b
    if op == ">":
        return a > b
    return a >= b


def solve(conds, binding, positive, negative, start=0, allowed=None):
    """Yield all bindings under which the conditions from `start` on hold.

    Atoms are looked up in `positive`, negated atoms in `negative`.
    `allowed(relation, row)` can restrict the rows used for atoms.
    """
    if start == len(conds):
        yield binding
        return
    cond = conds[start]
    rest = (positive, negative, start + 1, allowed)
    if isinstance(cond, Literal):
        if cond.negated:
            if next(matches(negative, cond.atom, binding), None) is None:
                yield from solve(conds, binding, *rest)
            return
        for row, extended in matches(positive, cond.atom, binding):
            if allowed is None or allowed(cond.atom.relation, row):
                yield from solve(conds, extended, *rest)
    elif isinstance(cond, Compare):
        if compare(cond.op, value_of(cond.left, binding),
                   value_of(cond.right, binding)):
            yield from solve(conds, binding, *rest)
    else:
        value = calculate(cond.expr, binding)
        if value is None:
            return
        name = cond.var.name
        if name not in binding:
            yield from solve(conds, {**binding, name: value}, *rest)
        elif binding[name] == value:
            yield from solve(conds, binding, *rest)


def instances(rule, store, negative, delta):
    """Bindings of a rule; with `delta`, only those that use a new fact."""
    if delta is None:
        yield from solve(rule.conds, {}, store, negative)
        return
    for i, cond in enumerate(rule.conds):
        if not isinstance(cond, Literal) or cond.negated:
            continue
        if cond.atom.relation not in delta.rows:
            continue
        others = rule.conds[:i] + rule.conds[i + 1:]
        for _, binding in matches(delta, cond.atom, {}):
            yield from solve(others, binding, store, negative)


def saturate(rules, store, negative):
    """Apply the rules to `store` until nothing new follows.

    Yields the list of new (relation, row) pairs found by one rule in one
    round, together with the round number.  They are already in the store
    when the next round starts, but not before.
    """
    delta, round_number = None, 1
    while delta is None or delta.rows:
        found = {}
        for rule in rules:
            for binding in instances(rule, store, negative, delta):
                head = rule.head
                row = tuple(value_of(t, binding) for t in head.terms)
                fact = (head.relation, row)
                if fact not in found and not store.contains(*fact):
                    found[fact] = True
                    yield round_number, fact
        for fact in found:
            store.add(*fact)
        delta = FactStore(found)
        round_number += 1


# ------------------------------------------------------------- knowledge base

def compute_layers(rules):
    """Layer of every relation that has a rule, or None if impossible."""
    layers = {rule.head.relation: 1 for rule in rules}
    limit = len(layers)
    changed = True
    while changed:
        changed = False
        for rule in rules:
            head = rule.head.relation
            for cond in rule.conds:
                if not isinstance(cond, Literal):
                    continue
                needed = layers.get(cond.atom.relation, 0) + cond.negated
                if needed > layers[head]:
                    if needed > limit:
                        return None
                    layers[head] = needed
                    changed = True
    return layers


class Model:
    """All facts that follow from a set of given facts and rules."""

    def __init__(self, given, rules):
        self.given = given
        self.rules = rules              # [(number, Rule)] by number
        self.layers = compute_layers([r for _, r in rules])
        self.facts = FactStore(given)
        self.derived = 0
        self._heights = None
        for layer in sorted(set(self.layers.values())):
            active = [r for _, r in rules
                      if self.layers[r.head.relation] == layer]
            for _ in saturate(active, self.facts, self.facts):
                self.derived += 1
                if self.derived > MAX_DERIVED:
                    return

    @property
    def too_big(self):
        return self.derived > MAX_DERIVED

    def heights(self):
        if self._heights is None:
            heights = dict.fromkeys(self.given, 0)
            known = FactStore(self.given)
            rules = [r for _, r in self.rules]
            for height, fact in saturate(rules, known, self.facts):
                heights[fact] = height
            self._heights = heights
        return self._heights

    def justify(self, fact):
        """The rule and variable values used to prove a derived fact."""
        heights = self.heights()
        height = heights[fact]
        relation, row = fact

        def lower(rel, other):
            return heights[rel, other] < height

        for number, rule in self.rules:
            if rule.head.relation != relation:
                continue
            start = match_head(rule.head, row)
            if start is None:
                continue
            names = ordered_variables(rule.conds)
            best = min(
                solve(rule.conds, start, self.facts, self.facts, allowed=lower),
                key=lambda b: row_key(b[n] for n in names), default=None)
            if best is not None:
                return number, rule, best, lower
        raise AssertionError("derived fact without a proof")

    def proof(self, fact):
        """The lines of the proof of a fact."""
        lines, printed = [], set()
        # Entries are (depth, fact) or (depth, text of another condition).
        stack = [(0, fact)]
        while stack:
            depth, item = stack.pop()
            indent = "  " * depth
            if isinstance(item, str):
                lines.append(indent + item)
                continue
            text = atom_text(Atom(*item))
            if item in self.given:
                lines.append(f"{indent}{text}, given")
                continue
            if item in printed:
                lines.append(f"{indent}{text}, see above")
                continue
            printed.add(item)
            number, rule, binding, lower = self.justify(item)
            lines.append(f"{indent}{text}, by rule {number}")
            children = []
            for cond in rule.conds:
                if isinstance(cond, Literal) and not cond.negated:
                    relation = cond.atom.relation
                    row = min(
                        (r for r, _ in matches(self.facts, cond.atom, binding)
                         if lower(relation, r)), key=row_key)
                    children.append((depth + 1, (relation, row)))
                else:
                    children.append((depth + 1, cond_text(cond, binding)))
            stack.extend(reversed(children))
        return lines


class KnowledgeBase:
    def __init__(self):
        self.arity = {}          # relation -> number of terms
        self.given = {}          # (relation, row) -> True, in order
        self.rules = {}          # number -> Rule
        self.nevers = {}         # number -> conditions
        self.rule_count = 0
        self.never_count = 0
        self._model = None

    def changed(self):
        self._model = None

    def model(self, extra=()):
        """The model of the current state, optionally with more given facts."""
        rules = list(self.rules.items())
        if extra:
            model = Model({**self.given, **dict.fromkeys(extra, True)}, rules)
        else:
            if self._model is None:
                self._model = Model(dict(self.given), rules)
            model = self._model
        if model.too_big:
            raise CommandError("too many facts")
        return model


# ---------------------------------------------------------------- text checks

def check_relations(kb, atoms, may_create):
    """Check relation names and term counts; return the new relations."""
    new = {}
    for atom in atoms:
        relation, count = atom.relation, len(atom.terms)
        known = kb.arity.get(relation, new.get(relation))
        if known is None:
            if not may_create:
                raise CommandError(f"no relation {relation}")
            new[relation] = count
        elif known != count:
            raise CommandError(f"{relation} has {known} terms")
    return new


def require_ground(atoms):
    for atom in atoms:
        for name in variables_of(atom):
            raise CommandError(f"{name} is not known")


def require_known(names, known):
    for name in names:
        if name not in known:
            raise CommandError(f"{name} is not known")


def check_conds(conds):
    """Check that variables are bound before use; return the bound ones."""
    known = set()
    for cond in conds:
        if isinstance(cond, Assign):
            require_known(variables_of(cond.expr), known)
            known.add(cond.var.name)
        elif isinstance(cond, Compare):
            require_known(variables_of(cond), known)
        elif cond.negated:
            require_known((n for n in variables_of(cond) if n != "_"), known)
        else:
            known.update(n for n in variables_of(cond) if n != "_")
    return known


def atoms_of(conds):
    return [c.atom for c in conds if isinstance(c, Literal)]


def answers(model, conds):
    """The variable names and the sorted distinct answers."""
    names = ordered_variables(conds)
    found = {tuple(b[n] for n in names)
             for b in solve(conds, {}, model.facts, model.facts)}
    return names, sorted(found, key=row_key)


def assignment_text(names, values):
    return ", ".join(f"{n} = {v}" for n, v in zip(names, values))


# ------------------------------------------------------------------- commands

class Interpreter:
    TEXT_COMMANDS = {"fact", "forget", "rule", "never", "ask", "suppose",
                     "count", "why"}
    FIELD_COUNTS = {"drop": 2, "facts": 1, "rules": 0, "check": 0,
                    "relations": 0}

    def __init__(self, out):
        self.kb = KnowledgeBase()
        self.out = out

    def say(self, text):
        self.out.append(text)

    def run(self, lines):
        for number, line in enumerate(lines, 1):
            words = line.split()
            if not words or words[0].startswith("#"):
                continue
            try:
                self.execute(line, words)
            except CommandError as error:
                self.say(f"line {number}: {error}")

    def execute(self, line, words):
        command, fields = words[0], words[1:]
        if command in self.TEXT_COMMANDS:
            if not fields:
                raise CommandError("wrong number of fields")
            start = len(line) - len(line.lstrip(" ")) + len(command)
            getattr(self, "do_" + command)(Parser(line, start))
        elif command in self.FIELD_COUNTS:
            if len(fields) != self.FIELD_COUNTS[command]:
                raise CommandError("wrong number of fields")
            getattr(self, "do_" + command)(*fields)
        else:
            raise CommandError(f"unknown command {command}")

    # -- changing the knowledge base

    def do_fact(self, parser):
        atoms = parser.comma_list(parser.atom)
        parser.end()
        new = check_relations(self.kb, atoms, may_create=True)
        require_ground(atoms)
        self.kb.arity.update(new)
        before = len(self.kb.given)
        for atom in atoms:
            self.kb.given[atom.relation, atom.terms] = True
        self.kb.changed()
        self.say(f"{len(self.kb.given) - before} new facts")

    def do_forget(self, parser):
        atoms = parser.comma_list(parser.atom)
        parser.end()
        check_relations(self.kb, atoms, may_create=False)
        store = FactStore(self.kb.given)
        gone = {(atom.relation, row)
                for atom in atoms for row, _ in matches(store, atom, {})}
        for fact in gone:
            del self.kb.given[fact]
        self.kb.changed()
        self.say(f"{len(gone)} facts gone")

    def do_rule(self, parser):
        head = parser.atom()
        parser.expect("if")
        conds = tuple(parser.comma_list(parser.cond))
        parser.end()
        new = check_relations(self.kb, [head] + atoms_of(conds), True)
        known = check_conds(conds)
        require_known(variables_of(head), known)
        rule = Rule(head, conds)
        if compute_layers(list(self.kb.rules.values()) + [rule]) is None:
            raise CommandError(
                f"{head.relation} depends on its own negation")
        self.kb.arity.update(new)
        self.kb.rule_count += 1
        self.kb.rules[self.kb.rule_count] = rule
        self.kb.changed()
        self.say(f"rule {self.kb.rule_count}")

    def do_never(self, parser):
        conds = tuple(parser.comma_list(parser.cond))
        parser.end()
        new = check_relations(self.kb, atoms_of(conds), True)
        check_conds(conds)
        self.kb.arity.update(new)
        self.kb.never_count += 1
        self.kb.nevers[self.kb.never_count] = conds
        self.say(f"never {self.kb.never_count}")

    def do_drop(self, what, number):
        if what not in ("rule", "never"):
            raise CommandError(f"bad field {what}")
        if not (number.isdigit() and 1 <= int(number) <= 9999):
            raise CommandError(f"bad field {number}")
        table = self.kb.rules if what == "rule" else self.kb.nevers
        if table.pop(int(number), None) is None:
            raise CommandError(f"no {what} {int(number)}")
        if what == "rule":
            self.kb.changed()

    # -- questions

    def do_ask(self, parser):
        conds = tuple(parser.comma_list(parser.cond))
        parser.end()
        check_relations(self.kb, atoms_of(conds), False)
        check_conds(conds)
        self.show_answers(self.kb.model(), conds)

    def do_suppose(self, parser):
        atoms = parser.comma_list(parser.atom)
        parser.expect("then")
        conds = tuple(parser.comma_list(parser.cond))
        parser.end()
        check_relations(self.kb, atoms + atoms_of(conds), False)
        require_ground(atoms)
        check_conds(conds)
        extra = [(a.relation, a.terms) for a in atoms]
        self.show_answers(self.kb.model(extra), conds)

    def show_answers(self, model, conds):
        names, found = answers(model, conds)
        if not found:
            self.say("no")
        elif not names:
            self.say("yes")
        else:
            for row in found:
                self.say(assignment_text(names, row))
            self.say(f"{len(found)} answers")

    def do_count(self, parser):
        conds = tuple(parser.comma_list(parser.cond))
        parser.expect("by")

        def variable():
            if parser.token.kind != "var":
                parser.fail()
            return parser.advance().text

        by = parser.comma_list(variable)
        parser.end()
        check_relations(self.kb, atoms_of(conds), False)
        require_known(by, check_conds(conds))
        names, found = answers(self.kb.model(), conds)
        places = [names.index(n) for n in by]
        groups = {}
        for row in found:
            key = tuple(row[i] for i in places)
            groups[key] = groups.get(key, 0) + 1
        for key in sorted(groups, key=row_key):
            self.say(f"{assignment_text(by, key)}: {groups[key]}")
        self.say(f"{len(groups)} groups")

    def do_why(self, parser):
        atom = parser.atom()
        parser.end()
        check_relations(self.kb, [atom], False)
        require_ground([atom])
        model = self.kb.model()
        if not model.facts.contains(atom.relation, atom.terms):
            self.say("no")
            return
        self.out.extend(model.proof((atom.relation, atom.terms)))

    def do_facts(self, relation):
        if relation in RESERVED or not NAME_RE.fullmatch(relation):
            raise CommandError(f"bad field {relation}")
        if relation not in self.kb.arity:
            raise CommandError(f"no relation {relation}")
        model = self.kb.model()
        rows = sorted(model.facts.rows.get(relation, ()), key=row_key)
        for row in rows:
            suffix = ", given" if (relation, row) in model.given else ""
            self.say(atom_text(Atom(relation, row)) + suffix)
        self.say(f"{len(rows)} facts")

    def do_rules(self):
        for number, rule in self.kb.rules.items():
            self.say(f"rule {number}: {atom_text(rule.head)} if "
                     f"{conds_text(rule.conds)}")
        for number, conds in self.kb.nevers.items():
            self.say(f"never {number}: {conds_text(conds)}")
        if not self.kb.rules and not self.kb.nevers:
            self.say("no rules")

    def do_check(self):
        model = self.kb.model()
        if not self.kb.nevers:
            self.say("nothing to check")
        for number, conds in self.kb.nevers.items():
            names, found = answers(model, conds)
            if not found:
                self.say(f"never {number}: holds")
            elif not names:
                self.say(f"never {number}: broken")
            else:
                for row in found:
                    self.say(f"never {number}: {assignment_text(names, row)}")

    def do_relations(self):
        model = self.kb.model()
        given = {}
        for relation, _ in model.given:
            given[relation] = given.get(relation, 0) + 1
        for relation in sorted(self.kb.arity):
            count = given.get(relation, 0)
            derived = len(model.facts.rows.get(relation, ())) - count
            self.say(f"{relation}/{self.kb.arity[relation]}: {count} given, "
                     f"{derived} derived, layer {model.layers.get(relation, 0)}")
        if not self.kb.arity:
            self.say("no relations")


def main():
    sys.setrecursionlimit(20000)
    out = []
    Interpreter(out).run(sys.stdin.read().split("\n"))
    sys.stdout.write("".join(line + "\n" for line in out))


if __name__ == "__main__":
    main()
