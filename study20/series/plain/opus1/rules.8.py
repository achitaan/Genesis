"""A small deductive database: facts, rules, constraints and queries."""
import sys
from dataclasses import dataclass, replace
from fractions import Fraction

KEYWORDS = ("if", "not", "is", "mod", "then", "by", "div")
KINDS = ("rule", "never")
SUM_OPERATORS = ("+", "-")
PRODUCT_OPERATORS = ("*", "/", "mod", "div")
COMPARISONS = ("=", "!=", "<", "<=", ">", ">=")
LIMIT = 999999
MAX_DERIVED = 2000
TEXT_COMMANDS = ("fact", "forget", "restore", "rule", "never", "ask", "suppose", "count", "why")
# The commands with fields, and how many of them they can have.
PLAIN_COMMANDS = {
    "drop": (1, 2), "undrop": (2,), "off": (1, 2), "on": (1, 2), "label": (3,), "labels": (0,),
    "facts": (1,), "rules": (0, 1), "check": (0,),
    "relations": (0,), "source": (1,), "sources": (0,), "revoke": (1,),
    "bin": (0,), "empty": (0,), "audit": (0,), "guard": (1,),
}
# The commands that the guard can refuse.
GUARDED_COMMANDS = ("fact", "forget", "restore", "revoke", "rule", "never",
                    "drop", "undrop", "off", "on")


class CommandError(Exception):
    pass


# A value is (0, number, "") or (1, 0, name), so that numbers sort before names.
# The number is an int if it is whole, else a Fraction.
def number_value(number):
    if number.denominator == 1:
        number = int(number)
    return (0, number, "")


def name_value(name):
    return (1, 0, name)


def is_fraction(value):
    return value[0] == 0 and value[1].denominator != 1


def show_value(value):
    if value[0] == 0:
        return str(value[1])
    return value[2]


@dataclass
class Term:
    kind: str          # "value", "var" or "wild"
    value: tuple       # the constant, for kind "value"
    name: str          # the variable name, for kind "var"


@dataclass
class Atom:
    relation: str
    terms: list


@dataclass
class Expr:
    op: str            # "term" or an arithmetic operator
    term: Term
    args: list         # two operands for an operator


@dataclass
class Cond:
    kind: str          # "atom", "not", "cmp" or "is"
    atom: Atom
    op: str
    left: Term
    right: Term
    expr: Expr


@dataclass
class Rule:
    head: Atom
    body: list
    is_on: bool = True
    label: str = ""

    def atoms(self):
        return [self.head] + cond_atoms(self.body)


@dataclass
class Never:
    body: list
    is_on: bool = True
    label: str = ""

    def atoms(self):
        return cond_atoms(self.body)


NO_TERM = Term("wild", number_value(0), "")
NO_ATOM = Atom("", [])
NO_EXPR = Expr("term", NO_TERM, [])


# ---------------------------------------------------------------- reading

@dataclass
class Token:
    text: str
    kind: str          # "name", "var", "number", "wild", "keyword", "symbol", "end"
    column: int


def is_word_char(char):
    return char.isalnum() or char == "_"


def is_name(word):
    if not "a" <= word[0] <= "z" or word in KEYWORDS:
        return False
    for char in word:
        if "A" <= char <= "Z":
            return False
    return True


def classify(word, column):
    if word in KEYWORDS:
        return "keyword"
    if word == "_":
        return "wild"
    if word.isdigit():
        if int(word) > LIMIT:
            raise CommandError(f"column {column}: number too large")
        return "number"
    if "A" <= word[0] <= "Z":
        return "var"
    if is_name(word):
        return "name"
    raise CommandError(f"column {column}: bad word {word}")


