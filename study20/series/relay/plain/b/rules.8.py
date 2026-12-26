"""A small deductive database: facts, rules, constraints and queries."""
import copy
import math
import sys
from dataclasses import dataclass
from fractions import Fraction

KEYWORDS = ("if", "not", "is", "mod", "then", "by", "div")
COMPARISONS = ("=", "!=", "<", "<=", ">", ">=")
LIMIT = 999999
MAX_DERIVED = 2000
TEXT_COMMANDS = ("fact", "forget", "restore", "rule", "never", "ask", "suppose", "count",
                 "why")
# The numbers of fields that each of the other commands can have.
PLAIN_COMMANDS = {"drop": (1, 2), "undrop": (2,), "off": (1, 2), "on": (1, 2),
                  "label": (3,), "labels": (0,), "facts": (1,), "rules": (0, 1), "check": (0,), "relations": (0,),
                  "source": (1,), "sources": (0,), "revoke": (1,), "bin": (0,), "empty": (0,),
                  "audit": (0,), "guard": (1,)}
# The commands that the guard refuses if they would break a never.
GUARDED_COMMANDS = ("fact", "forget", "restore", "revoke", "rule", "never", "drop", "undrop",
                    "off", "on")


class CommandError(Exception):
    pass


# A value is (0, number, "") or (1, 0, name), so that numbers sort before names.
# A number is an int or a Fraction; equal ones compare, hash and print alike.
def number_value(number):
    return (0, number, "")


def name_value(name):
    return (1, 0, name)


def show_value(value):
    if value[0] == 0:
        return str(value[1])
    return value[2]


def is_broken(value):
    """Whether the value is a number that is not a whole one."""
    return value[0] == 0 and value[1].denominator != 1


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
    on: bool = True
    label: str = ""          # empty without a label


@dataclass
class Never:
    body: list
    on: bool = True
    label: str = ""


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


def name_field(field):
    """Return a field of a command that has to be a NAME."""
    ascii_word = all(char.isascii() and is_word_char(char) for char in field)
    if not ascii_word or not is_name(field):
        raise CommandError(f"bad field {field}")
    return field


def rule_fields(fields):
    """Return the fields "rule N" or "never N" of a command as kind and number."""
    kind, text = fields
    if kind not in ("rule", "never"):
        raise CommandError(f"bad field {kind}")
    if not text.isdigit() or not 1 <= int(text) <= 9999:
        raise CommandError(f"bad field {text}")
    return kind, int(text)


def label_field(field):
    """Return a field of a command that has to be a LABEL."""
    if field in ("rule", "never"):
        raise CommandError(f"bad field {field}")
    return name_field(field)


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

    def variable(self):
        if self.peek().kind != "var":
            self.fail()
        return self.take().text

    def whole_number(self):
        if self.peek().kind != "number":
            self.fail()
        return int(self.take().text)

    def number(self, fraction_allowed):
        """NUMBER or - NUMBER, if allowed with / NUMBER behind it."""
        sign = -1 if self.accept("-") else 1
        number = sign * self.whole_number()
        if fraction_allowed and self.accept("/"):
            column = self.peek().column
            divisor = self.whole_number()
            if divisor == 0:
                raise CommandError(f"column {column}: division by zero")
            number = Fraction(number, divisor)
        return Term("value", number_value(number), "")

    def term(self, wild_allowed, fraction_allowed=True):
        token = self.peek()
        if token.kind == "name":
            self.take()
            return Term("value", name_value(token.text), "")
        if token.kind == "number" or token.text == "-":
            return self.number(fraction_allowed)
        if token.kind == "var":
            self.take()
            return Term("var", number_value(0), token.text)
        if token.kind == "wild" and wild_allowed:
            self.take()
            return NO_TERM
        self.fail()
        return NO_TERM

    def atom(self):
        if self.peek().kind != "name":
            self.fail()
        relation = self.take().text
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
        """The names of "from NAME, NAME, ..." in their order, none without "from"."""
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
        while self.peek().text in ("*", "/", "mod", "div"):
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
        # Here a / is always the operator, also between two numbers.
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
    if expr.op in ("+", "-"):
        return 1
    if expr.op in ("*", "/", "mod", "div"):
        return 2
    return 3


