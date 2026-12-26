"""A small deductive database: facts, rules, constraints and queries."""
import sys
from dataclasses import dataclass

KEYWORDS = ("if", "not", "is", "mod", "then", "by", "div")
COMPARISONS = ("=", "!=", "<", "<=", ">", ">=")
LIMIT = 999999
# Larger than LIMIT * LIMIT, so that order_key tells all numbers apart.
ORDER_SCALE = 10 ** 12
MAX_DERIVED = 2000
TEXT_COMMANDS = ("fact", "forget", "restore", "rule", "never", "ask", "suppose",
                 "count", "why")
# The smallest and the largest number of fields of the other commands.
PLAIN_COMMANDS = {"drop": (1, 2), "undrop": (2, 2), "off": (1, 2), "on": (1, 2),
                  "label": (3, 3), "labels": (0, 0),
                  "facts": (1, 1), "rules": (0, 1), "check": (0, 0), "relations": (0, 0),
                  "source": (1, 1), "sources": (0, 0), "revoke": (1, 1),
                  "bin": (0, 0), "empty": (0, 0), "audit": (0, 0), "guard": (1, 1)}
# The commands that the guard refuses if they would break a never.
GUARDED_COMMANDS = ("fact", "forget", "restore", "revoke", "rule", "never",
                    "drop", "undrop", "off", "on")


# The sources of a given fact are a tuple of NAMEs, each once and by name; this
# is the tuple of a fact that was given without any.
NO_SOURCES = ()


class CommandError(Exception):
    pass


# A value is (0, order key, numerator, denominator, "") for a number, which is
# in lowest terms with a positive denominator, or (1, 0, 0, 1, name) for a name.
# So numbers sort by size and before names.
def order_key(top, bottom):
    return top // bottom * ORDER_SCALE + top % bottom * ORDER_SCALE // bottom


def greatest_divisor(a, b):
    while b != 0:
        a, b = b, a % b
    return abs(a)


def number_value(top, bottom):
    """The value of top / bottom; bottom has to be positive."""
    divisor = greatest_divisor(top, bottom)
    top = top // divisor
    bottom = bottom // divisor
    return (0, order_key(top, bottom), top, bottom, "")


def name_value(name):
    return (1, 0, 0, 1, name)


def show_value(value):
    if value[0] != 0:
        return value[4]
    if value[3] == 1:
        return str(value[2])
    return f"{value[2]}/{value[3]}"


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


NO_TERM = Term("wild", number_value(0, 1), "")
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
    """A field of a command that has to be a NAME."""
    for char in field:
        if not ("a" <= char <= "z" or "0" <= char <= "9" or char == "_"):
            raise CommandError(f"bad field {field}")
    if not is_name(field):
        raise CommandError(f"bad field {field}")
    return field


def kind_field(field):
    if field not in ("rule", "never"):
        raise CommandError(f"bad field {field}")
    return field


def switch_field(field):
    if field not in ("on", "off"):
        raise CommandError(f"bad field {field}")
    return field


def label_field(field):
    """A field of a command that has to be a LABEL."""
    if field in ("rule", "never"):
        raise CommandError(f"bad field {field}")
    return name_field(field)