def tokenize(line, start):
    tokens = []
    position = start
    while position < len(line):
        char = line[position]
        column = position + 1
        if char == " ":
            position += 1
        elif is_word_char(char):
            end = position
            while end < len(line) and is_word_char(line[end]):
                end += 1
            word = line[position:end]
            tokens.append(Token(word, classify(word, column), column))
            position = end
        else:
            pair = line[position:position + 2]
            if pair in ("!=", "<=", ">="):
                symbol = pair
            elif char in "(),=<>+-*/":
                symbol = char
            else:
                raise CommandError(f"column {column}: unexpected character {char}")
            tokens.append(Token(symbol, "symbol", column))
            position += len(symbol)
    tokens.append(Token("", "end", len(line.rstrip(" ")) + 1))
    return tokens


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.index = 0

    def peek(self):
        return self.tokens[self.index]

    def fail(self):
        token = self.peek()
        if token.kind == "end":
            raise CommandError(f"column {token.column}: unexpected end")
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def take(self):
        token = self.peek()
        self.index += 1
        return token

    def accept(self, text):
        if self.peek().text == text:
            self.index += 1
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def finish(self):
        if self.peek().kind != "end":
            self.fail()

    def name(self):
        if self.peek().kind != "name":
            self.fail()
        return self.take().text

    def names(self):
        result = [self.name()]
        while self.accept(","):
            result.append(self.name())
        return result

    def sources(self):
        """The names after a from, which can follow the atoms of some texts."""
        return self.names() if self.accept("from") else []

    def variable(self):
        if self.peek().kind != "var":
            self.fail()
        return self.take().text

    def number(self):
        if self.peek().kind != "number":
            self.fail()
        return int(self.take().text)

    def signed_number(self, fraction_allowed):
        sign = -1 if self.accept("-") else 1
        number = sign * self.number()
        if fraction_allowed and self.accept("/"):
            token = self.peek()
            divisor = self.number()
            if divisor == 0:
                raise CommandError(f"column {token.column}: division by zero")
            return Fraction(number, divisor)
        return number

    def term(self, wild_allowed, fraction_allowed=True):
        token = self.peek()
        if token.kind == "name":
            self.take()
            return Term("value", name_value(token.text), "")
        if token.kind == "number" or token.text == "-":
            return Term("value", number_value(self.signed_number(fraction_allowed)), "")
        if token.kind == "var":
            self.take()
            return Term("var", number_value(0), token.text)
        if token.kind == "wild" and wild_allowed:
            self.take()
            return NO_TERM
        self.fail()
        return NO_TERM

    def atom(self):
        relation = self.name()
        terms = []
        if self.accept("("):
            terms.append(self.term(True))
            while self.accept(","):
                terms.append(self.term(True))
            self.expect(")")
        return Atom(relation, terms)

    def atoms(self):
        result = [self.atom()]
        while self.accept(","):
            result.append(self.atom())
        return result

    def comparison(self, left):
        if self.peek().text not in COMPARISONS:
            self.fail()
        op = self.take().text
        right = self.term(False)
        return Cond("cmp", NO_ATOM, op, left, right, NO_EXPR)

    def cond(self):
        token = self.peek()
        if token.text == "not":
            self.take()
            return Cond("not", self.atom(), "", NO_TERM, NO_TERM, NO_EXPR)
        if token.kind == "name":
            following = self.tokens[self.index + 1].text
            if following in COMPARISONS:
                return self.comparison(self.term(False))
            return Cond("atom", self.atom(), "", NO_TERM, NO_TERM, NO_EXPR)
        left = self.term(False)
        if left.kind == "var" and self.accept("is"):
            return Cond("is", NO_ATOM, "", left, NO_TERM, self.expression())
        return self.comparison(left)

    def conds(self):
        result = [self.cond()]
        while self.accept(","):
            result.append(self.cond())
        return result

    def expression(self):
        result = self.product()
        while self.peek().text in SUM_OPERATORS:
            op = self.take().text
            result = Expr(op, NO_TERM, [result, self.product()])
        return result

    def product(self):
        result = self.operand()
        while self.peek().text in PRODUCT_OPERATORS:
            op = self.take().text
            result = Expr(op, NO_TERM, [result, self.operand()])
        return result

    def operand(self):
        if self.accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        if self.peek().kind == "name":
            self.fail()
        return Expr("term", self.term(False, fraction_allowed=False), [])


# ---------------------------------------------------------------- printing

def show_term(term, bindings):
    if term.kind == "wild":
        return "_"
    if term.kind == "var":
        if term.name in bindings:
            return show_value(bindings[term.name])
        return term.name
    return show_value(term.value)


def show_atom(atom, bindings):
    if not atom.terms:
        return atom.relation
    inner = ", ".join([show_term(term, bindings) for term in atom.terms])
    return f"{atom.relation}({inner})"


def rank(expr):
    if expr.op in SUM_OPERATORS:
        return 1
    if expr.op in PRODUCT_OPERATORS:
        return 2
    return 3


def show_expr(expr, bindings):
    if expr.op == "term":
        return show_term(expr.term, bindings)
    left = show_operand(expr.args[0], bindings, rank(expr))
    right = show_operand(expr.args[1], bindings, rank(expr) + 1)
    return f"{left} {expr.op} {right}"


def show_operand(expr, bindings, least_rank):
    """Show an operand, in parentheses if it is a fraction or its rank is too low."""
    text = show_expr(expr, bindings)
    in_parentheses = rank(expr) < least_rank
    if expr.op == "term" and expr.term.kind == "var" and expr.term.name in bindings:
        in_parentheses = is_fraction(bindings[expr.term.name])
    return f"({text})" if in_parentheses else text


def show_cond(cond, bindings):
    if cond.kind == "atom":
        return show_atom(cond.atom, bindings)
    if cond.kind == "not":
        return "not " + show_atom(cond.atom, bindings)
    left = show_term(cond.left, bindings)
    if cond.kind == "is":
        return f"{left} is {show_expr(cond.expr, bindings)}"
    return f"{left} {cond.op} {show_term(cond.right, bindings)}"


def show_conds(conds):
    return ", ".join([show_cond(cond, {}) for cond in conds])


def show_entry(kind, number, entry):
    """The number of a rule or a never, with its label if it has one."""
    return f"{kind} {number}" + (f" ({entry.label})" if entry.label else "")


def show_fact(relation, row):
    if not row:
        return relation
    inner = ", ".join([show_value(value) for value in row])
    return f"{relation}({inner})"


def show_sources(sources, words="from"):
    """What follows a fact that has these sources, if any."""
    return f", {words} {', '.join(sorted(sources))}" if sources else ""


# ---------------------------------------------------------------- variables

def atom_variables(atom):
    return [term.name for term in atom.terms if term.kind == "var"]


def expr_terms(expr):
    if expr.op == "term":
        return [expr.term]
    return expr_terms(expr.args[0]) + expr_terms(expr.args[1])


def cond_atoms(conds):
    return [cond.atom for cond in conds if cond.kind in ("atom", "not")]


def cond_terms(cond):
    if cond.kind in ("atom", "not"):
        return cond.atom.terms
    if cond.kind == "cmp":
        return [cond.left, cond.right]
    return [cond.left] + expr_terms(cond.expr)