def show_expr(expr, bindings):
    if expr.op == "term":
        return show_term(expr.term, bindings)
    first, second = expr.args
    left = show_operand(first, bindings, rank(first) < rank(expr))
    right = show_operand(second, bindings, rank(second) <= rank(expr))
    return f"{left} {expr.op} {right}"


def show_operand(expr, bindings, needed):
    """An operand, in parentheses if needed or if a fraction stands for a variable."""
    text = show_expr(expr, bindings)
    term = expr.term
    if expr.op == "term" and term.kind == "var" and term.name in bindings:
        needed = needed or is_broken(bindings[term.name])
    if needed:
        return f"({text})"
    return text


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


def show_fact(relation, row):
    if not row:
        return relation
    inner = ", ".join([show_value(value) for value in row])
    return f"{relation}({inner})"


def source_list(sources):
    """The sources by name, as they are printed."""
    return ", ".join(sorted(sources))


def source_note(sources):
    """What is printed behind a fact for its sources, if it has any."""
    return f", from {source_list(sources)}" if sources else ""


def show_title(kind, number, entry):
    """A rule or never as it is named in front of what is printed about it."""
    note = f" ({entry.label})" if entry.label else ""
    return f"{kind} {number}{note}"


# ---------------------------------------------------------------- atoms and variables

def cond_atoms(conds):
    """The atoms of the conditions, with or without not."""
    return [cond.atom for cond in conds if cond.kind in ("atom", "not")]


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
        result = Fraction(a, b)
    elif expr.op == "div":
        result = math.floor(Fraction(a, b))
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
    # The result of is is always a number, also for a single variable.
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

def copy_state(state):
    """A copy of a part of the database that commands can work on.

    Dicts and rules and nevers are copied; all else is never changed in place,
    but for the output, which the copy shares.
    """
    if isinstance(state, dict):
        return {key: copy_state(value) for key, value in state.items()}
    if isinstance(state, (Rule, Never)):
        return copy.copy(state)
    return state