def number_field(field):
    """A field of a command that has to be the number of a rule or a never."""
    if not field.isdigit() or not 1 <= int(field) <= 9999:
        raise CommandError(f"bad field {field}")
    return int(field)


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

    def number(self, sign, fraction_allowed):
        """A NUMBER, or NUMBER / NUMBER where that is allowed, with its sign."""
        if self.peek().kind != "number":
            self.fail()
        top = sign * int(self.take().text)
        bottom = 1
        if fraction_allowed and self.accept("/"):
            if self.peek().kind != "number":
                self.fail()
            divisor = self.take()
            bottom = int(divisor.text)
            if bottom == 0:
                raise CommandError(f"column {divisor.column}: division by zero")
        return Term("value", number_value(top, bottom), "")

    def term(self, wild_allowed, fraction_allowed):
        token = self.peek()
        if token.kind == "name":
            self.take()
            return Term("value", name_value(token.text), "")
        if token.kind == "number":
            return self.number(1, fraction_allowed)
        if token.text == "-":
            self.take()
            return self.number(-1, fraction_allowed)
        if token.kind == "var":
            self.take()
            return Term("var", number_value(0, 1), token.text)
        if token.kind == "wild" and wild_allowed:
            self.take()
            return NO_TERM
        self.fail()
        return NO_TERM

    def source_names(self):
        """The NAMEs of a "from" part, each once and as typed; none without it."""
        names = []
        # "from" is no special word: directly after an ATOM no NAME can stand.
        if self.accept("from"):
            names.append(self.name())
            while self.accept(","):
                name = self.name()
                if name not in names:
                    names.append(name)
        return names

    def atom(self):
        if self.peek().kind != "name":
            self.fail()
        relation = self.take().text
        terms = []
        if self.accept("("):
            terms.append(self.term(True, True))
            while self.accept(","):
                terms.append(self.term(True, True))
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
        right = self.term(False, True)
        return Cond("cmp", NO_ATOM, op, left, right, NO_EXPR)

    def cond(self):
        token = self.peek()
        if token.text == "not":
            self.take()
            return Cond("not", self.atom(), "", NO_TERM, NO_TERM, NO_EXPR)
        if token.kind == "name":
            following = self.tokens[self.index + 1].text
            if following in COMPARISONS:
                return self.comparison(self.term(False, True))
            return Cond("atom", self.atom(), "", NO_TERM, NO_TERM, NO_EXPR)
        left = self.term(False, True)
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
        # A / in an EXPR is always the operator, so no fraction is read here.
        return Expr("term", self.term(False, False), [])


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


def show_operand(expr, bindings):
    """An operand, without the parentheses that the ranks of operators ask for."""
    shown = show_expr(expr, bindings)
    if expr.op == "term" and expr.term.kind == "var" and expr.term.name in bindings:
        value = bindings[expr.term.name]
        if value[0] == 0 and value[3] != 1:
            return f"({shown})"
    return shown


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


def show_origin(sources):
    """What is printed behind a fact for its sources."""
    if not sources:
        return ""
    return ", from " + ", ".join(sources)


def show_fact(relation, row):
    if not row:
        return relation
    inner = ", ".join([show_value(value) for value in row])
    return f"{relation}({inner})"


# ---------------------------------------------------------------- variables

def cond_atoms(conds):
    return [cond.atom for cond in conds if cond.kind in ("atom", "not")]


def has_relation(atoms, relation):
    return any(atom.relation == relation for atom in atoms)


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


def fitting_rows(atom, rows):
    """The rows that the atom fits, as a new list."""
    return [row for row in rows if fit(atom, row, {}) is not None]


# Arithmetic on the numbers top / bottom of two values. With the limits on
# values, no step here needs more than 64 bits.

def limited(top, bottom):
    """The value of top / bottom, or None if it is beyond the limits."""
    divisor = greatest_divisor(top, bottom)
    top = top // divisor
    bottom = bottom // divisor
    if bottom > LIMIT or abs(top) > LIMIT * bottom:
        return None
    return number_value(top, bottom)