def variables_in_order(conds):
    names = []
    for cond in conds:
        for term in cond_terms(cond):
            if term.kind == "var" and term.name not in names:
                names.append(term.name)
    return names


def require_ground(atoms):
    for atom in atoms:
        for term in atom.terms:
            if term.kind == "var":
                raise CommandError(f"{term.name} is not known")
            if term.kind == "wild":
                raise CommandError("_ is not known")


def require_known(conds):
    """Check that every variable is known where it is used; return the known ones."""
    known = set()
    for cond in conds:
        if cond.kind == "atom":
            known.update(atom_variables(cond.atom))
            continue
        needed = cond_terms(cond)
        if cond.kind == "is":
            needed = expr_terms(cond.expr)
        for term in needed:
            if term.kind == "var" and term.name not in known:
                raise CommandError(f"{term.name} is not known")
            if term.kind == "wild" and cond.kind != "not":
                raise CommandError("_ is not known")
        if cond.kind == "is":
            known.add(cond.left.name)
    return known


# ---------------------------------------------------------------- matching

class Table:
    """A set of rows with an index for every column."""

    def __init__(self):
        self.rows = []
        self.members = set()
        self.columns = {}

    def add(self, row):
        if row in self.members:
            return False
        self.members.add(row)
        self.rows.append(row)
        for column, value in enumerate(row):
            key = (column, value)
            if key not in self.columns:
                self.columns[key] = []
            self.columns[key].append(row)
        return True

    def candidates(self, atom, bindings):
        for column, term in enumerate(atom.terms):
            if term.kind == "value":
                return self.columns.get((column, term.value), [])
            if term.kind == "var" and term.name in bindings:
                return self.columns.get((column, bindings[term.name]), [])
        return self.rows


def fit(atom, row, bindings):
    """Return the bindings extended so that the atom equals the row, or None."""
    result = dict(bindings)
    for term, value in zip(atom.terms, row):
        if term.kind == "value":
            if term.value != value:
                return None
        elif term.kind == "var":
            if term.name not in result:
                result[term.name] = value
            elif result[term.name] != value:
                return None
    return result


def evaluate(expr, bindings):
    """The value of an expression, or None if the condition cannot hold."""
    if expr.op == "term":
        value = term_value(expr.term, bindings)
        return value if value[0] == 0 else None    # names cannot be calculated with
    left = evaluate(expr.args[0], bindings)
    right = evaluate(expr.args[1], bindings)
    if left is None or right is None:
        return None
    a = left[1]
    b = right[1]
    if expr.op == "+":
        result = a + b
    elif expr.op == "-":
        result = a - b
    elif expr.op == "*":
        result = a * b
    elif b == 0:
        return None
    elif expr.op == "/":
        result = Fraction(a, b)
    elif expr.op == "div":
        result = a // b
    else:
        result = a % b
    if result < -LIMIT or result > LIMIT or result.denominator > LIMIT:
        return None
    return number_value(result)


def term_value(term, bindings):
    if term.kind == "var":
        return bindings[term.name]
    return term.value


def compare(op, a, b):
    if op == "=":
        return a == b
    if op == "!=":
        return a != b
    if op == "<":
        return a < b
    if op == "<=":
        return a <= b
    if op == ">":
        return a > b
    return a >= b


def test_cond(cond, bindings, tables):
    """Apply a condition that is not a positive atom; return bindings or None."""
    if cond.kind == "not":
        table = tables[cond.atom.relation]
        for row in table.candidates(cond.atom, bindings):
            if fit(cond.atom, row, bindings) is not None:
                return None
        return bindings
    if cond.kind == "cmp":
        a = term_value(cond.left, bindings)
        b = term_value(cond.right, bindings)
        if compare(cond.op, a, b):
            return bindings
        return None
    value = evaluate(cond.expr, bindings)
    if value is None:
        return None
    name = cond.left.name
    if name in bindings:
        if bindings[name] == value:
            return bindings
        return None
    result = dict(bindings)
    result[name] = value
    return result


def solutions(conds, sources, tables, start):
    """Yield (bindings, rows) for every way in which all conditions hold.

    sources[i] is the table that the i-th condition takes its rows from, if it
    is a positive atom; "not" conditions always look at the complete tables.
    """
    stack = [(0, start, ())]
    while stack:
        index, bindings, used = stack.pop()
        if index == len(conds):
            yield bindings, used
            continue
        cond = conds[index]
        if cond.kind == "atom":
            for row in sources[index].candidates(cond.atom, bindings):
                extended = fit(cond.atom, row, bindings)
                if extended is not None:
                    stack.append((index + 1, extended, used + (row,)))
        else:
            extended = test_cond(cond, bindings, tables)
            if extended is not None:
                stack.append((index + 1, extended, used))


def ground_row(atom):
    return tuple([term.value for term in atom.terms])


def head_row(rule, bindings):
    return tuple([term_value(term, bindings) for term in rule.head.terms])


def sources_for(conds, tables):
    return [tables.get(cond.atom.relation) for cond in conds]


# ---------------------------------------------------------------- derivation

def layers(rules, relations):
    """The layer of every relation, or None if there are no possible layers."""
    result = {name: 0 for name in relations}
    heads = set()
    for rule in rules:
        heads.add(rule.head.relation)
        result[rule.head.relation] = 1
    changed = True
    while changed:
        changed = False
        for rule in rules:
            head = rule.head.relation
            for cond in rule.body:
                if cond.kind not in ("atom", "not"):
                    continue
                wanted = result[cond.atom.relation]
                if cond.kind == "not":
                    wanted += 1
                if wanted > result[head]:
                    if wanted > len(heads) + 1:
                        return None
                    result[head] = wanted
                    changed = True
    return result