class Database:
    def __init__(self):
        self.arity = {}
        # For every relation its given rows, each with the frozenset of its sources.
        self.given = {}
        # The removed given rows, in the same form; no row is in both.
        self.bin = {}
        self.rules = {}
        self.nevers = {}
        # The dropped ones by kind and number.
        self.dropped = {"rule": {}, "never": {}}
        self.rule_count = 0
        self.never_count = 0
        self.cache = None
        self.guard = False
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
            self.bin[name] = {}
            self.cache = None

    def active_numbers(self):
        """The numbers of the rules that are on."""
        return [number for number in sorted(self.rules) if self.rules[number].on]

    def active_rules(self):
        return [self.rules[number] for number in self.active_numbers()]

    def active_nevers(self):
        """(number, never) for the nevers that are on, by number."""
        return [(number, never) for number, never in sorted(self.nevers.items()) if never.on]

    def find_rule(self, kind, number):
        """The rule or never with this number."""
        collection = self.collection(kind)
        if number not in collection:
            raise CommandError(f"no {kind} {number}")
        return collection[number]

    def collection(self, kind):
        return self.rules if kind == "rule" else self.nevers

    def entries(self):
        """(kind, number, entry) for all rules by number, then for all nevers."""
        return [(kind, number, entry) for kind in ("rule", "never")
                for number, entry in sorted(self.collection(kind).items())]

    def select(self, fields):
        """The entries that the fields "rule N", "never N" or "LABEL" name."""
        if len(fields) == 2:
            kind, number = rule_fields(fields)
            return [(kind, number, self.find_rule(kind, number))]
        label = label_field(fields[0])
        found = [entry for entry in self.entries() if entry[2].label == label]
        if not found:
            raise CommandError(f"no label {label}")
        return found

    def check_layers(self, rule, relations):
        """Check that this rule can be added to those that are there."""
        # Here the rules that are off count, too, so that they can be switched on.
        if layers(list(self.rules.values()) + [rule], relations) is None:
            raise CommandError(f"{rule.head.relation} depends on its own negation")

    def model(self, extra):
        """The model of the given facts, with extra given atoms if any."""
        if not extra and self.cache is not None:
            model = self.cache
        else:
            given = self.given
            if extra:
                given = {name: dict(rows) for name, rows in self.given.items()}
                for atom in extra:
                    row = tuple([term.value for term in atom.terms])
                    given[atom.relation].setdefault(row, frozenset())
            model = Model(self.arity, given, self.active_rules())
            if not extra:
                self.cache = model
        return self.checked(model)

    def model_without(self, facts):
        """The model that there would be if these given facts were not given."""
        given = {name: dict(rows) for name, rows in self.given.items()}
        for relation, row in facts:
            del given[relation][row]
        return self.checked(Model(self.arity, given, self.active_rules()))

    def checked(self, model):
        """The model itself, if it does not have too many facts."""
        if model.too_many:
            raise CommandError("too many facts")
        return model

    def answers(self, model, conds):
        names = variables_in_order(conds)
        sources = sources_for(conds, model.tables)
        found = set()
        for bindings, used in solutions(conds, sources, model.tables, {}):
            found.add(tuple([bindings[name] for name in names]))
        return names, sorted(found)

    def new_breaks(self, model, old_model, old_nevers):
        """Yield a line for every answer of a never that is on which is new in the model.

        old_nevers are those that were on with the old model, by number; the
        others had no answers then.
        """
        for number, never in self.active_nevers():
            names, found = self.answers(model, never.body)
            old = set()
            if found and number in old_nevers:
                old.update(self.answers(old_model, never.body)[1])
            text = f"{show_title('never', number, never)} would be broken"
            for values in found:
                if values not in old:
                    yield f"{text}: {self.describe(names, values)}" if names else text

    def given_note(self, relation, row):
        """What is printed behind a given fact."""
        return ", given" + source_note(self.given[relation][row])

    def facts_from(self, source):
        """The given facts with this source, in the order for printing."""
        found = sorted((name, row) for name, rows in self.given.items()
                       for row, sources in rows.items() if source in sources)
        if not found:
            raise CommandError(f"no source {source}")
        return found

    def facts_by_source(self, facts):
        """For every source in these facts a list of (relation, row, whether it is alone)."""
        result = {}
        for relation, rows in facts.items():
            for row, sources in rows.items():
                for source in sources:
                    result.setdefault(source, []).append((relation, row, len(sources) == 1))
        return result

    def throw_away(self, relation, row):
        """Move a given fact into the bin."""
        self.bin[relation][row] = self.given[relation].pop(row)
        self.cache = None

    def bring_back(self, relation, row):
        """Move a fact from the bin to the given facts."""
        self.given[relation][row] = self.bin[relation].pop(row)
        self.cache = None

    def fitting(self, atoms, facts):
        """Yield (relation, row) for the facts that fit an atom, atom after atom.

        What the caller does to a fact counts for the atoms that follow.
        """
        for atom in atoms:
            matching = [row for row in facts[atom.relation] if fit(atom, row, {}) is not None]
            for row in matching:
                yield atom.relation, row

    def take_sources(self, facts, names):
        """Take these sources away from these given facts and print what happened.

        A fact that has no source left goes into the bin, with all that it had.
        """
        gone = 0
        stay = 0
        for relation, row in facts:
            left = self.given[relation][row] - names
            if left:
                self.given[relation][row] = left
                stay += 1
            else:
                self.throw_away(relation, row)
                gone += 1
        self.emit(f"{gone} facts gone")
        if stay:
            self.emit(f"{stay} facts stay")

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
        # Behind a whole atom no name could stand, so "from" is free here.
        sources = frozenset(parser.sources())
        parser.finish()
        new = self.check_relations(atoms, True)
        require_ground(atoms)
        self.create(new)
        added = 0
        for atom in atoms:
            row = tuple([term.value for term in atom.terms])
            if row not in self.given[atom.relation]:
                self.cache = None
                added += 1
            held = self.given[atom.relation].get(row, frozenset())
            self.given[atom.relation][row] = held | sources
            self.bin[atom.relation].pop(row, None)
        self.emit(f"{added} new facts")

    def command_forget(self, parser):
        atoms = parser.atoms()
        sources = parser.sources()
        parser.finish()
        self.check_relations(atoms, False)
        if not sources:
            count = self.move_fitting(atoms, self.given, self.throw_away)
            self.emit(f"{count} facts gone")
            return
        for source in sources:
            # Only for the error if no given fact has this source.
            self.facts_from(source)
        names = set(sources)
        concerned = ((relation, row) for relation, row in self.fitting(atoms, self.given)
                     if names & self.given[relation][row])
        self.take_sources(concerned, names)

    def command_restore(self, parser):
        atoms = parser.atoms()
        parser.finish()
        self.check_relations(atoms, False)
        count = self.move_fitting(atoms, self.bin, self.bring_back)
        self.emit(f"{count} facts back")

    def move_fitting(self, atoms, facts, move):
        """Move all of these facts that fit one of the atoms; return their number."""
        count = 0
        for relation, row in self.fitting(atoms, facts):
            move(relation, row)
            count += 1
        return count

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
        self.check_layers(rule, relations)
        self.create(new)
        self.rule_count += 1
        self.rules[self.rule_count] = rule
        self.cache = None
        self.emit(f"rule {self.rule_count}")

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
        model = self.model(supposed)
        breaks = []
        if self.guard:
            breaks = self.new_breaks(model, self.model([]), dict(self.active_nevers()))
        self.print_answers(model, conds)
        for text in breaks:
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
                self.emit(indent + shown + self.given_note(name, fact))
                continue
            if (name, fact) in printed:
                self.emit(f"{indent}{shown}, see above")
                continue
            printed.add((name, fact))
            number, bindings, used = self.best_way(model, numbers, name, fact, tables_below(level))
            title = show_title("rule", number, self.rules[number])
            self.emit(f"{indent}{shown}, by {title}")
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

    def command_drop(self, fields):
        targets = self.select(fields)
        for kind, number, entry in targets:
            self.dropped[kind][number] = entry
            del self.collection(kind)[number]
            if kind == "rule":
                self.cache = None
        # Only dropping by label says how many there were.
        if len(fields) == 1:
            self.emit(f"{len(targets)} dropped")

    def command_undrop(self, kind, number):
        """Bring back a dropped rule or never, on or off as it was."""
        if number in self.collection(kind):
            raise CommandError(f"{kind} {number} is there")
        dropped = self.dropped[kind]
        if number not in dropped:
            raise CommandError(f"no {kind} {number}")
        if kind == "rule":
            self.check_layers(dropped[number], self.arity)
            self.cache = None
        self.collection(kind)[number] = dropped.pop(number)
        self.emit(f"{kind} {number} is back")

    def command_switch(self, fields, on):
        """Switch rules and nevers on or off."""
        changed = 0
        for kind, _, entry in self.select(fields):
            if entry.on != on:
                entry.on = on
                changed += 1
                if kind == "rule":
                    self.cache = None
        self.emit(f"{changed} switched {'on' if on else 'off'}")

    def command_label(self, kind, number, label):
        """Give a rule or a never a label, or take it away with an empty one."""
        self.find_rule(kind, number).label = label

    def command_labels(self):
        titles = {}
        for kind, number, entry in self.entries():
            if entry.label:
                titles.setdefault(entry.label, []).append(f"{kind} {number}")
        if not titles:
            self.emit("no labels")
        for label, found in sorted(titles.items()):
            self.emit(f"{label}: {', '.join(found)}")

    def command_facts(self, name):
        if name not in self.arity:
            raise CommandError(f"no relation {name}")
        model = self.model([])
        rows = sorted(model.tables[name].rows)
        for row in rows:
            suffix = self.given_note(name, row) if row in self.given[name] else ""
            self.emit(show_fact(name, row) + suffix)
        self.emit(f"{len(rows)} facts")

    def command_rules(self, relation):
        """Print the rules and nevers, only those with this relation if it is not None."""
        if relation is not None and relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        found = False
        for kind, number, entry in self.entries():
            atoms = cond_atoms(entry.body)
            text = show_conds(entry.body)
            if kind == "rule":
                atoms = [entry.head] + atoms
                text = f"{show_atom(entry.head, {})} if {text}"
            if relation is None or relation in [atom.relation for atom in atoms]:
                found = True
                mark = "" if entry.on else ", off"
                self.emit(f"{show_title(kind, number, entry)}{mark}: {text}")
        if not found:
            self.emit("no rules")

    def command_check(self):
        model = self.model([])
        if not self.nevers:
            self.emit("nothing to check")
        for number in sorted(self.nevers):
            never = self.nevers[number]
            title = show_title("never", number, never)
            if not never.on:
                self.emit(f"{title}: off")
                continue
            names, found = self.answers(model, never.body)
            if not found:
                self.emit(f"{title}: holds")
            elif not names:
                self.emit(f"{title}: broken")
            else:
                for values in found:
                    self.emit(f"{title}: {self.describe(names, values)}")

    def command_guard(self, word):
        if word not in ("on", "off"):
            raise CommandError(f"bad field {word}")
        if word == "off":
            self.guard = False
            self.emit("guard off")
            return
        model = self.model([])
        broken = sum(1 for _, never in self.active_nevers() if self.answers(model, never.body)[1])
        self.guard = True
        self.emit(f"guard on, {broken} broken")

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

    def command_source(self, source):
        found = self.facts_from(source)
        for name, row in found:
            others = self.given[name][row] - {source}
            note = f", also from {source_list(others)}" if others else ""
            self.emit(show_fact(name, row) + note)
        self.emit(f"{len(found)} facts")

    def command_sources(self):
        by_source = self.facts_by_source(self.given)
        if not by_source:
            self.emit("no sources")
        for source, facts in sorted(by_source.items()):
            alone = sum(1 for _, _, is_alone in facts if is_alone)
            self.emit(f"{source}: {len(facts)} facts, {alone} alone")

    def command_revoke(self, source):
        self.take_sources(self.facts_from(source), {source})

    def command_bin(self):
        found = sorted((name, row) for name, rows in self.bin.items() for row in rows)
        if not found:
            self.emit("nothing in the bin")
            return
        for name, row in found:
            self.emit(show_fact(name, row) + source_note(self.bin[name][row]))
        self.emit(f"{len(found)} facts")

    def command_empty(self):
        count = 0
        for rows in self.bin.values():
            count += len(rows)
            rows.clear()
        self.emit(f"{count} facts lost")

    def command_audit(self):
        model = self.model([])
        # Nothing is printed before all is known, because there can be an error.
        lines = (self.audit_sources(model) + self.audit_rules(model)
                 + self.audit_nevers(model) + self.audit_dropped())
        for line in lines or ["nothing to report"]:
            self.emit(line)

    def audit_sources(self, model):
        given = self.facts_by_source(self.given)
        in_bin = self.facts_by_source(self.bin)
        total = sum(len(rows) for rows in self.given.values())
        lines = []
        for source in sorted(set(given) | set(in_bin)):
            facts = given.get(source, [])
            alone = [(relation, row) for relation, row, is_alone in facts if is_alone]
            lost = self.count_lost(model, alone)
            share = number_value(Fraction(len(alone), max(total, 1)))
            lines.append(f"{source}: {len(facts)} given, {len(alone)} alone, "
                         f"{len(in_bin.get(source, []))} in the bin, {lost} would go, "
                         f"share {show_value(share)}")
        return lines

    def count_lost(self, model, facts):
        """The number of derived facts that need these given facts."""
        if not facts:
            return 0
        rest = self.model_without(facts)
        lost = 0
        for name, table in model.tables.items():
            gone = table.members - rest.tables[name].members
            lost += sum(1 for row in gone if row not in self.given[name])
        return lost

    def derived_by(self, model, rule):
        """The derived rows that this rule gives in at least one way."""
        given = self.given[rule.head.relation]
        sources = sources_for(rule.body, model.tables)
        rows = set()
        for bindings, used in solutions(rule.body, sources, model.tables, {}):
            row = head_row(rule, bindings)
            if row not in given:
                rows.add(row)
        return rows

    def audit_rules(self, model):
        results = {number: self.derived_by(model, self.rules[number])
                   for number in self.active_numbers()}
        # For every derived fact the number of rules that give it.
        givers = {}
        for number, rows in results.items():
            relation = self.rules[number].head.relation
            for row in rows:
                givers[(relation, row)] = givers.get((relation, row), 0) + 1
        lines = []
        for number, rule in sorted(self.rules.items()):
            title = show_title("rule", number, rule)
            if not rule.on:
                lines.append(f"{title}: off")
                continue
            rows = results[number]
            only = sum(1 for row in rows if givers[(rule.head.relation, row)] == 1)
            lines.append(f"{title}: {len(rows)} facts, {only} only by it")
        return lines

    def audit_nevers(self, model):
        lines = []
        for number, never in sorted(self.nevers.items()):
            title = show_title("never", number, never)
            if never.on:
                # Without a VARIABLE there is one empty answer if it is broken.
                _, found = self.answers(model, never.body)
                lines.append(f"{title}: {len(found)} answers")
            else:
                lines.append(f"{title}: off")
        return lines

    def audit_dropped(self):
        titles = [show_title(kind, number, entry) for kind in ("rule", "never")
                  for number, entry in sorted(self.dropped[kind].items())]
        return ["dropped: " + ", ".join(titles)] if titles else []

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
        elif word == "undrop":
            kind, number = rule_fields(fields)
            self.command_undrop(kind, number)
        elif word in ("off", "on"):
            self.command_switch(fields, word == "on")
        elif word == "label":
            kind, number = rule_fields(fields[:2])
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
        elif word == "revoke":
            self.command_revoke(name_field(fields[0]))
        elif word == "bin":
            self.command_bin()
        elif word == "empty":
            self.command_empty()
        elif word == "audit":
            self.command_audit()
        elif word == "rules":
            self.command_rules(name_field(fields[0]) if fields else None)
        elif word == "check":
            self.command_check()
        elif word == "guard":
            self.command_guard(fields[0])
        else:
            self.command_relations()

    def run_line(self, line):
        stripped = line.strip(" ")
        if not stripped or stripped.startswith("#"):
            return
        fields = [field for field in stripped.split(" ") if field]
        if self.guard and fields[0] in GUARDED_COMMANDS:
            self.run_guarded(line, fields)
        else:
            self.run_command(line, fields)

    def run_guarded(self, line, fields):
        """Run a command, but undo it with an error if it breaks a never."""
        old_state = dict(vars(self))
        old_length = len(self.output)
        old_model = self.model([])
        old_nevers = dict(self.active_nevers())
        # The command works on a copy, so that the old state stays as it is.
        vars(self).update(copy_state(old_state))
        try:
            self.run_command(line, fields)
            first_break = next(self.new_breaks(self.model([]), old_model, old_nevers), None)
            if first_break is not None:
                raise CommandError(first_break)
        except CommandError:
            vars(self).update(old_state)
            del self.output[old_length:]
            raise

    def run_command(self, line, fields):
        word = fields[0]
        if word in TEXT_COMMANDS:
            start = len(line) - len(line.lstrip(" ")) + len(word)
            self.run_text(word, line, start)
        elif word in PLAIN_COMMANDS:
            self.run_plain(word, fields[1:])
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
