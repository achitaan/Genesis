"""A small deductive database: facts, rules, constraints and queries."""
import sys
from dataclasses import dataclass
from fractions import Fraction

KEYWORDS = ("if", "not", "is", "mod", "then", "by", "div")
PRODUCT_OPERATORS = ("*", "/", "mod", "div")
COMPARISONS = ("=", "!=", "<", "<=", ">", ">=")
LIMIT = 999999
MAX_DERIVED = 2000
RULE_KINDS = ("rule", "never")
TEXT_COMMANDS = ("fact", "forget", "rule", "never", "ask", "suppose", "count", "why",
                 "restore")
# The least and the greatest number of fields.
PLAIN_COMMANDS = {"drop": (1, 2), "off": (1, 2), "on": (1, 2), "facts": (1, 1),
                  "label": (3, 3), "labels": (0, 0), "guard": (1, 1),
                  "rules": (0, 1), "check": (0, 0), "relations": (0, 0),
                  "source": (1, 1), "sources": (0, 0), "revoke": (1, 1),
                  "audit": (0, 0), "bin": (0, 0), "empty": (0, 0), "undrop": (2, 2)}


# The commands that are only done if they break nothing while the guard is on.
GUARDED_COMMANDS = ("fact", "forget", "restore", "revoke", "rule", "never", "drop",
                    "undrop", "off", "on")


class CommandError(Exception):
    pass


# A value is (0, number, "") or (1, 0, name), so that numbers sort before names.
def number_value(number):
    return (0, number, "")


def name_value(name):
    return (1, Fraction(0), name)


def is_whole(value):
    return value[1].denominator == 1


def show_value(value):
    if value[0] == 1:
        return value[2]
    if is_whole(value):
        return str(value[1].numerator)
    return f"{value[1].numerator}/{value[1].denominator}"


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
    kind: str          # "rule" or "never"
    number: int
    head: Atom         # NO_ATOM for a never
    body: list
    on: bool = True
    label: str = ""

    def copy(self):
        return Rule(self.kind, self.number, self.head, self.body, self.on, self.label)

    def name(self):
        return f"{self.kind} {self.number}"

    def title(self):
        """The name as it is printed, with the label."""
        return f"{self.name()} ({self.label})" if self.label else self.name()

    def atoms(self):
        inside = body_atoms(self.body)
        if self.kind == "rule":
            return [self.head] + inside
        return inside


NO_TERM = Term("wild", number_value(Fraction(0)), "")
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

    def variable(self):
        if self.peek().kind != "var":
            self.fail()
        return self.take().text

    def name(self):
        if self.peek().kind != "name":
            self.fail()
        return self.take().text

    def whole_number(self):
        if self.peek().kind != "number":
            self.fail()
        return int(self.take().text)

    def signed_number(self):
        if self.accept("-"):
            return -self.whole_number()
        return self.whole_number()

    def at_number(self):
        token = self.peek()
        return token.kind == "number" or token.text == "-"

    def fraction(self):
        """A number with a sign and a divisor, if they are there."""
        number = Fraction(self.signed_number())
        if self.accept("/"):
            column = self.peek().column
            divisor = self.whole_number()
            if divisor == 0:
                raise CommandError(f"column {column}: division by zero")
            number = number / divisor
        return number

    def term(self, wild_allowed):
        token = self.peek()
        if token.kind == "name":
            self.take()
            return Term("value", name_value(token.text), "")
        if self.at_number():
            return Term("value", number_value(self.fraction()), "")
        if token.kind == "var":
            self.take()
            return Term("var", number_value(Fraction(0)), token.text)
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

    def sources(self):
        """The names after "from" at the end of a text, or none."""
        if not self.accept("from"):
            return []
        result = [self.name()]
        while self.accept(","):
            result.append(self.name())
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
        while self.peek().text in ("+", "-"):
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
        if self.at_number():
            # A / behind the number is an operator here.
            number = number_value(Fraction(self.signed_number()))
            return Expr("term", Term("value", number, ""), [])
        return Expr("term", Term("var", number_value(Fraction(0)), self.variable()), [])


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
    if expr.op in ("+", "-"):
        return 1
    if expr.op in PRODUCT_OPERATORS:
        return 2
    return 3