class Model:
    """All facts, given and derived."""

    def __init__(self, relations, given, rules):
        self.tables = {}
        self.given = given
        self.derived = 0
        self.too_many = False
        for name in relations:
            table = Table()
            for row in given[name]:
                table.add(row)
            self.tables[name] = table
        layer_of = layers(rules, relations)
        for layer in sorted(set(layer_of.values())):
            if layer > 0 and not self.too_many:
                group = [rule for rule in rules if layer_of[rule.head.relation] == layer]
                self.saturate(group)

    def add(self, relation, row, delta):
        if not self.tables[relation].add(row):
            return
        self.derived += 1
        if self.derived > MAX_DERIVED:
            self.too_many = True
        if relation not in delta:
            delta[relation] = Table()
        delta[relation].add(row)

    def apply(self, rule, sources, delta):
        found = []
        seen = set()
        table = self.tables[rule.head.relation]
        for bindings, used in solutions(rule.body, sources, self.tables, {}):
            row = head_row(rule, bindings)
            if row not in table.members and row not in seen:
                seen.add(row)
                found.append(row)
                if self.derived + len(found) > MAX_DERIVED:
                    break
        for row in found:
            self.add(rule.head.relation, row, delta)

    def saturate(self, rules):
        delta = {}
        for rule in rules:
            if not self.too_many:
                self.apply(rule, sources_for(rule.body, self.tables), delta)
        while delta and not self.too_many:
            following = {}
            for rule in rules:
                for index, cond in enumerate(rule.body):
                    if self.too_many:
                        return
                    if cond.kind == "atom" and cond.atom.relation in delta:
                        sources = sources_for(rule.body, self.tables)
                        sources[index] = delta[cond.atom.relation]
                        self.apply(rule, sources, following)
            delta = following

    def derived_facts(self):
        """All derived facts as pairs of relation and row."""
        return {(name, row) for name, table in self.tables.items()
                for row in table.rows if row not in self.given[name]}

    def derived_by(self, rule):
        """The derived facts that a rule gives, whether others give them, too, or not."""
        name = rule.head.relation
        sources = sources_for(rule.body, self.tables)
        rows = {head_row(rule, bindings)
                for bindings, _ in solutions(rule.body, sources, self.tables, {})}
        return {(name, row) for row in rows if row not in self.given[name]}

    def heights(self, rules):
        """The height of every fact, and the facts of each height as tables."""
        height = {}
        reached = {name: Table() for name in self.tables}
        newest = {}
        for name, rows in self.given.items():
            for row in rows:
                height[(name, row)] = 0
                reached[name].add(row)
        newest = dict(reached)
        level = 1
        while True:
            found = []
            for rule in rules:
                if level == 1:
                    choices = [sources_for(rule.body, reached)]
                else:
                    choices = []
                    for index, cond in enumerate(rule.body):
                        if cond.kind == "atom" and cond.atom.relation in newest:
                            sources = sources_for(rule.body, reached)
                            sources[index] = newest[cond.atom.relation]
                            choices.append(sources)
                for sources in choices:
                    for bindings, used in solutions(rule.body, sources, self.tables, {}):
                        key = (rule.head.relation, head_row(rule, bindings))
                        if key not in height:
                            height[key] = level
                            found.append(key)
            if not found:
                return height
            newest = {}
            for name, row in found:
                reached[name].add(row)
                if name not in newest:
                    newest[name] = Table()
                newest[name].add(row)
            level += 1


# ---------------------------------------------------------------- the program

def count_sources(facts):
    """For every source the number of facts that have it, and only it."""
    counts = {}
    alone = {}
    for rows in facts.values():
        for sources in rows.values():
            for source in sources:
                counts[source] = counts.get(source, 0) + 1
                alone[source] = alone.get(source, 0) + (len(sources) == 1)
    return counts, alone


def complete(model):
    """Return a model after a check that it has all its facts."""
    if model.too_many:
        raise CommandError("too many facts")
    return model


def name_field(field):
    """Check a field that has to be a NAME, and return it."""
    if not all(is_word_char(char) for char in field) or not is_name(field):
        raise CommandError(f"bad field {field}")
    return field


def label_field(field):
    if field in KINDS:
        raise CommandError(f"bad field {field}")
    return name_field(field)


def entry_fields(fields):
    """Check the two fields that name a rule or a never; return its kind and number."""
    kind, text = fields
    if kind not in KINDS:
        raise CommandError(f"bad field {kind}")
    if not text.isdigit() or not 1 <= int(text) <= 9999:
        raise CommandError(f"bad field {text}")
    return kind, int(text)


