#!/usr/bin/env python3
"""Keep facts and rules and answer questions about what follows from them.

Layout of this file:
  * tokenizer and parser for the texts of the commands,
  * printing of atoms, conditions and expressions,
  * the evaluation engine (indexed fact sets, compiled conditions,
    semi-naive saturation),
  * the knowledge base and its commands.
"""

import re
import sys
from collections import namedtuple

MAX_NUMBER = 999999
MAX_DERIVED = 2000
RESERVED = {"if", "not", "is", "mod", "then", "by"}
COMPARE_OPS = {"=", "!=", "<", "<=", ">", ">="}
PRECEDENCE = {"+": 1, "-": 1, "*": 2, "/": 2, "mod": 2}
END = "end of text"


class CommandError(Exception):
    """An error to be reported for the current command line."""


class TooManyFacts(Exception):
    pass


# --------------------------------------------------------------------------
# Syntax tree
# --------------------------------------------------------------------------

Var = namedtuple("Var", "name")
Wildcard = namedtuple("Wildcard", "")
Atom = namedtuple("Atom", "relation terms")       # constants are int or str
Positive = namedtuple("Positive", "atom")
Negative = namedtuple("Negative", "atom")
Compare = namedtuple("Compare", "left op right")
Assign = namedtuple("Assign", "var expr")
Binary = namedtuple("Binary", "op left right")    # leaves are int or Var

WILDCARD = Wildcard()

Token = namedtuple("Token", "kind text column")


# --------------------------------------------------------------------------
# Tokenizer and parser
# --------------------------------------------------------------------------

TOKEN_RE = re.compile(r" +|(?P<word>[A-Za-z0-9_]+)|(?P<symbol>!=|<=|>=|[(),=<>+\-*/])")


def classify_word(word, column):
    if word in RESERVED:
        return word
    if word == "_":
        return "_"
    if re.fullmatch(r"[0-9]+", word):
        if int(word) > MAX_NUMBER:
            raise CommandError(f"column {column}: number too large")
        return "number"
    if re.fullmatch(r"[a-z][a-z0-9_]*", word):
        return "name"
    if re.fullmatch(r"[A-Z][A-Za-z0-9_]*", word):
        return "variable"
    raise CommandError(f"column {column}: bad word {word}")


def tokenize(line, start):
    """Cut line[start:] into tokens; columns refer to the whole line."""
    tokens = []
    pos = start
    while pos < len(line):
        match = TOKEN_RE.match(line, pos)
        if not match:
            raise CommandError(f"column {pos + 1}: unexpected character {line[pos]}")
        if match.group("word"):
            word = match.group("word")
            tokens.append(Token(classify_word(word, pos + 1), word, pos + 1))
        elif match.group("symbol"):
            symbol = match.group("symbol")
            tokens.append(Token(symbol, symbol, pos + 1))
        pos = match.end()
    tokens.append(Token(END, END, len(line.rstrip(" ")) + 1))
    return tokens