def show_operand(expr, bindings, least_rank):
    """An operand, in parentheses if its rank is too low or it is a fraction."""
    text = show_expr(expr, bindings)
    if rank(expr) < least_rank:
        return f"({text})"
    if expr.op == "term" and expr.term.kind == "var" and expr.term.name in bindings:
        if not is_whole(bindings[expr.term.name]):
            return f"({text})"
    return text


def show_expr(expr, bindings):
    if expr.op == "term":
        return show_term(expr.term, bindings)
    left = show_operand(expr.args[0], bindings, rank(expr))
    right = show_operand(expr.args[1], bindings, rank(expr) + 1)
    return f"{left} {expr.op} {right}"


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


def show_off(rule):
    return "" if rule.on else ", off"


def show_fact(relation, row):
    if not row:
        return relation
    inner = ", ".join([show_value(value) for value in row])
    return f"{relation}({inner})"


def show_sources(word, sources):
    return f", {word} {', '.join(sources)}" if sources else ""


def show_given(relation, row, sources):
    return show_fact(relation, row) + ", given" + show_sources("from", sources)


# ---------------------------------------------------------------- variables

def atom_variables(atom):
    return [term.name for term in atom.terms if term.kind == "var"]


def body_atoms(conds):
    return [cond.atom for cond in conds if cond.kind in ("atom", "not")]


def mentions(rule, relation):
    return any(atom.relation == relation for atom in rule.atoms())


