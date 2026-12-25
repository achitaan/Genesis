"""A small deductive database: facts, rules, constraints and queries."""
import sys
from dataclasses import dataclass
from fractions import Fraction

KEYWORDS = ("if", "not", "is", "mod", "then", "by", "div")
COMPARISONS = ("=", "!=", "<", "<=", ">", ">=")
PRODUCT_OPERATORS = ("*", "/", "mod", "div")
LIMIT = 999999
MAX_DERIVED = 2000
TEXT_COMMANDS = ("fact", "forget", "restore", "rule", "never", "ask", "suppose", "count",
                 "why")
# The least and the greatest number of fields.
PLAIN_COMMANDS = {"drop": (1, 2), "undrop": (2, 2), "off": (1, 2), "on": (1, 2),
                  "label": (3, 3), "labels": (0, 0),
                  "bin": (0, 0), "empty": (0, 0), "facts": (1, 1),
                  "rules": (0, 1), "check": (0, 0), "relations": (0, 0), "audit": (0, 0),
                  "source": (1, 1), "sources": (0, 0), "revoke": (1, 1),
                  "guard": (1, 1)}
# The commands that are not done if they would break a never, with the guard on.
GUARDED_COMMANDS = ("fact", "forget", "restore", "revoke", "rule", "never", "drop",
                    "undrop", "off", "on")


class CommandError(Exception):
    pass


# A value is (0, number, "") or (1, 0, name), so that numbers sort before names.
# A whole number is an int, any other number is a Fraction.
def number_value(number):
    if number.denominator == 1:
        return (0, int(number), "")
    return (0, number, "")


def name_value(name):
    return (1, 0, name)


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

    def sources(self):
        """The names behind a "from" at the end of a text, if it has one."""
        if not self.accept("from"):
            return []
        names = [self.name()]
        while self.accept(","):
            names.append(self.name())
        return names

    def variable(self):
        if self.peek().kind != "var":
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

    def fraction(self):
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
        if token.kind == "number" or token.text == "-":
            return Term("value", number_value(self.fraction()), "")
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
        if self.peek().kind == "var":
            return Expr("term", self.term(False), [])
        # A / behind a number is an operator here.
        return Expr("term", Term("value", number_value(self.signed_number()), ""), [])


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


def show_operand(expr, bindings):
    """An expression next to an operator; a fraction needs parentheses there."""
    text = show_expr(expr, bindings)
    if expr.op == "term" and "/" in text:
        return f"({text})"
    return text


def show_expr(expr, bindings):
    if expr.op == "term":
        return show_term(expr.term, bindings)
    left = show_operand(expr.args[0], bindings)
    right = show_operand(expr.args[1], bindings)
    if rank(expr.args[0]) < rank(expr):
        left = f"({left})"
    if rank(expr.args[1]) <= rank(expr):
        right = f"({right})"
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


def show_sources(sources):
    return ", from " + ", ".join(sources) if sources else ""


def show_fact(relation, row):
    if not row:
        return relation
    inner = ", ".join([show_value(value) for value in row])
    return f"{relation}({inner})"


# ---------------------------------------------------------------- variables

def atom_variables(atom):
    return [term.name for term in atom.terms if term.kind == "var"]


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


def cond_atoms(conds):
    return [cond.atom for cond in conds if cond.kind in ("atom", "not")]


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
    """The value of an expression, or None if a step of it is not possible."""
    if expr.op == "term":
        if expr.term.kind == "var":
            return bindings[expr.term.name]
        return expr.term.value
    left = evaluate(expr.args[0], bindings)
    right = evaluate(expr.args[1], bindings)
    if left is None or right is None or left[0] != 0 or right[0] != 0:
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
        result = Fraction(a) / b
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
    if value is None or value[0] != 0:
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