class Database:
    def __init__(self):
        self.arity = {}
        self.given = {}    # for every relation the frozenset of sources of each given row
        self.bin = {}      # removed facts, kept in the same way
        self.rules = {}
        self.nevers = {}
        self.dropped_rules = {}
        self.dropped_nevers = {}
        self.rule_count = 0
        self.never_count = 0
        self.cache = None
        self.guard = False
        self.output = []

    def emit(self, text):
        self.output.append(text)

    def copied_state(self):
        """Copies of all attributes that the guarded commands change."""
        def copy_facts(facts):
            return {name: dict(rows) for name, rows in facts.items()}

        def copy_entries(entries):
            return {number: replace(entry) for number, entry in entries.items()}

        return {
            "arity": dict(self.arity),
            "given": copy_facts(self.given),
            "bin": copy_facts(self.bin),
            "rules": copy_entries(self.rules),
            "nevers": copy_entries(self.nevers),
            "dropped_rules": copy_entries(self.dropped_rules),
            "dropped_nevers": copy_entries(self.dropped_nevers),
            "rule_count": self.rule_count,
            "never_count": self.never_count,
            "cache": self.cache,
        }

    def check_relations(self, atoms, may_create):
        """Check the atoms of a command; return the relations that are new."""
        new = {}
        for atom in atoms:
            name = atom.relation
            if name in self.arity:
                expected = self.arity[name]
            elif name in new:
                expected = new[name]
            elif may_create:
                new[name] = len(atom.terms)
                continue
            else:
                raise CommandError(f"no relation {name}")
            if len(atom.terms) != expected:
                raise CommandError(f"{name} has {expected} terms")
        return new

    def create(self, new):
        for name, count in new.items():
            self.arity[name] = count
            self.given[name] = {}
            self.bin[name] = {}
            self.cache = None

    def active_numbers(self):
        return [number for number in sorted(self.rules) if self.rules[number].is_on]

    def active_rules(self):
        return [self.rules[number] for number in self.active_numbers()]

    def model(self, extra):
        """The model of the given facts, with extra given atoms if any."""
        if not extra and self.cache is not None:
            model = self.cache
        else:
            given = self.given
            if extra:
                given = {name: dict(rows) for name, rows in self.given.items()}
                for atom in extra:
                    given[atom.relation].setdefault(ground_row(atom), frozenset())
            model = Model(self.arity, given, self.active_rules())
            if not extra:
                self.cache = model
        return complete(model)

    def answers(self, model, conds):
        names = variables_in_order(conds)
        sources = sources_for(conds, model.tables)
        found = set()
        for bindings, used in solutions(conds, sources, model.tables, {}):
            found.add(tuple([bindings[name] for name in names]))
        return names, sorted(found)

    def describe(self, names, values):
        return ", ".join([f"{name} = {show_value(value)}" for name, value in zip(names, values)])

    def print_answers(self, model, conds):
        names, found = self.answers(model, conds)
        if not found:
            self.emit("no")
        elif not names:
            self.emit("yes")
        else:
            for values in found:
                self.emit(self.describe(names, values))
            self.emit(f"{len(found)} answers")

    # ---- the guard

    def never_answers(self, model):
        """The names and the answers of every never that is on, by its number."""
        return {number: self.answers(model, never.body)
                for number, never in sorted(self.nevers.items()) if never.is_on}

    def newly_broken(self, before, model):
        """A line for every answer of a never in the model that it did not have before."""
        lines = []
        for number, (names, found) in self.never_answers(model).items():
            old = set(before[number][1]) if number in before else set()
            text = show_entry("never", number, self.nevers[number]) + " would be broken"
            for values in found:
                if values not in old:
                    lines.append(f"{text}: {self.describe(names, values)}" if names else text)
        return lines

    def run_guarded(self, command):
        """Do a command, but take everything back if it fails or breaks a never."""
        before = self.never_answers(self.model([]))
        copies = self.copied_state()
        # The command works on the copies, as the cached model refers to the originals.
        originals = {name: getattr(self, name) for name in copies}
        printed = len(self.output)
        vars(self).update(copies)
        try:
            command()
            broken = self.newly_broken(before, self.model([]))
            if broken:
                raise CommandError(broken[0])
        except CommandError:
            vars(self).update(originals)
            del self.output[printed:]
            raise

    def command_guard(self, word):
        if word == "off":
            self.guard = False
            self.emit("guard off")
            return
        answers = self.never_answers(self.model([]))
        self.guard = True
        broken = sum(1 for _, found in answers.values() if found)
        self.emit(f"guard on, {broken} broken")

    # ---- commands with a text

    def command_fact(self, parser):
        atoms = parser.atoms()
        sources = parser.sources()
        parser.finish()
        new = self.check_relations(atoms, True)
        require_ground(atoms)
        self.create(new)
        added = 0
        for atom in atoms:
            rows = self.given[atom.relation]
            row = ground_row(atom)
            if row not in rows:
                self.cache = None
                added += 1
            rows[row] = rows.get(row, frozenset()).union(sources)
            self.bin[atom.relation].pop(row, None)
        self.emit(f"{added} new facts")

    def command_forget(self, parser):
        atoms = parser.atoms()
        sources = parser.sources()
        parser.finish()
        self.check_relations(atoms, False)
        for source in sources:
            self.facts_from(source)
        found = self.fitting(atoms, self.given)
        if sources:
            self.take_sources(found, sources)
        else:
            self.move(found, self.given, self.bin)
            self.emit(f"{len(found)} facts gone")

    def command_restore(self, parser):
        atoms = parser.atoms()
        parser.finish()
        self.check_relations(atoms, False)
        found = self.fitting(atoms, self.bin)
        self.move(found, self.bin, self.given)
        self.emit(f"{len(found)} facts back")

    def fitting(self, atoms, facts):
        """The given facts, or those in the bin, that fit one of the atoms."""
        return {(atom.relation, row) for atom in atoms for row in facts[atom.relation]
                if fit(atom, row, {}) is not None}

    def take_sources(self, facts, sources):
        """Take sources away from given facts; those with no other one are gone."""
        gone = []
        stay = 0
        for name, row in facts:
            old = self.given[name][row]
            left = old.difference(sources)
            if not left and old:
                gone.append((name, row))
            elif left != old:
                self.given[name][row] = left
                stay += 1
        self.move(gone, self.given, self.bin)
        self.emit(f"{len(gone)} facts gone")
        if stay:
            self.emit(f"{stay} facts stay")

    def move(self, facts, origin, target):
        """Move facts between the given ones and the bin, with their sources."""
        for name, row in facts:
            target[name][row] = origin[name].pop(row)
        self.cache = None

    def command_rule(self, parser):
        head = parser.atom()
        parser.expect("if")
        body = parser.conds()
        parser.finish()
        rule = Rule(head, body)
        new = self.check_relations(rule.atoms(), True)
        known = require_known(body)
        for term in head.terms:
            if term.kind == "wild":
                raise CommandError("_ is not known")
            if term.kind == "var" and term.name not in known:
                raise CommandError(f"{term.name} is not known")
        self.check_layers(rule, new)
        self.create(new)
        self.rule_count += 1
        self.rules[self.rule_count] = rule
        self.cache = None
        self.emit(f"rule {self.rule_count}")

    def check_layers(self, rule, new):
        """Check that a rule can be added, new being its relations that are new."""
        relations = set(self.arity)
        relations.update(new)
        if layers(list(self.rules.values()) + [rule], relations) is None:
            raise CommandError(f"{rule.head.relation} depends on its own negation")

    def command_never(self, parser):
        conds = parser.conds()
        parser.finish()
        new = self.check_relations(cond_atoms(conds), True)
        require_known(conds)
        self.create(new)
        self.never_count += 1
        self.nevers[self.never_count] = Never(conds)
        self.emit(f"never {self.never_count}")

    def command_ask(self, parser):
        conds = parser.conds()
        parser.finish()
        self.check_relations(cond_atoms(conds), False)
        require_known(conds)
        self.print_answers(self.model([]), conds)

    def command_suppose(self, parser):
        supposed = parser.atoms()
        parser.expect("then")
        conds = parser.conds()
        parser.finish()
        atoms = supposed + cond_atoms(conds)
        self.check_relations(atoms, False)
        require_ground(supposed)
        require_known(conds)
        if not self.guard:
            self.print_answers(self.model(supposed), conds)
            return
        before = self.never_answers(self.model([]))
        model = self.model(supposed)
        self.print_answers(model, conds)
        for line in self.newly_broken(before, model):
            self.emit(line)

    def command_count(self, parser):
        conds = parser.conds()
        parser.expect("by")
        by = [parser.variable()]
        while parser.accept(","):
            by.append(parser.variable())
        parser.finish()
        self.check_relations(cond_atoms(conds), False)
        known = require_known(conds)
        for name in by:
            if name not in known:
                raise CommandError(f"{name} is not known")
        names, found = self.answers(self.model([]), conds)
        positions = [names.index(name) for name in by]
        groups = {}
        for values in found:
            key = tuple([values[position] for position in positions])
            groups[key] = groups.get(key, 0) + 1
        for key in sorted(groups):
            self.emit(f"{self.describe(by, key)}: {groups[key]}")
        self.emit(f"{len(groups)} groups")

    def command_why(self, parser):
        atom = parser.atom()
        parser.finish()
        self.check_relations([atom], False)
        require_ground([atom])
        model = self.model([])
        row = ground_row(atom)
        if row not in model.tables[atom.relation].members:
            self.emit("no")
            return
        self.prove(model, atom.relation, row)

    def best_way(self, model, numbers, relation, row, sources_by_height):
        """The rule and the values that prove a derived fact."""
        for number in numbers:
            rule = self.rules[number]
            if rule.head.relation != relation:
                continue
            start = fit(rule.head, row, {})
            if start is None:
                continue
            names = variables_in_order(rule.body)
            sources = sources_for(rule.body, sources_by_height)
            best = None
            for bindings, used in solutions(rule.body, sources, model.tables, start):
                key = (tuple([bindings[name] for name in names]), used)
                if best is None or key < best[0]:
                    best = (key, bindings, used)
            if best is not None:
                return number, best[1], best[2]
        return None

    def prove(self, model, relation, row):
        height = model.heights(self.active_rules())
        below = {}

        def tables_below(limit):
            if limit not in below:
                tables = {name: Table() for name in model.tables}
                for (name, fact), level in height.items():
                    if level < limit:
                        tables[name].add(fact)
                below[limit] = tables
            return below[limit]

        numbers = self.active_numbers()
        printed = set()
        # Entries are (depth, text, relation, row); a fact has an empty text.
        stack = [(0, "", relation, row)]
        while stack:
            depth, text, name, fact = stack.pop()
            indent = "  " * depth
            if text:
                self.emit(indent + text)
                continue
            shown = show_fact(name, fact)
            level = height[(name, fact)]
            if level == 0:
                self.emit(indent + self.show_given(name, fact))
                continue
            if (name, fact) in printed:
                self.emit(f"{indent}{shown}, see above")
                continue
            printed.add((name, fact))
            number, bindings, used = self.best_way(model, numbers, name, fact, tables_below(level))
            rule = self.rules[number]
            self.emit(f"{indent}{shown}, by {show_entry('rule', number, rule)}")
            children = []
            position = 0
            for cond in rule.body:
                if cond.kind == "atom":
                    children.append((depth + 1, "", cond.atom.relation, used[position]))
                    position += 1
                else:
                    children.append((depth + 1, show_cond(cond, bindings), "", ()))
            stack.extend(reversed(children))

    # ---- the other commands

    def collections(self, kind):
        """The rules or the nevers that are there, and those that were dropped."""
        if kind == "rule":
            return self.rules, self.dropped_rules
        return self.nevers, self.dropped_nevers

    def entry(self, kind, number):
        """A rule or a never that is there."""
        present, _ = self.collections(kind)
        if number not in present:
            raise CommandError(f"no {kind} {number}")
        return present[number]

    def entries(self):
        """All that are there as (kind, number, entry), first the rules, then the nevers."""
        return [(kind, number, entry) for kind in KINDS
                for number, entry in sorted(self.collections(kind)[0].items())]

    def selected(self, fields):
        """The entries that the fields of off, on or drop name, by label or by number."""
        if len(fields) == 2:
            kind, number = entry_fields(fields)
            return [(kind, number, self.entry(kind, number))]
        label = label_field(fields[0])
        found = [entry for entry in self.entries() if entry[2].label == label]
        if not found:
            raise CommandError(f"no label {label}")
        return found

    def command_drop(self, fields):
        found = self.selected(fields)
        for kind, number, _ in found:
            present, dropped = self.collections(kind)
            dropped[number] = present.pop(number)
        self.cache = None
        if len(fields) == 1:
            self.emit(f"{len(found)} dropped")

    def command_undrop(self, kind, number):
        present, dropped = self.collections(kind)
        if number in present:
            raise CommandError(f"{kind} {number} is there")
        if number not in dropped:
            raise CommandError(f"no {kind} {number}")
        if kind == "rule":
            self.check_layers(dropped[number], {})
            self.cache = None
        present[number] = dropped.pop(number)
        self.emit(f"{kind} {number} is back")

    def command_switch(self, word, fields):
        """Switch rules and nevers, the word being on or off."""
        switched = 0
        for _, _, entry in self.selected(fields):
            if entry.is_on != (word == "on"):
                entry.is_on = not entry.is_on
                switched += 1
        self.cache = None
        self.emit(f"{switched} switched {word}")

    def command_label(self, kind, number, label):
        self.entry(kind, number).label = label

    def command_labels(self):
        labels = {}
        for kind, number, entry in self.entries():
            if entry.label:
                labels.setdefault(entry.label, []).append(f"{kind} {number}")
        if not labels:
            self.emit("no labels")
        for label in sorted(labels):
            self.emit(f"{label}: {', '.join(labels[label])}")

    def command_facts(self, name):
        if name not in self.arity:
            raise CommandError(f"no relation {name}")
        model = self.model([])
        rows = sorted(model.tables[name].rows)
        for row in rows:
            given = row in self.given[name]
            self.emit(self.show_given(name, row) if given else show_fact(name, row))
        self.emit(f"{len(rows)} facts")

    def show_given(self, relation, row):
        return f"{show_fact(relation, row)}, given{show_sources(self.given[relation][row])}"

    def facts_from(self, source):
        """The given facts with a source as sorted pairs of relation and row."""
        found = [(name, row) for name, rows in self.given.items()
                 for row in rows if source in rows[row]]
        if not found:
            raise CommandError(f"no source {source}")
        return sorted(found)

    def command_source(self, source):
        found = self.facts_from(source)
        for name, row in found:
            others = self.given[name][row] - {source}
            self.emit(show_fact(name, row) + show_sources(others, "also from"))
        self.emit(f"{len(found)} facts")

    def command_sources(self):
        counts, alone = count_sources(self.given)
        if not counts:
            self.emit("no sources")
        for source in sorted(counts):
            self.emit(f"{source}: {counts[source]} facts, {alone[source]} alone")

    def command_revoke(self, source):
        self.take_sources(self.facts_from(source), [source])

    def command_bin(self):
        found = sorted([(name, row) for name, rows in self.bin.items() for row in rows])
        if not found:
            self.emit("nothing in the bin")
            return
        for name, row in found:
            self.emit(show_fact(name, row) + show_sources(self.bin[name][row]))
        self.emit(f"{len(found)} facts")

    def command_empty(self):
        lost = 0
        for rows in self.bin.values():
            lost += len(rows)
            rows.clear()
        self.emit(f"{lost} facts lost")

    def command_rules(self, relation):
        """Print the rules and nevers, only those with a relation if one is given."""
        if relation is not None and relation not in self.arity:
            raise CommandError(f"no relation {relation}")

        lines = []
        for kind, number, entry in self.entries():
            if relation is None or relation in [atom.relation for atom in entry.atoms()]:
                state = "" if entry.is_on else ", off"
                head = f"{show_atom(entry.head, {})} if " if kind == "rule" else ""
                lines.append(f"{show_entry(kind, number, entry)}{state}: "
                             f"{head}{show_conds(entry.body)}")
        for line in lines or ["no rules"]:
            self.emit(line)

    def command_check(self):
        model = self.model([])
        if not self.nevers:
            self.emit("nothing to check")
        for number, never in sorted(self.nevers.items()):
            shown = show_entry("never", number, never)
            if not never.is_on:
                self.emit(f"{shown}: off")
                continue
            names, found = self.answers(model, never.body)
            if not found:
                self.emit(f"{shown}: holds")
            elif not names:
                self.emit(f"{shown}: broken")
            else:
                for values in found:
                    self.emit(f"{shown}: {self.describe(names, values)}")

    def command_audit(self):
        model = self.model([])
        lines = (self.audit_sources(model) + self.audit_rules(model)
                 + self.audit_nevers(model) + self.audit_dropped())
        for line in lines or ["nothing to report"]:
            self.emit(line)

    def audit_sources(self, model):
        given, alone = count_sources(self.given)
        in_bin, _ = count_sources(self.bin)
        total = sum(len(rows) for rows in self.given.values())
        lines = []
        for source in sorted(given.keys() | in_bin.keys()):
            count = alone.get(source, 0)
            lost = self.lost_without(source, model) if count else 0
            share = number_value(Fraction(count, total or 1))
            lines.append(f"{source}: {given.get(source, 0)} given, {count} alone, "
                         f"{in_bin.get(source, 0)} in the bin, {lost} would go, "
                         f"share {show_value(share)}")
        return lines

    def lost_without(self, source, model):
        """How many facts derived in the model would not be facts without a source."""
        remaining = {name: {row: sources for row, sources in rows.items()
                            if sources != {source}}
                     for name, rows in self.given.items()}
        after = complete(Model(self.arity, remaining, self.active_rules()))
        return sum(1 for name, row in model.derived_facts()
                   if row not in after.tables[name].members)

    def audit_rules(self, model):
        facts_of = {number: model.derived_by(self.rules[number])
                    for number in self.active_numbers()}
        givers = {}
        for facts in facts_of.values():
            for fact in facts:
                givers[fact] = givers.get(fact, 0) + 1
        lines = []
        for number, rule in sorted(self.rules.items()):
            shown = show_entry("rule", number, rule)
            if rule.is_on:
                facts = facts_of[number]
                only = sum(1 for fact in facts if givers[fact] == 1)
                lines.append(f"{shown}: {len(facts)} facts, {only} only by it")
            else:
                lines.append(f"{shown}: off")
        return lines

    def audit_nevers(self, model):
        lines = []
        for number, never in sorted(self.nevers.items()):
            shown = show_entry("never", number, never)
            if never.is_on:
                _, found = self.answers(model, never.body)
                lines.append(f"{shown}: {len(found)} answers")
            else:
                lines.append(f"{shown}: off")
        return lines

    def audit_dropped(self):
        dropped = [show_entry(kind, number, entry) for kind in KINDS
                   for number, entry in sorted(self.collections(kind)[1].items())]
        return ["dropped: " + ", ".join(dropped)] if dropped else []

    def command_relations(self):
        model = self.model([])
        if not self.arity:
            self.emit("no relations")
            return
        layer_of = layers(self.active_rules(), self.arity)
        for name in sorted(self.arity):
            given = len(self.given[name])
            derived = len(model.tables[name].rows) - given
            self.emit(f"{name}/{self.arity[name]}: {given} given, {derived} derived, layer {layer_of[name]}")

    # ---- dispatch

    def run_text(self, word, line, start):
        if not line[start:].strip(" "):
            raise CommandError("wrong number of fields")
        parser = Parser(tokenize(line, start))
        if word == "fact":
            self.command_fact(parser)
        elif word == "forget":
            self.command_forget(parser)
        elif word == "restore":
            self.command_restore(parser)
        elif word == "rule":
            self.command_rule(parser)
        elif word == "never":
            self.command_never(parser)
        elif word == "ask":
            self.command_ask(parser)
        elif word == "suppose":
            self.command_suppose(parser)
        elif word == "count":
            self.command_count(parser)
        else:
            self.command_why(parser)

    def run_plain(self, word, fields):
        if len(fields) not in PLAIN_COMMANDS[word]:
            raise CommandError("wrong number of fields")
        if word == "drop":
            self.command_drop(fields)
        elif word in ("off", "on"):
            self.command_switch(word, fields)
        elif word == "undrop":
            self.command_undrop(*entry_fields(fields))
        elif word == "label":
            kind, number = entry_fields(fields[:2])
            label = "" if fields[2] == "-" else label_field(fields[2])
            self.command_label(kind, number, label)
        elif word == "labels":
            self.command_labels()
        elif word == "facts":
            self.command_facts(name_field(fields[0]))
        elif word == "source":
            self.command_source(name_field(fields[0]))
        elif word == "sources":
            self.command_sources()
        elif word == "bin":
            self.command_bin()
        elif word == "guard":
            if fields[0] not in ("on", "off"):
                raise CommandError(f"bad field {fields[0]}")
            self.command_guard(fields[0])
        elif word == "audit":
            self.command_audit()
        elif word == "empty":
            self.command_empty()
        elif word == "revoke":
            self.command_revoke(name_field(fields[0]))
        elif word == "rules":
            self.command_rules(name_field(fields[0]) if fields else None)
        elif word == "check":
            self.command_check()
        else:
            self.command_relations()

    def run_line(self, line):
        stripped = line.strip(" ")
        if not stripped or stripped.startswith("#"):
            return
        fields = [field for field in stripped.split(" ") if field]
        word = fields[0]
        if self.guard and word in GUARDED_COMMANDS:
            self.run_guarded(lambda: self.run_command(word, line, fields[1:]))
        else:
            self.run_command(word, line, fields[1:])

    def run_command(self, word, line, fields):
        if word in TEXT_COMMANDS:
            start = len(line) - len(line.lstrip(" ")) + len(word)
            self.run_text(word, line, start)
        elif word in PLAIN_COMMANDS:
            self.run_plain(word, fields)
        else:
            raise CommandError(f"unknown command {word}")


def main():
    database = Database()
    lines = sys.stdin.read().split("\n")
    for number, line in enumerate(lines, 1):
        try:
            database.run_line(line.rstrip("\r"))
        except CommandError as error:
            database.emit(f"line {number}: {error}")
    for text in database.output:
        print(text)


if __name__ == "__main__":
    main()