def expr_terms(expr):
    if expr.op == "term":
        return [expr.term]
    return expr_terms(expr.args[0]) + expr_terms(expr.args[1])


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
        # A NAME is no number, also if it is the whole expression.
        return value if value[0] == 0 else None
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
        result = a / b
    elif expr.op == "div":
        result = Fraction(a // b)
    else:
        result = a - b * (a // b)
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
        """The relation and row of every fact that is not given."""
        return [(name, row) for name, table in self.tables.items()
                for row in table.rows if row not in self.given[name]]

    def derived_by(self, rule):
        """The derived facts that this rule gives in at least one way."""
        name = rule.head.relation
        found = set()
        sources = sources_for(rule.body, self.tables)
        for bindings, used in solutions(rule.body, sources, self.tables, {}):
            row = head_row(rule, bindings)
            if row not in self.given[name]:
                found.add((name, row))
        return found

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

def check_size(model):
    if model.too_many:
        raise CommandError("too many facts")
    return model


def copy_rows(collection):
    return {name: dict(rows) for name, rows in collection.items()}


def copy_rules(rules):
    return {number: rule.copy() for number, rule in rules.items()}


def in_order(rules, nevers):
    """All rules by number, then all nevers by number."""
    return ([rules[number] for number in sorted(rules)]
            + [nevers[number] for number in sorted(nevers)])


def facts_by_source(collection):
    """The facts of every source, from the given facts or from the bin."""
    result = {}
    for name, rows in collection.items():
        for row, sources in rows.items():
            for source in sources:
                result.setdefault(source, []).append((name, row))
    return result


class Database:
    def __init__(self):
        self.arity = {}
        # For every relation its given rows, each with a list of sources by name.
        self.given = {}
        self.bin = {}      # the same for the rows that were removed
        self.rules = {}    # rules by number
        self.nevers = {}   # rules without a head by number
        self.dropped_rules = {}
        self.dropped_nevers = {}
        self.rule_count = 0
        self.never_count = 0
        self.guard = False
        self.cache = None
        self.output = []

    def copy(self):
        """A database that can be changed without changing this one; no output."""
        result = Database()
        result.arity = dict(self.arity)
        result.given = copy_rows(self.given)
        result.bin = copy_rows(self.bin)
        result.rules = copy_rules(self.rules)
        result.nevers = copy_rules(self.nevers)
        result.dropped_rules = copy_rules(self.dropped_rules)
        result.dropped_nevers = copy_rules(self.dropped_nevers)
        result.rule_count = self.rule_count
        result.never_count = self.never_count
        result.guard = self.guard
        result.cache = self.cache
        return result

    def emit(self, text):
        self.output.append(text)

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
        return [number for number in sorted(self.rules) if self.rules[number].on]

    def active_rules(self):
        return [self.rules[number] for number in self.active_numbers()]

    def model(self, extra):
        """The model of the given facts, with extra given atoms if any."""
        if not extra and self.cache is not None:
            model = self.cache
        else:
            given = self.given
            if extra:
                given = copy_rows(self.given)
                for atom in extra:
                    given[atom.relation][tuple([term.value for term in atom.terms])] = []
            model = Model(self.arity, given, self.active_rules())
            if not extra:
                self.cache = model
        return check_size(model)

    def model_without(self, facts):
        """The model if these given facts were not given."""
        given = copy_rows(self.given)
        for name, row in facts:
            del given[name][row]
        return check_size(Model(self.arity, given, self.active_rules()))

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

    def violations(self, model):
        """The answers of every never that is on and broken, by its number."""
        result = {}
        for number, never in self.nevers.items():
            if never.on:
                names, found = self.answers(model, never.body)
                if found:
                    result[number] = found
        return result

    def newly_broken(self, before, model):
        """A text for every answer to a never that is not in the violations before."""
        after = self.violations(model)
        texts = []
        for number in sorted(after):
            never = self.nevers[number]
            names = variables_in_order(never.body)
            old = set(before.get(number, []))
            for values in after[number]:
                if values in old:
                    continue
                text = f"{never.title()} would be broken"
                if names:
                    text += f": {self.describe(names, values)}"
                texts.append(text)
        return texts

    def command_guard(self, word):
        if word == "on":
            broken = self.violations(self.model([]))
            self.emit(f"guard on, {len(broken)} broken")
        else:
            self.emit("guard off")
        self.guard = word == "on"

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
            row = tuple([term.value for term in atom.terms])
            given = self.given[atom.relation]
            if row not in given:
                given[row] = []
                self.bin[atom.relation].pop(row, None)
                self.cache = None
                added += 1
            given[row] = sorted(set(given[row]) | set(sources))
        self.emit(f"{added} new facts")

    def command_forget(self, parser):
        atoms = parser.atoms()
        sources = parser.sources()
        parser.finish()
        self.check_relations(atoms, False)
        if not sources:
            gone = self.move_fitting(atoms, self.given, self.bin)
            self.emit(f"{gone} facts gone")
            return
        concerned = set()
        for source in sources:
            for name, row in self.facts_from(source):
                if any(atom.relation == name and fit(atom, row, {}) is not None
                       for atom in atoms):
                    concerned.add((name, row))
        self.take_sources(sorted(concerned), sources)

    def take_sources(self, facts, sources):
        """Take the sources away from these facts, which go if none is left."""
        gone = 0
        for name, row in facts:
            left = [source for source in self.given[name][row] if source not in sources]
            if left:
                self.given[name][row] = left
            else:
                self.bin[name][row] = self.given[name].pop(row)
                gone += 1
        if gone:
            self.cache = None
        self.emit(f"{gone} facts gone")
        if gone < len(facts):
            self.emit(f"{len(facts) - gone} facts stay")

    def command_restore(self, parser):
        atoms = parser.atoms()
        parser.finish()
        self.check_relations(atoms, False)
        back = self.move_fitting(atoms, self.bin, self.given)
        self.emit(f"{back} facts back")

    def move_fitting(self, atoms, origin, target):
        """Move the facts that fit an atom between given and bin; count them."""
        moved = 0
        for atom in atoms:
            rows = origin[atom.relation]
            matching = [row for row in rows if fit(atom, row, {}) is not None]
            for row in matching:
                target[atom.relation][row] = rows.pop(row)
                moved += 1
        if moved:
            self.cache = None
        return moved

    def command_rule(self, parser):
        head = parser.atom()
        parser.expect("if")
        body = parser.conds()
        parser.finish()
        rule = Rule("rule", self.rule_count + 1, head, body)
        new = self.check_relations(rule.atoms(), True)
        known = require_known(body)
        for term in head.terms:
            if term.kind == "wild":
                raise CommandError("_ is not known")
            if term.kind == "var" and term.name not in known:
                raise CommandError(f"{term.name} is not known")
        relations = set(self.arity)
        relations.update(new)
        self.check_layers(rule, relations)
        self.create(new)
        self.rule_count += 1
        self.rules[self.rule_count] = rule
        self.cache = None
        self.emit(f"rule {self.rule_count}")

    def check_layers(self, rule, relations):
        """Check that this rule is possible together with all that are there."""
        if layers(list(self.rules.values()) + [rule], relations) is None:
            raise CommandError(f"{rule.head.relation} depends on its own negation")

    def command_never(self, parser):
        conds = parser.conds()
        parser.finish()
        new = self.check_relations(body_atoms(conds), True)
        require_known(conds)
        self.create(new)
        self.never_count += 1
        self.nevers[self.never_count] = Rule("never", self.never_count, NO_ATOM, conds)
        self.emit(f"never {self.never_count}")

    def command_ask(self, parser):
        conds = parser.conds()
        parser.finish()
        self.check_relations(body_atoms(conds), False)
        require_known(conds)
        self.print_answers(self.model([]), conds)

    def command_suppose(self, parser):
        supposed = parser.atoms()
        parser.expect("then")
        conds = parser.conds()
        parser.finish()
        self.check_relations(supposed + body_atoms(conds), False)
        require_ground(supposed)
        require_known(conds)
        model = self.model(supposed)
        broken = []
        if self.guard:
            broken = self.newly_broken(self.violations(self.model([])), model)
        self.print_answers(model, conds)
        for text in broken:
            self.emit(text)

    def command_count(self, parser):
        conds = parser.conds()
        parser.expect("by")
        by = [parser.variable()]
        while parser.accept(","):
            by.append(parser.variable())
        parser.finish()
        self.check_relations(body_atoms(conds), False)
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
        row = tuple([term.value for term in atom.terms])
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
                self.emit(indent + show_given(name, fact, self.given[name][fact]))
                continue
            if (name, fact) in printed:
                self.emit(f"{indent}{shown}, see above")
                continue
            printed.add((name, fact))
            number, bindings, used = self.best_way(model, numbers, name, fact, tables_below(level))
            self.emit(f"{indent}{shown}, by {self.rules[number].title()}")
            children = []
            position = 0
            for cond in self.rules[number].body:
                if cond.kind == "atom":
                    children.append((depth + 1, "", cond.atom.relation, used[position]))
                    position += 1
                else:
                    children.append((depth + 1, show_cond(cond, bindings), "", ()))
            stack.extend(reversed(children))

    # ---- the other commands

    def numbered(self, kind, number):
        """The rule or never with this number."""
        collection = self.rules if kind == "rule" else self.nevers
        if number not in collection:
            raise CommandError(f"no {kind} {number}")
        return collection[number]

    def labelled(self, label):
        """All rules and nevers with this label."""
        found = [rule for rule in in_order(self.rules, self.nevers) if rule.label == label]
        if not found:
            raise CommandError(f"no label {label}")
        return found

    def command_label(self, kind, number, label):
        self.numbered(kind, number).label = label

    def command_labels(self):
        names = {}
        for rule in in_order(self.rules, self.nevers):
            if rule.label:
                names.setdefault(rule.label, []).append(rule.name())
        if not names:
            self.emit("no labels")
        for label in sorted(names):
            self.emit(f"{label}: {', '.join(names[label])}")

    def drop(self, rule):
        if rule.kind == "rule":
            self.dropped_rules[rule.number] = self.rules.pop(rule.number)
            self.cache = None
        else:
            self.dropped_nevers[rule.number] = self.nevers.pop(rule.number)

    def command_drop_label(self, label):
        found = self.labelled(label)
        for rule in found:
            self.drop(rule)
        self.emit(f"{len(found)} dropped")

    def command_undrop(self, kind, number):
        collection = self.rules if kind == "rule" else self.nevers
        dropped = self.dropped_rules if kind == "rule" else self.dropped_nevers
        if number in collection:
            raise CommandError(f"{kind} {number} is there")
        if number not in dropped:
            raise CommandError(f"no {kind} {number}")
        if kind == "rule":
            self.check_layers(dropped[number], set(self.arity))
            self.cache = None
        collection[number] = dropped.pop(number)
        self.emit(f"{kind} {number} is back")

    def command_switch(self, word, rules):
        on = word == "on"
        switched = [rule for rule in rules if rule.on != on]
        for rule in switched:
            rule.on = on
            self.cache = None
        self.emit(f"{len(switched)} switched {word}")

    def command_facts(self, name):
        if name not in self.arity:
            raise CommandError(f"no relation {name}")
        model = self.model([])
        rows = sorted(model.tables[name].rows)
        given = self.given[name]
        for row in rows:
            if row in given:
                self.emit(show_given(name, row, given[row]))
            else:
                self.emit(show_fact(name, row))
        self.emit(f"{len(rows)} facts")

    def command_rules(self, relation):
        """Print the rules and nevers with this relation, or all if it is empty."""
        if relation and relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        lines = []
        for number in sorted(self.rules):
            rule = self.rules[number]
            if not relation or mentions(rule, relation):
                lines.append(f"{rule.title()}{show_off(rule)}: "
                             f"{show_atom(rule.head, {})} if {show_conds(rule.body)}")
        for number in sorted(self.nevers):
            never = self.nevers[number]
            if not relation or mentions(never, relation):
                lines.append(f"{never.title()}{show_off(never)}: {show_conds(never.body)}")
        if not lines:
            lines.append("no rules")
        for line in lines:
            self.emit(line)

    def command_check(self):
        model = self.model([])
        if not self.nevers:
            self.emit("nothing to check")
        for number in sorted(self.nevers):
            never = self.nevers[number]
            if not never.on:
                self.emit(f"{never.title()}: off")
                continue
            names, found = self.answers(model, never.body)
            if not found:
                self.emit(f"{never.title()}: holds")
            elif not names:
                self.emit(f"{never.title()}: broken")
            else:
                for values in found:
                    self.emit(f"{never.title()}: {self.describe(names, values)}")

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

    def facts_from(self, source):
        """The given facts with this source, as sorted pairs of relation and row."""
        found = facts_by_source(self.given).get(source, [])
        if not found:
            raise CommandError(f"no source {source}")
        return sorted(found)

    def command_source(self, source):
        found = self.facts_from(source)
        for name, row in found:
            others = [other for other in self.given[name][row] if other != source]
            self.emit(show_fact(name, row) + show_sources("also from", others))
        self.emit(f"{len(found)} facts")

    def command_sources(self):
        given = facts_by_source(self.given)
        if not given:
            self.emit("no sources")
        for source in sorted(given):
            facts = given[source]
            self.emit(f"{source}: {len(facts)} facts, {len(self.facts_alone(facts))} alone")

    def facts_alone(self, facts):
        """Those of the given facts that have only one source."""
        return [(name, row) for name, row in facts if len(self.given[name][row]) == 1]

    def command_revoke(self, source):
        self.take_sources(self.facts_from(source), [source])

    def command_bin(self):
        found = []
        for name, rows in self.bin.items():
            for row in rows:
                found.append((name, row))
        if not found:
            self.emit("nothing in the bin")
            return
        for name, row in sorted(found):
            self.emit(show_fact(name, row) + show_sources("from", self.bin[name][row]))
        self.emit(f"{len(found)} facts")

    def command_empty(self):
        lost = 0
        for rows in self.bin.values():
            lost += len(rows)
            rows.clear()
        self.emit(f"{lost} facts lost")

    def command_audit(self):
        model = self.model([])
        lines = self.audit_sources(model) + self.audit_rules(model)
        for number in sorted(self.nevers):
            never = self.nevers[number]
            if never.on:
                names, found = self.answers(model, never.body)
                lines.append(f"{never.title()}: {len(found)} answers")
            else:
                lines.append(f"{never.title()}: off")
        dropped = in_order(self.dropped_rules, self.dropped_nevers)
        if dropped:
            lines.append("dropped: " + ", ".join([rule.title() for rule in dropped]))
        if not lines:
            lines.append("nothing to report")
        for line in lines:
            self.emit(line)

    def audit_sources(self, model):
        derived = model.derived_facts()
        total = sum(len(rows) for rows in self.given.values())
        given = facts_by_source(self.given)
        binned = facts_by_source(self.bin)
        lines = []
        for source in sorted(set(given) | set(binned)):
            facts = given.get(source, [])
            alone = self.facts_alone(facts)
            lost = 0
            share = Fraction(0)
            if alone:
                tables = self.model_without(alone).tables
                lost = sum(1 for name, row in derived if row not in tables[name].members)
                share = Fraction(len(alone), total)
            lines.append(f"{source}: {len(facts)} given, {len(alone)} alone, "
                         f"{len(binned.get(source, []))} in the bin, {lost} would go, "
                         f"share {show_value(number_value(share))}")
        return lines

    def audit_rules(self, model):
        facts_of = {number: model.derived_by(self.rules[number])
                    for number in self.active_numbers()}
        ways = {}
        for facts in facts_of.values():
            for fact in facts:
                ways[fact] = ways.get(fact, 0) + 1
        lines = []
        for number in sorted(self.rules):
            if number in facts_of:
                facts = facts_of[number]
                only = sum(1 for fact in facts if ways[fact] == 1)
                lines.append(f"{self.rules[number].title()}: {len(facts)} facts, {only} only by it")
            else:
                lines.append(f"{self.rules[number].title()}: off")
        return lines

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
        least, most = PLAIN_COMMANDS[word]
        if not least <= len(fields) <= most:
            raise CommandError("wrong number of fields")
        if word == "drop" and len(fields) == 1:
            self.command_drop_label(label_field(fields[0]))
        elif word == "drop":
            self.drop(self.numbered(kind_field(fields[0]), number_field(fields[1])))
        elif word == "undrop":
            self.command_undrop(kind_field(fields[0]), number_field(fields[1]))
        elif word in ("off", "on"):
            if len(fields) == 1:
                rules = self.labelled(label_field(fields[0]))
            else:
                rules = [self.numbered(kind_field(fields[0]), number_field(fields[1]))]
            self.command_switch(word, rules)
        elif word == "label":
            kind = kind_field(fields[0])
            number = number_field(fields[1])
            label = "" if fields[2] == "-" else label_field(fields[2])
            self.command_label(kind, number, label)
        elif word == "labels":
            self.command_labels()
        elif word == "guard":
            if fields[0] not in ("on", "off"):
                raise CommandError(f"bad field {fields[0]}")
            self.command_guard(fields[0])
        elif word == "facts":
            self.command_facts(name_field(fields[0]))
        elif word == "source":
            self.command_source(name_field(fields[0]))
        elif word == "revoke":
            self.command_revoke(name_field(fields[0]))
        elif word == "sources":
            self.command_sources()
        elif word == "bin":
            self.command_bin()
        elif word == "audit":
            self.command_audit()
        elif word == "empty":
            self.command_empty()
        elif word == "rules":
            self.command_rules(name_field(fields[0]) if fields else "")
        elif word == "check":
            self.command_check()
        else:
            self.command_relations()

    def run_line(self, line):
        fields = fields_of(line)
        if not fields or fields[0].startswith("#"):
            return
        word = fields[0]
        if word in TEXT_COMMANDS:
            start = len(line) - len(line.lstrip(" ")) + len(word)
            self.run_text(word, line, start)
        elif word in PLAIN_COMMANDS:
            self.run_plain(word, fields[1:])
        else:
            raise CommandError(f"unknown command {word}")


def name_field(field):
    for char in field:
        if not ("a" <= char <= "z" or "0" <= char <= "9" or char == "_"):
            raise CommandError(f"bad field {field}")
    if not is_name(field):
        raise CommandError(f"bad field {field}")
    return field


def kind_field(field):
    if field not in RULE_KINDS:
        raise CommandError(f"bad field {field}")
    return field


def number_field(field):
    if not field.isdigit() or not 1 <= int(field) <= 9999:
        raise CommandError(f"bad field {field}")
    return int(field)


def label_field(field):
    if field in RULE_KINDS:
        raise CommandError(f"bad field {field}")
    return name_field(field)


def fields_of(line):
    return [field for field in line.split(" ") if field]


class Program:
    """Runs the lines, and tries guarded commands on a copy of the database."""

    def __init__(self):
        self.database = Database()

    def run_line(self, line):
        fields = fields_of(line)
        if self.database.guard and fields and fields[0] in GUARDED_COMMANDS:
            self.run_guarded(line)
        else:
            self.database.run_line(line)

    def run_guarded(self, line):
        current = self.database
        changed = current.copy()
        changed.run_line(line)
        broken = changed.newly_broken(current.violations(current.model([])), changed.model([]))
        if broken:
            raise CommandError(broken[0])
        current.output.extend(changed.output)
        changed.output = current.output
        self.database = changed


def main():
    program = Program()
    lines = sys.stdin.read().split("\n")
    for number, line in enumerate(lines, 1):
        try:
            program.run_line(line.rstrip("\r"))
        except CommandError as error:
            program.database.emit(f"line {number}: {error}")
    for text in program.database.output:
        print(text)


if __name__ == "__main__":
    main()