def times(top, bottom, other_top, other_bottom):
    """The limited product; the factors are reduced before they are multiplied."""
    first = greatest_divisor(top, other_bottom)
    second = greatest_divisor(other_top, bottom)
    left = top // first
    right = other_top // second
    under = (bottom // second) * (other_bottom // first)
    if under > LIMIT or (left != 0 and abs(right) > LIMIT * under // abs(left)):
        return None
    return number_value(left * right, under)


def calculate(op, a, b):
    """The value of one step with two numbers, or None if there is none."""
    top = a[2]
    bottom = a[3]
    other_top = b[2]
    other_bottom = b[3]
    if op == "+":
        return limited(top * other_bottom + other_top * bottom, bottom * other_bottom)
    if op == "-":
        return limited(top * other_bottom - other_top * bottom, bottom * other_bottom)
    if op == "*":
        return times(top, bottom, other_top, other_bottom)
    if other_top == 0:
        return None
    if op == "/":
        if other_top < 0:
            return times(top, bottom, -other_bottom, -other_top)
        return times(top, bottom, other_bottom, other_top)
    if op == "div":
        return limited(top * other_bottom // (bottom * other_top), 1)
    rest = top * other_bottom % (other_top * bottom)
    return limited(rest, bottom * other_bottom)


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
    return calculate(expr.op, left, right)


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
    # "is" gives numbers only, also if the EXPR is a single VARIABLE.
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

    def derived_facts(self):
        """All facts that are not given, as (relation, row)."""
        found = []
        for name, table in self.tables.items():
            found.extend([(name, row) for row in table.rows if row not in self.given[name]])
        return found

    def derived_by(self, rule):
        """The set of the rows of derived facts that the rule gives in some way."""
        given = self.given[rule.head.relation]
        sources = sources_for(rule.body, self.tables)
        found = set()
        for bindings, used in solutions(rule.body, sources, self.tables, {}):
            row = head_row(rule, bindings)
            if row not in given:
                found.add(row)
        return found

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

# In these functions, facts are given facts or the bin of a Database:
# {relation: {row: sources}}.

def count_sources(facts):
    """For every source, the number of facts that have it."""
    counts = {}
    for rows in facts.values():
        for sources in rows.values():
            for source in sources:
                counts[source] = counts.get(source, 0) + 1
    return counts


def count_alone(facts):
    """For every source that is the only one of a fact, the number of such facts."""
    counts = {}
    for rows in facts.values():
        for sources in rows.values():
            if len(sources) == 1:
                counts[sources[0]] = counts.get(sources[0], 0) + 1
    return counts


class Database:
    def __init__(self):
        self.arity = {}
        self.given = {}    # for every relation: {row of a given fact: its sources}
        self.bin = {}      # the given facts that were removed, in the same form
        self.rules = {}
        self.nevers = {}
        self.dropped_rules = {}
        self.dropped_nevers = {}
        self.rule_count = 0
        self.never_count = 0
        # (kind, number) of the rules and nevers that are off, also of dropped ones
        self.off = set()
        # {(kind, number): label} of the rules and nevers, also of dropped ones
        self.labels = {}
        self.cache = None
        self.guard = False
        self.output = []

    def take_state(self, other):
        """Take over all that guarded commands can change, as copies.

        Everything that such a command changes has to be copied here. Rules,
        nevers and models are never changed themselves, so they are shared.
        """
        self.arity = dict(other.arity)
        self.given = {name: dict(rows) for name, rows in other.given.items()}
        self.bin = {name: dict(rows) for name, rows in other.bin.items()}
        self.rules = dict(other.rules)
        self.nevers = dict(other.nevers)
        self.dropped_rules = dict(other.dropped_rules)
        self.dropped_nevers = dict(other.dropped_nevers)
        self.rule_count = other.rule_count
        self.never_count = other.never_count
        self.off = set(other.off)
        self.labels = dict(other.labels)
        self.cache = other.cache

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

    def remove_given(self, relation, row):
        """Move a given fact to the bin."""
        self.bin[relation][row] = self.given[relation][row]
        del self.given[relation][row]
        self.cache = None

    def restore_given(self, relation, row):
        """Move a fact from the bin back to the given ones."""
        self.given[relation][row] = self.bin[relation][row]
        del self.bin[relation][row]
        self.cache = None

    def take_sources(self, relation, row, names):
        """Take sources away from a given fact; return whether the fact is gone."""
        left = tuple([source for source in self.given[relation][row] if source not in names])
        if left:
            self.given[relation][row] = left
            return False
        # The fact goes to the bin with the sources that it had before.
        self.remove_given(relation, row)
        return True

    def report_removal(self, gone, stay):
        self.emit(f"{gone} facts gone")
        if stay:
            self.emit(f"{stay} facts stay")

    def show_given(self, relation, row):
        """What is printed behind a given fact."""
        return ", given" + show_origin(self.given[relation][row])

    def facts_from(self, source):
        """The given facts with this source, by relation and terms; not none."""
        found = []
        for relation in sorted(self.given):
            rows = self.given[relation]
            matching = [row for row in rows if source in rows[row]]
            found.extend([(relation, row) for row in sorted(matching)])
        if not found:
            raise CommandError(f"no source {source}")
        return found

    def require_layers(self, rule, relations):
        """Check that the layers are possible with one more rule."""
        # The rules that are off count here, too, so that they can be switched on.
        every = [self.rules[number] for number in sorted(self.rules)]
        if layers(every + [rule], relations) is None:
            raise CommandError(f"{rule.head.relation} depends on its own negation")

    def is_off(self, kind, number):
        return (kind, number) in self.off

    def active_numbers(self):
        """The numbers of the rules that are on."""
        return [number for number in sorted(self.rules) if not self.is_off("rule", number)]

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
                    row = tuple([term.value for term in atom.terms])
                    given[atom.relation].setdefault(row, NO_SOURCES)
            model = Model(self.arity, given, self.active_rules())
            if not extra:
                self.cache = model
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

    def never_answers(self, model, number):
        """The answers of a never; none if it is not there, dropped or off."""
        if number not in self.nevers or self.is_off("never", number):
            return [], []
        return self.answers(model, self.nevers[number])

    def new_breaks(self, model, before, model_before):
        """A text for every answer of a never here that it did not have before.

        "before" is the database from before, which can be this one, too.
        """
        texts = []
        for number in sorted(self.nevers):
            names, found = self.never_answers(model, number)
            if not found:
                continue
            old_names, old = before.never_answers(model_before, number)
            known = set(old)
            text = f"{self.show_numbered('never', number)} would be broken"
            for values in found:
                if values in known:
                    continue
                if names:
                    texts.append(f"{text}: {self.describe(names, values)}")
                else:
                    texts.append(text)
        return texts

    def run_guarded(self, word, line, fields):
        """Do a command on a copy first, and only keep it if it breaks nothing."""
        trial = Database()
        trial.take_state(self)
        trial.run_command(word, line, fields)
        breaks = trial.new_breaks(trial.model([]), self, self.model([]))
        if breaks:
            raise CommandError(breaks[0])
        self.take_state(trial)
        self.output.extend(trial.output)

    def command_guard(self, word):
        if word == "off":
            self.guard = False
            self.emit("guard off")
            return
        model = self.model([])
        broken = 0
        for number in self.nevers:
            names, found = self.never_answers(model, number)
            if found:
                broken += 1
        self.guard = True
        self.emit(f"guard on, {broken} broken")

    # ---- commands with a text

    def command_fact(self, parser):
        atoms = parser.atoms()
        names = parser.source_names()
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
                self.bin[atom.relation].pop(row, None)
            held = self.given[atom.relation].get(row, NO_SOURCES)
            self.given[atom.relation][row] = tuple(sorted(set(list(held) + names)))
        self.emit(f"{added} new facts")

    def command_forget(self, parser):
        atoms = parser.atoms()
        names = parser.source_names()
        parser.finish()
        self.check_relations(atoms, False)
        if names:
            counts = count_sources(self.given)
            for name in names:
                if name not in counts:
                    raise CommandError(f"no source {name}")
        gone = 0
        stay = 0
        for atom in atoms:
            rows = self.given[atom.relation]
            for row in fitting_rows(atom, rows):
                if not names:
                    self.remove_given(atom.relation, row)
                    gone += 1
                # A fact that an earlier ATOM fitted has none of the names left.
                elif any(source in names for source in rows[row]):
                    if self.take_sources(atom.relation, row, names):
                        gone += 1
                    else:
                        stay += 1
        self.report_removal(gone, stay)

    def command_restore(self, parser):
        atoms = parser.atoms()
        parser.finish()
        self.check_relations(atoms, False)
        back = 0
        for atom in atoms:
            for row in fitting_rows(atom, self.bin[atom.relation]):
                self.restore_given(atom.relation, row)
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
        self.rule_count += 1
        self.rules[self.rule_count] = rule
        self.cache = None
        self.emit(f"rule {self.rule_count}")

    def command_never(self, parser):
        conds = parser.conds()
        parser.finish()
        atoms = cond_atoms(conds)
        new = self.check_relations(atoms, True)
        require_known(conds)
        self.create(new)
        self.never_count += 1
        self.nevers[self.never_count] = conds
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
            breaks = self.new_breaks(model, self, self.model([]))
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
                self.emit(indent + shown + self.show_given(name, fact))
                continue
            if (name, fact) in printed:
                self.emit(f"{indent}{shown}, see above")
                continue
            printed.add((name, fact))
            number, bindings, used = self.best_way(model, numbers, name, fact, tables_below(level))
            self.emit(f"{indent}{shown}, by {self.show_numbered('rule', number)}")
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

    def require_numbered(self, kind, number):
        collection = self.rules if kind == "rule" else self.nevers
        if number not in collection:
            raise CommandError(f"no {kind} {number}")

    def present(self):
        """All rules and then all nevers that are there, as (kind, number)."""
        found = [("rule", number) for number in sorted(self.rules)]
        found.extend([("never", number) for number in sorted(self.nevers)])
        return found

    def numbered_target(self, kind, number):
        """The rule or never with this number, as a list of one."""
        self.require_numbered(kind, number)
        return [(kind, number)]

    def labelled_targets(self, label):
        """The rules and nevers with this label that are there; not none."""
        found = [key for key in self.present() if self.labels.get(key, "") == label]
        if not found:
            raise CommandError(f"no label {label}")
        return found

    def command_label(self, kind, number, label):
        """Give a rule or a never a label, or take it away if label is empty."""
        self.require_numbered(kind, number)
        if label:
            self.labels[(kind, number)] = label
        else:
            self.labels.pop((kind, number), None)

    def command_labels(self):
        groups = {}
        for kind, number in self.present():
            label = self.labels.get((kind, number), "")
            if label:
                if label not in groups:
                    groups[label] = []
                groups[label].append(f"{kind} {number}")
        if not groups:
            self.emit("no labels")
        for label in sorted(groups):
            self.emit(f"{label}: {', '.join(groups[label])}")

    def command_drop(self, targets):
        for kind, number in targets:
            if kind == "rule":
                self.dropped_rules[number] = self.rules[number]
                del self.rules[number]
                self.cache = None
            else:
                self.dropped_nevers[number] = self.nevers[number]
                del self.nevers[number]

    def command_undrop(self, kind, number):
        count = self.rule_count if kind == "rule" else self.never_count
        if number > count:
            raise CommandError(f"no {kind} {number}")
        dropped = self.dropped_rules if kind == "rule" else self.dropped_nevers
        if number not in dropped:
            raise CommandError(f"{kind} {number} is there")
        if kind == "rule":
            rule = self.dropped_rules[number]
            self.require_layers(rule, set(self.arity))
            self.rules[number] = rule
            del self.dropped_rules[number]
            self.cache = None
        else:
            self.nevers[number] = self.dropped_nevers[number]
            del self.dropped_nevers[number]
        self.emit(f"{kind} {number} is back")

    def command_switch(self, word, targets):
        """Switch rules and nevers "off" or "on"."""
        switched = 0
        for kind, number in targets:
            if self.is_off(kind, number) == (word == "off"):
                continue
            if word == "off":
                self.off.add((kind, number))
            else:
                self.off.discard((kind, number))
            if kind == "rule":
                self.cache = None
            switched += 1
        self.emit(f"{switched} switched {word}")

    def command_facts(self, name):
        if name not in self.arity:
            raise CommandError(f"no relation {name}")
        model = self.model([])
        rows = sorted(model.tables[name].rows)
        for row in rows:
            suffix = self.show_given(name, row) if row in self.given[name] else ""
            self.emit(show_fact(name, row) + suffix)
        self.emit(f"{len(rows)} facts")

    def show_numbered(self, kind, number):
        """A rule or a never by its number, with its label if it has one."""
        label = self.labels.get((kind, number), "")
        if label:
            return f"{kind} {number} ({label})"
        return f"{kind} {number}"

    def show_heading(self, kind, number):
        """What is printed before a rule or a never in "rules"."""
        shown = self.show_numbered(kind, number)
        if self.is_off(kind, number):
            return f"{shown}, off"
        return shown

    def command_rules(self, relation):
        """Print the rules and nevers with this relation, or all if it is empty."""
        if relation and relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        found = False
        for number in sorted(self.rules):
            rule = self.rules[number]
            if not relation or has_relation([rule.head] + cond_atoms(rule.body), relation):
                found = True
                heading = self.show_heading("rule", number)
                self.emit(f"{heading}: {show_atom(rule.head, {})} if {show_conds(rule.body)}")
        for number in sorted(self.nevers):
            conds = self.nevers[number]
            if not relation or has_relation(cond_atoms(conds), relation):
                found = True
                self.emit(f"{self.show_heading('never', number)}: {show_conds(conds)}")
        if not found:
            self.emit("no rules")

    def command_check(self):
        model = self.model([])
        if not self.nevers:
            self.emit("nothing to check")
        for number in sorted(self.nevers):
            shown = self.show_numbered("never", number)
            if self.is_off("never", number):
                self.emit(f"{shown}: off")
                continue
            names, found = self.answers(model, self.nevers[number])
            if not found:
                self.emit(f"{shown}: holds")
            elif not names:
                self.emit(f"{shown}: broken")
            else:
                for values in found:
                    self.emit(f"{shown}: {self.describe(names, values)}")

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
        for relation, row in found:
            others = [name for name in self.given[relation][row] if name != source]
            suffix = ", also from " + ", ".join(others) if others else ""
            self.emit(show_fact(relation, row) + suffix)
        self.emit(f"{len(found)} facts")

    def command_sources(self):
        counts = count_sources(self.given)
        if not counts:
            self.emit("no sources")
        alone = count_alone(self.given)
        for source in sorted(counts):
            self.emit(f"{source}: {counts[source]} facts, {alone.get(source, 0)} alone")

    def command_revoke(self, source):
        gone = 0
        stay = 0
        for relation, row in self.facts_from(source):
            if self.take_sources(relation, row, [source]):
                gone += 1
            else:
                stay += 1
        self.report_removal(gone, stay)

    def command_bin(self):
        count = 0
        for relation in sorted(self.bin):
            rows = self.bin[relation]
            for row in sorted(rows):
                self.emit(show_fact(relation, row) + show_origin(rows[row]))
                count += 1
        if count == 0:
            self.emit("nothing in the bin")
        else:
            self.emit(f"{count} facts")

    def command_empty(self):
        lost = 0
        for rows in self.bin.values():
            lost += len(rows)
            rows.clear()
        self.emit(f"{lost} facts lost")

    def count_lost(self, model, source):
        """The number of derived facts of the model that revoking a source removes."""
        given = {}
        for name, rows in self.given.items():
            given[name] = {row: held for row, held in rows.items() if held != (source,)}
        after = Model(self.arity, given, self.active_rules())
        if after.too_many:
            raise CommandError("too many facts")
        lost = 0
        for relation, row in model.derived_facts():
            if row not in after.tables[relation].members:
                lost += 1
        return lost

    def audit_sources(self, model):
        counts = count_sources(self.given)
        alone = count_alone(self.given)
        binned = count_sources(self.bin)
        total = sum([len(rows) for rows in self.given.values()])
        lines = []
        for source in sorted(set(counts) | set(binned)):
            only = alone.get(source, 0)
            lost = self.count_lost(model, source) if only else 0
            share = show_value(number_value(only, max(total, 1)))
            lines.append(f"{source}: {counts.get(source, 0)} given, {only} alone, "
                         f"{binned.get(source, 0)} in the bin, {lost} would go, share {share}")
        return lines

    def audit_rules(self, model):
        derived = {}
        givers = {}    # for every derived fact, the number of rules that give it
        for number in self.active_numbers():
            rule = self.rules[number]
            derived[number] = model.derived_by(rule)
            for row in derived[number]:
                key = (rule.head.relation, row)
                givers[key] = givers.get(key, 0) + 1
        lines = []
        for number in sorted(self.rules):
            shown = self.show_numbered("rule", number)
            if self.is_off("rule", number):
                lines.append(f"{shown}: off")
                continue
            relation = self.rules[number].head.relation
            only = 0
            for row in derived[number]:
                if givers[(relation, row)] == 1:
                    only += 1
            lines.append(f"{shown}: {len(derived[number])} facts, {only} only by it")
        return lines

    def audit_nevers(self, model):
        lines = []
        for number in sorted(self.nevers):
            shown = self.show_numbered("never", number)
            if self.is_off("never", number):
                lines.append(f"{shown}: off")
            else:
                names, found = self.answers(model, self.nevers[number])
                lines.append(f"{shown}: {len(found)} answers")
        return lines

    def audit_dropped(self):
        shown = [self.show_numbered("rule", number) for number in sorted(self.dropped_rules)]
        shown.extend([self.show_numbered("never", number) for number in sorted(self.dropped_nevers)])
        if not shown:
            return []
        return ["dropped: " + ", ".join(shown)]

    def command_audit(self):
        model = self.model([])
        # Nothing is printed before all is known, because an error can still come.
        lines = self.audit_sources(model) + self.audit_rules(model)
        lines += self.audit_nevers(model) + self.audit_dropped()
        if not lines:
            lines.append("nothing to report")
        for text in lines:
            self.emit(text)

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
        if word in ("drop", "off", "on"):
            self.run_targets(word, fields)
        elif word == "label":
            kind = kind_field(fields[0])
            number = number_field(fields[1])
            label = "" if fields[2] == "-" else label_field(fields[2])
            self.command_label(kind, number, label)
        elif word == "labels":
            self.command_labels()
        elif word == "undrop":
            kind = kind_field(fields[0])
            self.command_undrop(kind, number_field(fields[1]))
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
        elif word == "rules":
            self.command_rules(name_field(fields[0]) if fields else "")
        elif word == "check":
            self.command_check()
        elif word == "audit":
            self.command_audit()
        elif word == "guard":
            self.command_guard(switch_field(fields[0]))
        else:
            self.command_relations()

    def run_targets(self, word, fields):
        """Run "drop", "off" or "on", whose fields are "KIND N" or "LABEL"."""
        by_label = len(fields) == 1
        if by_label:
            targets = self.labelled_targets(label_field(fields[0]))
        else:
            kind = kind_field(fields[0])
            targets = self.numbered_target(kind, number_field(fields[1]))
        if word == "drop":
            self.command_drop(targets)
            if by_label:
                self.emit(f"{len(targets)} dropped")
        else:
            self.command_switch(word, targets)

    def run_command(self, word, line, fields):
        """Do the command of a line; the fields are those behind its word."""
        if word in TEXT_COMMANDS:
            start = len(line) - len(line.lstrip(" ")) + len(word)
            self.run_text(word, line, start)
        elif word in PLAIN_COMMANDS:
            self.run_plain(word, fields)
        else:
            raise CommandError(f"unknown command {word}")

    def run_line(self, line):
        stripped = line.strip(" ")
        if not stripped or stripped.startswith("#"):
            return
        fields = [field for field in stripped.split(" ") if field]
        word = fields[0]
        if self.guard and word in GUARDED_COMMANDS:
            self.run_guarded(word, line, fields[1:])
        else:
            self.run_command(word, line, fields[1:])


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