class Collection:
    """The rules or the nevers by number; a never is a rule without a head."""

    def __init__(self, kind):
        self.kind = kind       # "rule" or "never"
        self.count = 0
        self.items = {}
        self.dropped = {}
        # Dropped ones keep their label and whether they are off.
        self.off = set()
        self.labels = {}

    def copy(self):
        other = Collection(self.kind)
        other.count = self.count
        other.items = dict(self.items)
        other.dropped = dict(self.dropped)
        other.off = set(self.off)
        other.labels = dict(self.labels)
        return other

    def add(self, item):
        self.count += 1
        self.items[self.count] = item
        return self.count

    def require(self, number):
        if number not in self.items:
            raise CommandError(f"no {self.kind} {number}")

    def active(self):
        """The numbers of those that are on."""
        return [number for number in sorted(self.items) if number not in self.off]

    def with_label(self, label):
        return [number for number in sorted(self.items) if self.labels.get(number, "") == label]

    def title(self, number):
        """The kind and the number, with the label if there is one."""
        if number in self.labels:
            return f"{self.kind} {number} ({self.labels[number]})"
        return f"{self.kind} {number}"

    def drop(self, numbers):
        for number in numbers:
            self.dropped[number] = self.items.pop(number)

    def undrop(self, number):
        self.items[number] = self.dropped.pop(number)

    def switch(self, numbers, on):
        """Switch some on or off; return how many were not so before."""
        changed = 0
        for number in numbers:
            if (number in self.off) == on:
                changed += 1
                if on:
                    self.off.remove(number)
                else:
                    self.off.add(number)
        return changed