class Parser:
    """Predictive parser: fails at the first token that cannot continue."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    @property
    def kind(self):
        return self.tokens[self.pos].kind

    def fail(self):
        token = self.tokens[self.pos]
        what = "end" if token.kind == END else token.text
        raise CommandError(f"column {token.column}: unexpected {what}")

    def accept(self, kind):
        if self.kind == kind:
            self.pos += 1
            return True
        return False

    def expect(self, kind):
        token = self.tokens[self.pos]
        if token.kind != kind:
            self.fail()
        self.pos += 1
        return token

    def finish(self):
        if self.kind != END:
            self.fail()

    def comma_list(self, item):
        items = [item()]
        while self.accept(","):
            items.append(item())
        return items

    def term(self, wildcard_allowed=True):
        token = self.tokens[self.pos]
        if token.kind == "name":
            value = token.text
        elif token.kind == "number":
            value = int(token.text)
        elif token.kind == "variable":
            value = Var(token.text)
        elif token.kind == "_" and wildcard_allowed:
            value = WILDCARD
        elif token.kind == "-":
            self.pos += 1
            return -int(self.expect("number").text)
        else:
            self.fail()
        self.pos += 1
        return value

    def atom_after_name(self, name):
        terms = []
        if self.accept("("):
            terms = self.comma_list(self.term)
            self.expect(")")
        return Atom(name, tuple(terms))

    def atom(self):
        return self.atom_after_name(self.expect("name").text)

    def condition(self):
        token = self.tokens[self.pos]
        if self.accept("not"):
            return Negative(self.atom())
        if token.kind == "name":
            self.pos += 1
            if self.kind in COMPARE_OPS:
                return self.comparison(token.text)
            return Positive(self.atom_after_name(token.text))
        if token.kind == "variable":
            self.pos += 1
            if self.accept("is"):
                return Assign(Var(token.text), self.expression())
            return self.comparison(Var(token.text))
        if token.kind in ("number", "-"):
            return self.comparison(self.term(wildcard_allowed=False))
        self.fail()

    def comparison(self, left):
        op = self.kind
        if op not in COMPARE_OPS:
            self.fail()
        self.pos += 1
        return Compare(left, op, self.term(wildcard_allowed=False))

    def expression(self):
        node = self.product()
        while self.kind in ("+", "-"):
            op = self.kind
            self.pos += 1
            node = Binary(op, node, self.product())
        return node

    def product(self):
        node = self.factor()
        while self.kind in ("*", "/", "mod"):
            op = self.kind
            self.pos += 1
            node = Binary(op, node, self.factor())
        return node

    def factor(self):
        if self.accept("("):
            node = self.expression()
            self.expect(")")
            return node
        if self.kind in ("number", "variable", "-"):
            return self.term()
        self.fail()


# --------------------------------------------------------------------------
# Printing
# --------------------------------------------------------------------------

def format_term(term, values):
    if isinstance(term, Var):
        return str(values[term.name]) if term.name in values else term.name
    if isinstance(term, Wildcard):
        return "_"
    return str(term)


def format_atom(atom, values={}):
    if not atom.terms:
        return atom.relation
    inner = ", ".join(format_term(t, values) for t in atom.terms)
    return f"{atom.relation}({inner})"


def format_expression(node, values):
    if not isinstance(node, Binary):
        return format_term(node, values)
    rank = PRECEDENCE[node.op]
    parts = []
    for child, is_right in ((node.left, False), (node.right, True)):
        text = format_expression(child, values)
        if isinstance(child, Binary):
            child_rank = PRECEDENCE[child.op]
            if child_rank < rank or (is_right and child_rank == rank):
                text = f"({text})"
        parts.append(text)
    return f"{parts[0]} {node.op} {parts[1]}"


def format_condition(cond, values={}):
    if isinstance(cond, Positive):
        return format_atom(cond.atom, values)
    if isinstance(cond, Negative):
        return "not " + format_atom(cond.atom, values)
    if isinstance(cond, Compare):
        return (f"{format_term(cond.left, values)} {cond.op} "
                f"{format_term(cond.right, values)}")
    return f"{format_term(cond.var, values)} is {format_expression(cond.expr, values)}"


def format_conditions(conds):
    return ", ".join(format_condition(c) for c in conds)


# --------------------------------------------------------------------------
# Variables
# --------------------------------------------------------------------------

def expression_variables(node):
    if isinstance(node, Binary):
        yield from expression_variables(node.left)
        yield from expression_variables(node.right)
    elif isinstance(node, (Var, Wildcard)):
        yield node


def condition_terms(cond):
    """All variables and wildcards of a condition, in the order of the text."""
    if isinstance(cond, (Positive, Negative)):
        terms = cond.atom.terms
    elif isinstance(cond, Compare):
        terms = (cond.left, cond.right)
    else:
        yield cond.var
        yield from expression_variables(cond.expr)
        return
    for term in terms:
        if isinstance(term, (Var, Wildcard)):
            yield term


def variables_of(conds):
    """Variable names in the order of their first occurrence."""
    names = {}
    for cond in conds:
        for term in condition_terms(cond):
            if isinstance(term, Var):
                names.setdefault(term.name)
    return list(names)


def term_name(term):
    return term.name if isinstance(term, Var) else "_"


def require_ground(atoms):
    for atom in atoms:
        for term in atom.terms:
            if isinstance(term, (Var, Wildcard)):
                raise CommandError(f"{term_name(term)} is not known")


def check_conditions(conds):
    """Check that everything is known when needed; return the known names."""
    known = set()

    def require(terms):
        for term in terms:
            if isinstance(term, Var) and term.name not in known:
                raise CommandError(f"{term.name} is not known")

    for cond in conds:
        if isinstance(cond, Positive):
            known.update(t.name for t in cond.atom.terms if isinstance(t, Var))
        elif isinstance(cond, Assign):
            require(expression_variables(cond.expr))
            known.add(cond.var.name)
        else:
            require(condition_terms(cond))
    return known


# --------------------------------------------------------------------------
# Evaluation
# --------------------------------------------------------------------------

def sort_key(value):
    return (0, value, "") if isinstance(value, int) else (1, 0, value)


def row_key(row):
    return tuple(map(sort_key, row))


class FactSet:
    """The facts of one relation, with indexes built on demand."""

    def __init__(self, rows=()):
        self.rows = set(rows)
        self.indexes = {}

    def add(self, row):
        self.rows.add(row)
        for positions, index in self.indexes.items():
            index.setdefault(tuple(row[i] for i in positions), []).append(row)

    def lookup(self, positions, key):
        if not positions:
            return self.rows
        index = self.indexes.get(positions)
        if index is None:
            index = self.indexes[positions] = {}
            for row in self.rows:
                index.setdefault(tuple(row[i] for i in positions), []).append(row)
        return index.get(key, ())


EMPTY = FactSet()


def calculate(node, env, slots):
    """Value of an expression, or None if a step is not possible."""
    if isinstance(node, Var):
        value = env[slots[node.name]]
        return value if isinstance(value, int) else None
    if not isinstance(node, Binary):
        return node
    left = calculate(node.left, env, slots)
    right = calculate(node.right, env, slots)
    if left is None or right is None:
        return None
    op = node.op
    if op in ("/", "mod") and right == 0:
        return None
    if op == "+":
        result = left + right
    elif op == "-":
        result = left - right
    elif op == "*":
        result = left * right
    elif op == "/":
        result = left // right
    else:
        result = left % right
    return result if -MAX_NUMBER <= result <= MAX_NUMBER else None


def compare(left, op, right):
    if op == "=":
        return left == right
    if op == "!=":
        return left != right
    a, b = sort_key(left), sort_key(right)
    if op == "<":
        return a < b
    if op == "<=":
        return a <= b
    if op == ">":
        return a > b
    return a >= b


class Query:
    """Conditions compiled for evaluation.

    An environment is a tuple with one slot per variable. `first` names the
    index of a positive atom that is to be moved to the front and read from
    a different source (used for semi-naive evaluation); this is safe since
    a positive atom needs nothing to be known before it.
    """

    def __init__(self, conds, prebound=(), first=None):
        self.names = variables_of(conds)
        self.slots = {name: i for i, name in enumerate(self.names)}
        order = list(range(len(conds)))
        if first is not None:
            order.remove(first)
            order.insert(0, first)
        bound = set(prebound)
        self.steps = []
        for number in order:
            cond = conds[number]
            if isinstance(cond, (Positive, Negative)):
                self.steps.append(self.atom_step(cond, bound, number == first))
            elif isinstance(cond, Assign):
                self.steps.append(("is", cond, cond.var.name in bound))
                bound.add(cond.var.name)
            else:
                self.steps.append(("compare", cond))

    def atom_step(self, cond, bound, use_delta):
        positions, sources, binds, checks = [], [], [], []
        new = {}
        for i, term in enumerate(cond.atom.terms):
            if isinstance(term, Wildcard):
                continue
            if isinstance(term, Var):
                if term.name in bound:
                    positions.append(i)
                    sources.append((self.slots[term.name], None))
                elif term.name in new:
                    checks.append((new[term.name], i))
                else:
                    new[term.name] = i
                    binds.append((i, self.slots[term.name]))
            else:
                positions.append(i)
                sources.append((None, term))
        kind = "not" if isinstance(cond, Negative) else "atom"
        if kind == "atom":
            bound.update(new)
        return (kind, cond.atom.relation, tuple(positions), sources, binds,
                checks, use_delta)

    def run(self, facts, initial=None, delta=None, negated=None):
        """Return the set of environments for which all conditions hold."""
        negated = facts if negated is None else negated
        initial = initial or {}
        envs = {tuple(initial.get(name) for name in self.names)}
        for step in self.steps:
            if not envs:
                break
            kind = step[0]
            if kind == "atom":
                _, relation, positions, sources, binds, checks, use_delta = step
                table = (delta if use_delta else facts).get(relation, EMPTY)
                result = set()
                for env in envs:
                    key = tuple(value if slot is None else env[slot]
                                for slot, value in sources)
                    for row in table.lookup(positions, key):
                        if checks and any(row[a] != row[b] for a, b in checks):
                            continue
                        if binds:
                            extended = list(env)
                            for i, slot in binds:
                                extended[slot] = row[i]
                            result.add(tuple(extended))
                        else:
                            result.add(env)
                            break
                envs = result
            elif kind == "not":
                _, relation, positions, sources, _, _, _ = step
                table = negated.get(relation, EMPTY)
                envs = {
                    env for env in envs
                    if not table.lookup(positions, tuple(
                        value if slot is None else env[slot]
                        for slot, value in sources))
                }
            elif kind == "compare":
                cond = step[1]
                envs = {
                    env for env in envs
                    if compare(self.value(cond.left, env), cond.op,
                               self.value(cond.right, env))
                }
            else:
                _, cond, known = step
                slot = self.slots[cond.var.name]
                result = set()
                for env in envs:
                    value = calculate(cond.expr, env, self.slots)
                    if value is None:
                        continue
                    if known:
                        if env[slot] == value:
                            result.add(env)
                    else:
                        result.add(env[:slot] + (value,) + env[slot + 1:])
                envs = result
        return envs

    def value(self, term, env):
        return env[self.slots[term.name]] if isinstance(term, Var) else term


def answers(conds, facts):
    query = Query(conds)
    return query.names, sorted(query.run(facts), key=row_key)


def format_answer(names, row):
    return ", ".join(f"{name} = {value}" for name, value in zip(names, row))


class Rule:
    def __init__(self, head, conds):
        self.head = head
        self.conds = conds
        self.atom_indexes = [i for i, c in enumerate(conds)
                             if isinstance(c, Positive)]
        self.full = Query(conds)
        self._delta_queries = {}

    def delta_query(self, index):
        if index not in self._delta_queries:
            self._delta_queries[index] = Query(self.conds, first=index)
        return self._delta_queries[index]

    def heads(self, query, envs):
        for env in envs:
            yield tuple(env[query.slots[t.name]] if isinstance(t, Var) else t
                        for t in self.head.terms)


def saturate(rules, facts, negated):
    """Apply the rules round by round until nothing new follows.

    `facts` is extended in place; each round yields the list of new
    (relation, row) pairs, which are added after the round is over.
    """
    delta = None
    while True:
        new = {}
        for rule in rules:
            if delta is None:
                runs = [(rule.full, None)]
            else:
                runs = [(rule.delta_query(i), delta)
                        for i in rule.atom_indexes
                        if rule.conds[i].atom.relation in delta]
            relation = rule.head.relation
            table = facts.get(relation, EMPTY)
            for query, source in runs:
                envs = query.run(facts, delta=source, negated=negated)
                for row in rule.heads(query, envs):
                    if row not in table.rows:
                        new.setdefault((relation, row))
        if not new:
            return
        delta = {}
        for relation, row in new:
            facts.setdefault(relation, FactSet()).add(row)
            delta.setdefault(relation, FactSet()).add(row)
        yield list(new)


def compute_layers(rules):
    """Layers of the relations that have rules, or None if impossible."""
    layers = {rule.head.relation: 1 for rule in rules}
    limit = len(layers)
    edges = set()
    for rule in rules:
        for cond in rule.conds:
            if isinstance(cond, (Positive, Negative)):
                edges.add((rule.head.relation, cond.atom.relation,
                           int(isinstance(cond, Negative))))
    changed = True
    while changed:
        changed = False
        for head, body, step in edges:
            needed = layers.get(body, 0) + step
            if needed > layers[head]:
                if needed > limit:
                    return None
                layers[head] = needed
                changed = True
    return layers


# --------------------------------------------------------------------------
# Knowledge base and commands
# --------------------------------------------------------------------------

TEXT_COMMANDS = {"fact", "forget", "rule", "never", "ask", "suppose", "count", "why"}
FIELD_COUNTS = {"drop": 2, "facts": 1, "rules": 0, "check": 0, "relations": 0}


class KnowledgeBase:
    def __init__(self, output):
        self.out = output
        self.arity = {}
        self.given = {}          # relation -> set of rows
        self.rules = {}          # number -> Rule
        self.nevers = {}         # number -> list of conditions
        self.rule_count = 0
        self.never_count = 0
        self.cache = None

    # -- the model -------------------------------------------------------

    def build_model(self, extra=()):
        """All facts that follow, as relation -> FactSet."""
        facts = {rel: FactSet(rows) for rel, rows in self.given.items()}
        for relation, row in extra:
            facts.setdefault(relation, FactSet()).add(row)
        rules = list(self.rules.values())
        layers = compute_layers(rules)
        derived = 0
        for layer in sorted(set(layers.values())):
            group = [r for r in rules if layers[r.head.relation] == layer]
            for new in saturate(group, facts, facts):
                derived += len(new)
                if derived > MAX_DERIVED:
                    raise TooManyFacts
        return facts

    def model(self):
        if self.cache is None:
            try:
                self.cache = self.build_model()
            except TooManyFacts:
                self.cache = TooManyFacts
        if self.cache is TooManyFacts:
            raise TooManyFacts
        return self.cache

    # -- checks ----------------------------------------------------------

    def check_relations(self, atoms, may_be_new):
        """Check relations and numbers of terms; return the new relations."""
        new = {}
        for atom in atoms:
            count = self.arity.get(atom.relation, new.get(atom.relation))
            if count is None:
                if not may_be_new:
                    raise CommandError(f"no relation {atom.relation}")
                new[atom.relation] = len(atom.terms)
            elif count != len(atom.terms):
                raise CommandError(f"{atom.relation} has {count} terms")
        return new

    # -- commands with a text ---------------------------------------------

    def run_text_command(self, word, line, start):
        parser = Parser(tokenize(line, start))
        getattr(self, "do_" + word)(parser)

    @staticmethod
    def atoms_in(conds):
        return [c.atom for c in conds if isinstance(c, (Positive, Negative))]

    def do_fact(self, parser):
        atoms = parser.comma_list(parser.atom)
        parser.finish()
        new = self.check_relations(atoms, True)
        require_ground(atoms)
        self.arity.update(new)
        added = 0
        for atom in atoms:
            rows = self.given.setdefault(atom.relation, set())
            if atom.terms not in rows:
                rows.add(atom.terms)
                added += 1
        self.cache = None
        self.out(f"{added} new facts")

    def do_forget(self, parser):
        atoms = parser.comma_list(parser.atom)
        parser.finish()
        self.check_relations(atoms, False)
        gone = set()
        for atom in atoms:
            query = Query([Positive(atom)])
            for row in self.given.get(atom.relation, ()):
                if query.run({atom.relation: FactSet([row])}):
                    gone.add((atom.relation, row))
        for relation, row in gone:
            self.given[relation].remove(row)
        self.cache = None
        self.out(f"{len(gone)} facts gone")

    def do_rule(self, parser):
        head = parser.atom()
        parser.expect("if")
        conds = parser.comma_list(parser.condition)
        parser.finish()
        new = self.check_relations([head] + self.atoms_in(conds), True)
        known = check_conditions(conds)
        for term in head.terms:
            if isinstance(term, Wildcard) or (
                    isinstance(term, Var) and term.name not in known):
                raise CommandError(f"{term_name(term)} is not known")
        rule = Rule(head, conds)
        if compute_layers(list(self.rules.values()) + [rule]) is None:
            raise CommandError(f"{head.relation} depends on its own negation")
        self.arity.update(new)
        self.rule_count += 1
        self.rules[self.rule_count] = rule
        self.cache = None
        self.out(f"rule {self.rule_count}")

    def do_never(self, parser):
        conds = parser.comma_list(parser.condition)
        parser.finish()
        new = self.check_relations(self.atoms_in(conds), True)
        check_conditions(conds)
        self.arity.update(new)
        self.never_count += 1
        self.nevers[self.never_count] = conds
        self.out(f"never {self.never_count}")

    def print_answers(self, conds, facts):
        names, rows = answers(conds, facts)
        if not rows:
            self.out("no")
        elif not names:
            self.out("yes")
        else:
            for row in rows:
                self.out(format_answer(names, row))
            self.out(f"{len(rows)} answers")

    def do_ask(self, parser):
        conds = parser.comma_list(parser.condition)
        parser.finish()
        self.check_relations(self.atoms_in(conds), False)
        check_conditions(conds)
        self.print_answers(conds, self.model())

    def do_suppose(self, parser):
        atoms = parser.comma_list(parser.atom)
        parser.expect("then")
        conds = parser.comma_list(parser.condition)
        parser.finish()
        self.check_relations(atoms + self.atoms_in(conds), False)
        require_ground(atoms)
        check_conditions(conds)
        model = self.build_model((a.relation, a.terms) for a in atoms)
        self.print_answers(conds, model)

    def do_count(self, parser):
        conds = parser.comma_list(parser.condition)
        parser.expect("by")
        by = parser.comma_list(lambda: parser.expect("variable").text)
        parser.finish()
        self.check_relations(self.atoms_in(conds), False)
        known = check_conditions(conds)
        for name in by:
            if name not in known:
                raise CommandError(f"{name} is not known")
        names, rows = answers(conds, self.model())
        columns = [names.index(name) for name in by]
        groups = {}
        for row in rows:
            key = tuple(row[i] for i in columns)
            groups[key] = groups.get(key, 0) + 1
        for key in sorted(groups, key=row_key):
            self.out(f"{format_answer(by, key)}: {groups[key]}")
        self.out(f"{len(groups)} groups")

    def do_why(self, parser):
        atom = parser.atom()
        parser.finish()
        self.check_relations([atom], False)
        require_ground([atom])
        model = self.model()
        if atom.terms not in model.get(atom.relation, EMPTY).rows:
            self.out("no")
            return
        Prover(self, model).explain(atom.relation, atom.terms, self.out)

    # -- commands with fields ---------------------------------------------

    def run_field_command(self, word, fields):
        if len(fields) != FIELD_COUNTS[word]:
            raise CommandError("wrong number of fields")
        if word == "drop":
            kind, number = fields
            if kind not in ("rule", "never"):
                raise CommandError(f"bad field {kind}")
            if not (re.fullmatch(r"[0-9]+", number) and 1 <= int(number) <= 9999):
                raise CommandError(f"bad field {number}")
            self.drop(kind, int(number))
        elif word == "facts":
            relation = fields[0]
            if not re.fullmatch(r"[a-z][a-z0-9_]*", relation) or relation in RESERVED:
                raise CommandError(f"bad field {relation}")
            self.list_facts(relation)
        else:
            getattr(self, "list_" + word)()

    def drop(self, kind, number):
        table = self.rules if kind == "rule" else self.nevers
        if number not in table:
            raise CommandError(f"no {kind} {number}")
        del table[number]
        if kind == "rule":
            self.cache = None

    def list_facts(self, relation):
        if relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        rows = self.model().get(relation, EMPTY).rows
        given = self.given.get(relation, set())
        for row in sorted(rows, key=row_key):
            suffix = ", given" if row in given else ""
            self.out(format_atom(Atom(relation, row)) + suffix)
        self.out(f"{len(rows)} facts")

    def list_rules(self):
        for number, rule in self.rules.items():
            self.out(f"rule {number}: {format_atom(rule.head)} if "
                     f"{format_conditions(rule.conds)}")
        for number, conds in self.nevers.items():
            self.out(f"never {number}: {format_conditions(conds)}")
        if not self.rules and not self.nevers:
            self.out("no rules")

    def list_check(self):
        model = self.model()
        for number, conds in self.nevers.items():
            names, rows = answers(conds, model)
            if not rows:
                self.out(f"never {number}: holds")
            elif not names:
                self.out(f"never {number}: broken")
            else:
                for row in rows:
                    self.out(f"never {number}: {format_answer(names, row)}")
        if not self.nevers:
            self.out("nothing to check")

    def list_relations(self):
        model = self.model()
        layers = compute_layers(list(self.rules.values()))
        for name in sorted(self.arity):
            given = len(self.given.get(name, ()))
            total = len(model.get(name, EMPTY).rows)
            self.out(f"{name}/{self.arity[name]}: {given} given, "
                     f"{total - given} derived, layer {layers.get(name, 0)}")
        if not self.arity:
            self.out("no relations")


class Prover:
    """Finds heights of facts and prints proofs."""

    def __init__(self, base, model):
        self.base = base
        self.model = model
        self.height = {(rel, row): 0
                       for rel, rows in base.given.items() for row in rows}
        known = {rel: FactSet(rows) for rel, rows in base.given.items()}
        rounds = saturate(list(base.rules.values()), known, model)
        for level, new in enumerate(rounds, start=1):
            for key in new:
                self.height[key] = level

    def facts_below(self, limit):
        facts = {}
        for (relation, row), height in self.height.items():
            if height < limit:
                facts.setdefault(relation, FactSet()).add(row)
        return facts

    def find_way(self, relation, row, facts):
        """The rule, the values and the used facts for a derived fact."""
        for number, rule in self.base.rules.items():
            if rule.head.relation != relation:
                continue
            initial = self.bind_head(rule.head, row)
            if initial is None:
                continue
            names = rule.full.names
            query = Query(rule.conds, prebound=initial)
            envs = query.run(facts, initial=initial, negated=self.model)
            if not envs:
                continue
            values = dict(zip(names, min(envs, key=row_key)))
            used = [self.first_fact(c.atom, values, facts)
                    if isinstance(c, Positive) else None
                    for c in rule.conds]
            return number, rule, values, used
        raise AssertionError("a derived fact must have a proof")

    @staticmethod
    def bind_head(head, row):
        values = {}
        for term, value in zip(head.terms, row):
            if isinstance(term, Var):
                if values.setdefault(term.name, value) != value:
                    return None
            elif term != value:
                return None
        return values

    @staticmethod
    def first_fact(atom, values, facts):
        positions, key = [], []
        for i, term in enumerate(atom.terms):
            if isinstance(term, Wildcard):
                continue
            positions.append(i)
            key.append(values[term.name] if isinstance(term, Var) else term)
        rows = facts[atom.relation].lookup(tuple(positions), tuple(key))
        return atom.relation, min(rows, key=row_key)

    def explain(self, relation, row, out):
        levels = {}
        shown = set()
        # Items on the stack: (depth, fact or None, text for other lines).
        stack = [(0, (relation, row), None)]
        while stack:
            depth, fact, text = stack.pop()
            indent = "  " * depth
            if fact is None:
                out(indent + text)
                continue
            name = format_atom(Atom(*fact))
            height = self.height[fact]
            if height == 0:
                out(f"{indent}{name}, given")
                continue
            if fact in shown:
                out(f"{indent}{name}, see above")
                continue
            shown.add(fact)
            if height not in levels:
                levels[height] = self.facts_below(height)
            number, rule, values, used = self.find_way(*fact, levels[height])
            out(f"{indent}{name}, by rule {number}")
            children = [
                (depth + 1, used_fact, None) if used_fact is not None
                else (depth + 1, None, format_condition(cond, values))
                for cond, used_fact in zip(rule.conds, used)
            ]
            stack.extend(reversed(children))


def run(lines, out):
    base = KnowledgeBase(out)
    for number, line in enumerate(lines, start=1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        word = words[0]
        try:
            if word in TEXT_COMMANDS:
                if len(words) == 1:
                    raise CommandError("wrong number of fields")
                start = line.index(word) + len(word)
                base.run_text_command(word, line, start)
            elif word in FIELD_COUNTS:
                base.run_field_command(word, words[1:])
            else:
                raise CommandError(f"unknown command {word}")
        except CommandError as error:
            out(f"line {number}: {error}")
        except TooManyFacts:
            out(f"line {number}: too many facts")


def main():
    sys.setrecursionlimit(10000)
    lines = sys.stdin.read().split("\n")
    run([line.rstrip("\r") for line in lines], print)


if __name__ == "__main__":
    main()