class Database:
    def __init__(self):
        self.arity = {}
        # For every relation its given rows, each with a sorted tuple of sources.
        self.given = {}
        # The sources of the facts that were removed, by relation and row.
        self.bin = {}
        self.rules = Collection("rule")
        self.nevers = Collection("never")
        self.guard = False
        self.cache = None
        self.output = []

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
            self.cache = None

    def active_rules(self):
        return [self.rules.items[number] for number in self.rules.active()]

    def require_layers(self, rule, relations):
        """Check that a rule is possible with all that are there, on or off."""
        if layers(list(self.rules.items.values()) + [rule], relations) is None:
            raise CommandError(f"{rule.head.relation} depends on its own negation")

    def give(self, relation, row, sources):
        """Make a fact a given one, or add sources to it if it is given already."""
        before = self.given[relation].get(row, ())
        self.given[relation][row] = tuple(sorted(set(before) | set(sources)))
        self.bin.pop((relation, row), None)
        self.cache = None

    def throw_away(self, relation, row):
        """Move a given fact into the bin."""
        self.bin[(relation, row)] = self.given[relation][row]
        del self.given[relation][row]
        self.cache = None

    def take_sources(self, facts, sources):
        """Take sources away from given facts, which are gone if none is left."""
        gone = 0
        for relation, row in facts:
            left = tuple([name for name in self.given[relation][row] if name not in sources])
            if left:
                self.given[relation][row] = left
            else:
                self.throw_away(relation, row)
                gone += 1
        self.emit(f"{gone} facts gone")
        if gone < len(facts):
            self.emit(f"{len(facts) - gone} facts stay")

    def model(self, extra):
        """The model of the given facts, with extra given atoms if any."""
        if not extra and self.cache is not None:
            model = self.cache
        else:
            given = self.given
            if extra:
                given = {name: dict(rows) for name, rows in self.given.items()}
                for atom in extra:
                    given[atom.relation][tuple([term.value for term in atom.terms])] = ()
            model = Model(self.arity, given, self.active_rules())
            if not extra:
                self.cache = model
        require_not_too_many(model)
        return model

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
            if row not in self.given[atom.relation]:
                added += 1
            self.give(atom.relation, row, sources)
        self.emit(f"{added} new facts")

    def command_forget(self, parser):
        atoms = parser.atoms()
        sources = parser.sources()
        parser.finish()
        self.check_relations(atoms, False)
        for source in sources:
            self.facts_from(source)
        found = set()
        for atom in atoms:
            for row, row_sources in self.given[atom.relation].items():
                concerned = not sources or set(sources) & set(row_sources)
                if concerned and fit(atom, row, {}) is not None:
                    found.add((atom.relation, row))
        if sources:
            self.take_sources(sorted(found), sources)
            return
        for relation, row in found:
            self.throw_away(relation, row)
        self.emit(f"{len(found)} facts gone")

    def command_restore(self, parser):
        atoms = parser.atoms()
        parser.finish()
        self.check_relations(atoms, False)
        back = 0
        for atom in atoms:
            matching = [key for key in self.bin
                        if key[0] == atom.relation and fit(atom, key[1], {}) is not None]
            for relation, row in matching:
                self.give(relation, row, self.bin[(relation, row)])
                back += 1
        self.emit(f"{back} facts back")

    def command_rule(self, parser):
        head = parser.atom()
        parser.expect("if")
        body = parser.conds()
        parser.finish()
        atoms = [head] + cond_atoms(body)
        new = self.check_relations(atoms, True)
        known = require_known(body)
        for term in head.terms:
            if term.kind == "wild":
                raise CommandError("_ is not known")
            if term.kind == "var" and term.name not in known:
                raise CommandError(f"{term.name} is not known")
        rule = Rule(head, body)
        relations = set(self.arity)
        relations.update(new)
        self.require_layers(rule, relations)
        self.create(new)
        number = self.rules.add(rule)
        self.cache = None
        self.emit(f"rule {number}")

    def command_never(self, parser):
        conds = parser.conds()
        parser.finish()
        atoms = cond_atoms(conds)
        new = self.check_relations(atoms, True)
        require_known(conds)
        self.create(new)
        self.emit(f"never {self.nevers.add(Rule(NO_ATOM, conds))}")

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
        model = self.model(supposed)
        broken = []
        if self.guard:
            broken = self.newly_broken(self.never_answers(self.model([])), model)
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
        row = tuple([term.value for term in atom.terms])
        if row not in model.tables[atom.relation].members:
            self.emit("no")
            return
        self.prove(model, atom.relation, row)

    def best_way(self, model, numbers, relation, row, sources_by_height):
        """The rule and the values that prove a derived fact."""
        for number in numbers:
            rule = self.rules.items[number]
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

        numbers = self.rules.active()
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
                self.emit(f"{indent}{shown}{self.origin(name, fact)}")
                continue
            if (name, fact) in printed:
                self.emit(f"{indent}{shown}, see above")
                continue
            printed.add((name, fact))
            number, bindings, used = self.best_way(model, numbers, name, fact, tables_below(level))
            self.emit(f"{indent}{shown}, by {self.rules.title(number)}")
            children = []
            position = 0
            for cond in self.rules.items[number].body:
                if cond.kind == "atom":
                    children.append((depth + 1, "", cond.atom.relation, used[position]))
                    position += 1
                else:
                    children.append((depth + 1, show_cond(cond, bindings), "", ()))
            stack.extend(reversed(children))

    # ---- the other commands

    def collection(self, kind):
        return self.rules if kind == "rule" else self.nevers

    def command_drop(self, kind, number):
        collection = self.collection(kind)
        collection.require(number)
        collection.drop([number])
        self.cache = None

    def command_undrop(self, kind, number):
        collection = self.collection(kind)
        if number in collection.items:
            raise CommandError(f"{kind} {number} is there")
        if number not in collection.dropped:
            raise CommandError(f"no {kind} {number}")
        if kind == "rule":
            self.require_layers(collection.dropped[number], set(self.arity))
        collection.undrop(number)
        self.cache = None
        self.emit(f"{kind} {number} is back")

    def command_switch(self, word, kind, number):
        """Switch a rule or a never "on" or "off"."""
        collection = self.collection(kind)
        collection.require(number)
        self.cache = None
        self.emit(f"{collection.switch([number], word == 'on')} switched {word}")

    def command_with_label(self, word, label):
        """Do drop, off or on for all rules and nevers with a label."""
        rules = self.rules.with_label(label)
        nevers = self.nevers.with_label(label)
        if not rules and not nevers:
            raise CommandError(f"no label {label}")
        self.cache = None
        if word == "drop":
            self.rules.drop(rules)
            self.nevers.drop(nevers)
            self.emit(f"{len(rules) + len(nevers)} dropped")
        else:
            changed = self.rules.switch(rules, word == "on")
            changed += self.nevers.switch(nevers, word == "on")
            self.emit(f"{changed} switched {word}")

    def command_label(self, kind, number, label):
        """Give a label, or take it away if the label is "-"."""
        collection = self.collection(kind)
        collection.require(number)
        if label == "-":
            collection.labels.pop(number, None)
        else:
            collection.labels[number] = label

    def command_labels(self):
        found = {}
        for collection in (self.rules, self.nevers):
            for number in sorted(collection.items):
                if number in collection.labels:
                    label = collection.labels[number]
                    found.setdefault(label, []).append(f"{collection.kind} {number}")
        if not found:
            self.emit("no labels")
        for label in sorted(found):
            self.emit(f"{label}: {', '.join(found[label])}")

    def origin(self, relation, row):
        """What is printed behind a given fact."""
        return ", given" + show_sources(self.given[relation][row])

    def command_facts(self, name):
        if name not in self.arity:
            raise CommandError(f"no relation {name}")
        model = self.model([])
        rows = sorted(model.tables[name].rows)
        for row in rows:
            suffix = self.origin(name, row) if row in self.given[name] else ""
            self.emit(show_fact(name, row) + suffix)
        self.emit(f"{len(rows)} facts")

    def facts_from(self, source):
        """The relations and rows of all given facts with this source, sorted.

        It is an error if there are none.
        """
        found = []
        for name, rows in self.given.items():
            for row in rows:
                if source in rows[row]:
                    found.append((name, row))
        if not found:
            raise CommandError(f"no source {source}")
        return sorted(found)

    def command_source(self, source):
        found = self.facts_from(source)
        for name, row in found:
            others = [other for other in self.given[name][row] if other != source]
            also = ", also from " + ", ".join(others) if others else ""
            self.emit(show_fact(name, row) + also)
        self.emit(f"{len(found)} facts")

    def command_sources(self):
        counts = {}
        alone = {}
        for rows in self.given.values():
            for sources in rows.values():
                for source in sources:
                    counts[source] = counts.get(source, 0) + 1
                    if len(sources) == 1:
                        alone[source] = alone.get(source, 0) + 1
        if not counts:
            self.emit("no sources")
        for source in sorted(counts):
            self.emit(f"{source}: {counts[source]} facts, {alone.get(source, 0)} alone")

    def command_revoke(self, source):
        self.take_sources(self.facts_from(source), [source])

    def command_bin(self):
        if not self.bin:
            self.emit("nothing in the bin")
            return
        for name, row in sorted(self.bin):
            self.emit(show_fact(name, row) + show_sources(self.bin[(name, row)]))
        self.emit(f"{len(self.bin)} facts")

    def command_empty(self):
        self.emit(f"{len(self.bin)} facts lost")
        self.bin.clear()

    def command_rules(self, relation):
        """Print the rules and nevers with this relation, or all if it is ""."""
        if relation and relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        found = False
        for collection in (self.rules, self.nevers):
            for number in sorted(collection.items):
                rule = collection.items[number]
                if not mentions([rule.head] + cond_atoms(rule.body), relation):
                    continue
                found = True
                title = collection.title(number)
                if number in collection.off:
                    title += ", off"
                text = show_conds(rule.body)
                if collection.kind == "rule":
                    text = f"{show_atom(rule.head, {})} if {text}"
                self.emit(f"{title}: {text}")
        if not found:
            self.emit("no rules")

    def command_check(self):
        model = self.model([])
        if not self.nevers.items:
            self.emit("nothing to check")
        for number in sorted(self.nevers.items):
            title = self.nevers.title(number)
            if number in self.nevers.off:
                self.emit(f"{title}: off")
                continue
            names, found = self.answers(model, self.nevers.items[number].body)
            if not found:
                self.emit(f"{title}: holds")
            elif not names:
                self.emit(f"{title}: broken")
            else:
                for values in found:
                    self.emit(f"{title}: {self.describe(names, values)}")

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

    # ---- the guard

    def never_answers(self, model):
        """The answers to every never that is on, by its number."""
        result = {}
        for number in self.nevers.active():
            names, found = self.answers(model, self.nevers.items[number].body)
            result[number] = found
        return result

    def newly_broken(self, before, model):
        """A text for every answer to a never in the model that was not there before."""
        texts = []
        for number in self.nevers.active():
            old = set(before.get(number, []))
            names, found = self.answers(model, self.nevers.items[number].body)
            for values in found:
                if values not in old:
                    text = f"{self.nevers.title(number)} would be broken"
                    if names:
                        text += ": " + self.describe(names, values)
                    texts.append(text)
        return texts

    def command_guard(self, word):
        if word == "off":
            self.guard = False
            self.emit("guard off")
            return
        answers = self.never_answers(self.model([]))
        self.guard = True
        broken = len([number for number in answers if answers[number]])
        self.emit(f"guard on, {broken} broken")

    def run_guarded(self, word, line, fields):
        """Do a command, but take it back if it breaks a never."""
        before = self.never_answers(self.model([]))
        arity = dict(self.arity)
        given = {name: dict(rows) for name, rows in self.given.items()}
        binned = dict(self.bin)
        rules = self.rules.copy()
        nevers = self.nevers.copy()
        printed = len(self.output)
        try:
            self.run_command(word, line, fields)
            broken = self.newly_broken(before, self.model([]))
            if broken:
                raise CommandError(broken[0])
        except CommandError:
            self.arity = arity
            self.given = given
            self.bin = binned
            self.rules = rules
            self.nevers = nevers
            self.cache = None
            del self.output[printed:]
            raise

    # ---- the report of audit; its parts are lists of lines

    def command_audit(self):
        model = self.model([])
        lines = self.audit_sources(model) + self.audit_rules(model)
        lines += self.audit_nevers(model) + self.audit_dropped()
        if not lines:
            lines.append("nothing to report")
        for line in lines:
            self.emit(line)

    def audit_sources(self, model):
        given = {}
        alone = {}
        for name, rows in self.given.items():
            for row, sources in rows.items():
                for source in sources:
                    given[source] = given.get(source, 0) + 1
                if len(sources) == 1:
                    alone.setdefault(sources[0], set()).add((name, row))
        binned = {}
        for sources in self.bin.values():
            for source in sources:
                binned[source] = binned.get(source, 0) + 1
        total = sum([len(rows) for rows in self.given.values()])
        lines = []
        for source in sorted(set(given) | set(binned)):
            lost = alone.get(source, set())
            share = Fraction(len(lost), total) if total else Fraction(0)
            lines.append(f"{source}: {given.get(source, 0)} given, {len(lost)} alone, "
                         f"{binned.get(source, 0)} in the bin, "
                         f"{self.count_lost(model, lost)} would go, "
                         f"share {show_value(number_value(share))}")
        return lines

    def count_lost(self, model, lost):
        """How many derived facts are no facts any more without some given ones."""
        if not lost:
            return 0
        given = {}
        for name, rows in self.given.items():
            given[name] = {row: rows[row] for row in rows if (name, row) not in lost}
        reduced = Model(self.arity, given, self.active_rules())
        require_not_too_many(reduced)
        count = 0
        for name, table in model.tables.items():
            for row in table.rows:
                if row not in self.given[name] and row not in reduced.tables[name].members:
                    count += 1
        return count

    def audit_rules(self, model):
        results = {}
        givers = {}
        for number in self.rules.active():
            rule = self.rules.items[number]
            relation = rule.head.relation
            found = set()
            sources = sources_for(rule.body, model.tables)
            for bindings, used in solutions(rule.body, sources, model.tables, {}):
                row = head_row(rule, bindings)
                if row not in self.given[relation]:
                    found.add((relation, row))
            results[number] = found
            for fact in found:
                givers[fact] = givers.get(fact, 0) + 1
        lines = []
        for number in sorted(self.rules.items):
            title = self.rules.title(number)
            if number in self.rules.off:
                lines.append(f"{title}: off")
                continue
            found = results[number]
            only = len([fact for fact in found if givers[fact] == 1])
            lines.append(f"{title}: {len(found)} facts, {only} only by it")
        return lines

    def audit_nevers(self, model):
        lines = []
        for number in sorted(self.nevers.items):
            title = self.nevers.title(number)
            if number in self.nevers.off:
                lines.append(f"{title}: off")
            else:
                names, found = self.answers(model, self.nevers.items[number].body)
                lines.append(f"{title}: {len(found)} answers")
        return lines

    def audit_dropped(self):
        dropped = []
        for collection in (self.rules, self.nevers):
            dropped += [collection.title(number) for number in sorted(collection.dropped)]
        if not dropped:
            return []
        return ["dropped: " + ", ".join(dropped)]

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
        fewest, most = PLAIN_COMMANDS[word]
        if not fewest <= len(fields) <= most:
            raise CommandError("wrong number of fields")
        if word in ("drop", "off", "on") and len(fields) == 1:
            require_label_field(fields[0])
            self.command_with_label(word, fields[0])
        elif word in ("drop", "undrop", "off", "on", "label"):
            kind = fields[0]
            if kind not in ("rule", "never"):
                raise CommandError(f"bad field {kind}")
            text = fields[1]
            if not text.isdigit() or not 1 <= int(text) <= 9999:
                raise CommandError(f"bad field {text}")
            number = int(text)
            if word == "drop":
                self.command_drop(kind, number)
            elif word == "undrop":
                self.command_undrop(kind, number)
            elif word == "label":
                if fields[2] != "-":
                    require_label_field(fields[2])
                self.command_label(kind, number, fields[2])
            else:
                self.command_switch(word, kind, number)
        elif word == "guard":
            if fields[0] not in ("on", "off"):
                raise CommandError(f"bad field {fields[0]}")
            self.command_guard(fields[0])
        elif word == "labels":
            self.command_labels()
        elif word == "facts":
            require_name_field(fields[0])
            self.command_facts(fields[0])
        elif word == "source":
            require_name_field(fields[0])
            self.command_source(fields[0])
        elif word == "audit":
            self.command_audit()
        elif word == "bin":
            self.command_bin()
        elif word == "empty":
            self.command_empty()
        elif word == "sources":
            self.command_sources()
        elif word == "revoke":
            require_name_field(fields[0])
            self.command_revoke(fields[0])
        elif word == "rules":
            if fields:
                require_name_field(fields[0])
            self.command_rules(fields[0] if fields else "")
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
            self.run_guarded(word, line, fields)
        else:
            self.run_command(word, line, fields)

    def run_command(self, word, line, fields):
        if word in TEXT_COMMANDS:
            start = len(line) - len(line.lstrip(" ")) + len(word)
            self.run_text(word, line, start)
        elif word in PLAIN_COMMANDS:
            self.run_plain(word, fields[1:])
        else:
            raise CommandError(f"unknown command {word}")


def require_label_field(field):
    require_name_field(field)
    if field in ("rule", "never"):
        raise CommandError(f"bad field {field}")


def require_not_too_many(model):
    if model.too_many:
        raise CommandError("too many facts")


def mentions(atoms, relation):
    """Is the relation in one of the atoms? The relation "" is everywhere."""
    if not relation:
        return True
    for atom in atoms:
        if atom.relation == relation:
            return True
    return False


def require_name_field(field):
    for char in field:
        if not ("a" <= char <= "z" or "0" <= char <= "9" or char == "_"):
            raise CommandError(f"bad field {field}")
    if not is_name(field):
        raise CommandError(f"bad field {field}")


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
