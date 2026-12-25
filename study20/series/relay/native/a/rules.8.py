"""Keep facts and rules, and answer questions about everything that follows from them."""

import sys
from math import gcd

MAX_DERIVED = 2000
MAX_NUMBER = 999999
# Two different numbers are more than 1 / ORDER_SCALE apart, as their denominators are at
# most MAX_NUMBER.
ORDER_SCALE = 10 ** 12
KEYWORDS = ("if", "not", "is", "mod", "then", "by", "div")
COMPARISONS = ("=", "!=", "<", "<=", ">", ">=")
RANKS = {"+": 1, "-": 1, "*": 2, "/": 2, "mod": 2, "div": 2}
LEAF_RANK = 3
# A fraction in place of a variable needs parentheses next to every operator.
FRACTION_RANK = 0

# Kinds of tokens; keywords, signs and _ are symbols.
NAME, VARIABLE, NUMBER, SYMBOL, END = "name", "variable", "number", "symbol", "end"
# Kinds of terms.
CONSTANT, BOUND_NAME, ANYTHING = "constant", "variable", "anything"
# Kinds of conditions.
MATCH, ABSENT, COMPARE, ASSIGN = "match", "absent", "compare", "assign"

# A value is (0, ORDER, NUMERATOR, DENOMINATOR, "") for a number in lowest terms, ORDER being
# a whole number that grows with its size, or (1, 0, 0, 1, NAME). So values sort in the order
# of the task.
UNBOUND = (-1, 0, 0, 1, "")
# More than the height of any fact.
ANY_HEIGHT = 10 ** 9


class CommandError(Exception):
    """An error message for the line of the current command."""


def number_value(numerator, denominator):
    """The value of a fraction, or UNBOUND if it is not within the limits for numbers."""
    divisor = gcd(numerator, denominator)
    if denominator < 0:
        divisor = -divisor
    numerator //= divisor
    denominator //= divisor
    if denominator > MAX_NUMBER or abs(numerator) > MAX_NUMBER * denominator:
        return UNBOUND
    whole = numerator // denominator
    rest = numerator % denominator
    order = whole * ORDER_SCALE + rest * ORDER_SCALE // denominator
    return (0, order, numerator, denominator, "")


def name_value(name):
    return (1, 0, 0, 1, name)


def is_fraction(value):
    """Tell if a value is a number that is not whole."""
    return value[3] != 1


def format_value(value):
    if value[0] == 1:
        return value[4]
    return f"{value[2]}/{value[3]}" if is_fraction(value) else str(value[2])


# ---------------------------------------------------------------- parts of a text


class Token:
    def __init__(self, kind, text, column):
        self.kind = kind
        self.text = text
        self.column = column


class Term:
    """A constant, a variable with its slot in the bindings, or _."""

    def __init__(self, kind, value, name):
        self.kind = kind
        self.value = value
        self.name = name
        self.slot = -1

    def known_value(self, binding):
        """The value to print; UNBOUND if there is none, as always in an empty binding."""
        if self.kind == BOUND_NAME and binding:
            return binding[self.slot]
        return self.value

    def format(self, binding):
        value = self.known_value(binding)
        return self.name if value == UNBOUND else format_value(value)

    def value_in(self, binding):
        return self.value if self.kind == CONSTANT else binding[self.slot]


class Atom:
    def __init__(self, relation, terms):
        self.relation = relation
        self.terms = terms

    def format(self, binding):
        if not self.terms:
            return self.relation
        return self.relation + "(" + ", ".join([t.format(binding) for t in self.terms]) + ")"

    def row(self, binding):
        return tuple([term.value_in(binding) for term in self.terms])


def fact_atom(relation, row):
    """The ATOM that says a fact."""
    return Atom(relation, [Term(CONSTANT, value, "") for value in row])


class ExprItem:
    """One item of an expression in postfix order: an operator, or else an operand."""

    def __init__(self, operator, operand):
        self.operator = operator
        self.operand = operand


class Condition:
    """MATCH and ABSENT use atom; COMPARE uses left, operator, right; ASSIGN uses left, expr."""

    def __init__(self, kind, atom, left, operator, right, expr):
        self.kind = kind
        self.atom = atom
        self.left = left
        self.operator = operator
        self.right = right
        self.expr = expr

    def format(self, binding):
        if self.kind == MATCH:
            return self.atom.format(binding)
        if self.kind == ABSENT:
            return "not " + self.atom.format(binding)
        if self.kind == COMPARE:
            return f"{self.left.format(binding)} {self.operator} {self.right.format(binding)}"
        return f"{self.left.format(binding)} is {format_expr(self.expr, binding)}"


class Statement:
    """The parsed text of a command: ATOMs, then CONDs, then the variables behind "by".
    The sources are the NAMEs behind the "from" of a fact or forget, as they stand there.
    A rule or a never can be switched off and can have a label; "" stands for none."""

    def __init__(self, atoms, conditions, groups, sources):
        self.atoms = atoms
        self.conditions = conditions
        self.groups = groups
        self.sources = sources
        self.variables = []
        self.is_on = True
        self.label = ""

    def all_atoms(self):
        return self.atoms + [c.atom for c in self.conditions if c.kind in (MATCH, ABSENT)]

    def blank_binding(self):
        return [UNBOUND] * len(self.variables)

    def format_conditions(self):
        return ", ".join([condition.format([]) for condition in self.conditions])


def format_expr(expr, binding):
    """Write an expression with only the parentheses that it needs."""
    stack = []
    for item in expr:
        if item.operator == "":
            fraction = is_fraction(item.operand.known_value(binding))
            rank = FRACTION_RANK if fraction else LEAF_RANK
            stack.append((item.operand.format(binding), rank))
            continue
        rank = RANKS[item.operator]
        right, right_rank = stack.pop()
        left, left_rank = stack.pop()
        if left_rank < rank:
            left = f"({left})"
        if right_rank <= rank:
            right = f"({right})"
        stack.append((f"{left} {item.operator} {right}", rank))
    return stack[0][0]


def calculate(left, operator, right):
    """The result of one step with two numbers, or UNBOUND if the step is not possible."""
    if operator == "*":
        return number_value(left[2] * right[2], left[3] * right[3])
    # Both numbers as numerators over the same denominator.
    a = left[2] * right[3]
    b = right[2] * left[3]
    denominator = left[3] * right[3]
    if operator == "+":
        return number_value(a + b, denominator)
    if operator == "-":
        return number_value(a - b, denominator)
    if b == 0:
        return UNBOUND
    if operator == "/":
        return number_value(a, b)
    if operator == "div":
        return number_value(a // b, 1)
    return number_value(a % b, denominator)


def evaluate(expr, binding):
    """The value of an expression, or UNBOUND if a step of it is not possible or an operand
    is a NAME, even the only one."""
    stack = []
    for item in expr:
        if item.operator == "":
            value = item.operand.value_in(binding)
            if value[0] != 0:
                return UNBOUND
            stack.append(value)
            continue
        right = stack.pop()
        left = stack.pop()
        result = calculate(left, item.operator, right)
        if result == UNBOUND:
            return UNBOUND
        stack.append(result)
    return stack[0]


def compare(left, operator, right):
    if operator == "=":
        return left == right
    if operator == "!=":
        return left != right
    if operator == "<":
        return left < right
    if operator == "<=":
        return left <= right
    if operator == ">":
        return left > right
    return left >= right


# ---------------------------------------------------------------- reading a text


def is_word_char(char):
    return "a" <= char <= "z" or "A" <= char <= "Z" or "0" <= char <= "9" or char == "_"


def is_name(word):
    return "a" <= word[0] <= "z" and word == word.lower() and word not in KEYWORDS


def check_name_field(field):
    if not all([is_word_char(char) for char in field]) or not is_name(field):
        raise CommandError(f"bad field {field}")


def check_label_field(field):
    check_name_field(field)
    if field in ("rule", "never"):
        raise CommandError(f"bad field {field}")


def check_number_fields(kind, number):
    """Check the two fields that name a rule or a never by its number."""
    if kind not in ("rule", "never"):
        raise CommandError(f"bad field {kind}")
    if not number.isdigit() or not 1 <= int(number) <= 9999:
        raise CommandError(f"bad field {number}")


def make_word_token(word, column):
    if word == "_" or word in KEYWORDS:
        return Token(SYMBOL, word, column)
    if word.isdigit():
        if int(word) > MAX_NUMBER:
            raise CommandError(f"column {column}: number too large")
        return Token(NUMBER, word, column)
    if "A" <= word[0] <= "Z":
        return Token(VARIABLE, word, column)
    if is_name(word):
        return Token(NAME, word, column)
    raise CommandError(f"column {column}: bad word {word}")


def tokenize(line, start):
    """Cut the line, which has no spaces at its end, into tokens from the index start on."""
    tokens = []
    pos = start
    while pos < len(line):
        char = line[pos]
        column = pos + 1
        if char == " ":
            pos += 1
        elif is_word_char(char):
            end = pos
            while end < len(line) and is_word_char(line[end]):
                end += 1
            tokens.append(make_word_token(line[pos:end], column))
            pos = end
        elif line[pos:pos + 2] in ("!=", "<=", ">="):
            tokens.append(Token(SYMBOL, line[pos:pos + 2], column))
            pos += 2
        elif char in "(),=<>+-*/":
            tokens.append(Token(SYMBOL, char, column))
            pos += 1
        else:
            raise CommandError(f"column {column}: unexpected character {char}")
    tokens.append(Token(END, "", len(line) + 1))
    return tokens


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos]

    def advance(self):
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def at_symbol(self, text):
        token = self.peek()
        return token.kind == SYMBOL and token.text == text

    def accept(self, text):
        if self.at_symbol(text):
            self.pos += 1
            return True
        return False

    def fail(self):
        token = self.peek()
        what = "end" if token.kind == END else token.text
        raise CommandError(f"column {token.column}: unexpected {what}")

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def expect_kind(self, kind):
        if self.peek().kind != kind:
            self.fail()
        return self.advance()

    def term(self, anything_allowed):
        token = self.peek()
        if token.kind == NAME:
            self.advance()
            return Term(CONSTANT, name_value(token.text), "")
        if token.kind == VARIABLE:
            return self.variable()
        if anything_allowed and self.accept("_"):
            return Term(ANYTHING, UNBOUND, "_")
        return self.fraction()

    def signed_number(self):
        sign = -1 if self.accept("-") else 1
        return sign * int(self.expect_kind(NUMBER).text)

    def number(self):
        return Term(CONSTANT, number_value(self.signed_number(), 1), "")

    def fraction(self):
        """Read NUMBER or NUMBER / NUMBER, perhaps with a - before it."""
        numerator = self.signed_number()
        denominator = 1
        if self.accept("/"):
            token = self.expect_kind(NUMBER)
            denominator = int(token.text)
            if denominator == 0:
                raise CommandError(f"column {token.column}: division by zero")
        return Term(CONSTANT, number_value(numerator, denominator), "")

    def variable(self):
        return Term(BOUND_NAME, UNBOUND, self.expect_kind(VARIABLE).text)

    def atom(self):
        relation = self.expect_kind(NAME).text
        terms = []
        if self.accept("("):
            terms.append(self.term(True))
            while self.accept(","):
                terms.append(self.term(True))
            self.expect(")")
        return Atom(relation, terms)

    def atoms(self):
        atoms = [self.atom()]
        while self.accept(","):
            atoms.append(self.atom())
        return atoms

    def variables(self):
        variables = [self.variable()]
        while self.accept(","):
            variables.append(self.variable())
        return variables

    def conditions(self):
        conditions = [self.condition()]
        while self.accept(","):
            conditions.append(self.condition())
        return conditions

    def condition(self):
        nothing = Term(ANYTHING, UNBOUND, "_")
        no_atom = Atom("", [])
        if self.accept("not"):
            return Condition(ABSENT, self.atom(), nothing, "", nothing, [])
        if self.peek().kind == NAME and self.tokens[self.pos + 1].text not in COMPARISONS:
            return Condition(MATCH, self.atom(), nothing, "", nothing, [])
        starts_with_variable = self.peek().kind == VARIABLE
        left = self.term(False)
        if starts_with_variable and self.accept("is"):
            return Condition(ASSIGN, no_atom, left, "", nothing, self.expression())
        if self.peek().text not in COMPARISONS:
            self.fail()
        operator = self.advance().text
        return Condition(COMPARE, no_atom, left, operator, self.term(False), [])

    def expression(self):
        """Read an expression into postfix order."""
        items = []
        waiting = []
        depth = 0
        while True:
            while self.accept("("):
                waiting.append("(")
                depth += 1
            operand = self.variable() if self.peek().kind == VARIABLE else self.number()
            items.append(ExprItem("", operand))
            while depth > 0 and self.accept(")"):
                while waiting[-1] != "(":
                    items.append(ExprItem(waiting.pop(), operand))
                waiting.pop()
                depth -= 1
            operator = self.peek().text
            if operator not in RANKS:
                break
            self.advance()
            while waiting and waiting[-1] != "(" and RANKS[waiting[-1]] >= RANKS[operator]:
                items.append(ExprItem(waiting.pop(), operand))
            waiting.append(operator)
        if depth > 0:
            self.fail()
        while waiting:
            items.append(ExprItem(waiting.pop(), operand))
        return items

    def sources(self):
        """Read "from NAME, NAME, ...", which may be missing; from is an ordinary NAME
        elsewhere."""
        token = self.peek()
        if token.kind != NAME or token.text != "from":
            return []
        self.advance()
        names = [self.expect_kind(NAME).text]
        while self.accept(","):
            names.append(self.expect_kind(NAME).text)
        return names

    def statement(self, command):
        atoms = []
        conditions = []
        groups = []
        sources = []
        if command in ("fact", "forget"):
            atoms = self.atoms()
            sources = self.sources()
        elif command == "restore":
            atoms = self.atoms()
        elif command == "why":
            atoms = [self.atom()]
        elif command == "rule":
            atoms = [self.atom()]
            self.expect("if")
            conditions = self.conditions()
        elif command == "suppose":
            atoms = self.atoms()
            self.expect("then")
            conditions = self.conditions()
        else:
            conditions = self.conditions()
            if command == "count":
                self.expect("by")
                groups = self.variables()
        if self.peek().kind != END:
            self.fail()
        return Statement(atoms, conditions, groups, sources)


# ---------------------------------------------------------------- variables of a text


class Scope:
    """Gives slots to the variables of a statement and finds those that are not known."""

    def __init__(self, statement):
        self.statement = statement
        self.slots = {}
        self.known = set()

    def assign_slot(self, term):
        if term.kind != BOUND_NAME:
            return
        if term.name not in self.slots:
            self.slots[term.name] = len(self.slots)
            self.statement.variables.append(term.name)
        term.slot = self.slots[term.name]

    def assign_slots(self):
        """Number the variables as they first occur in the CONDs, then those elsewhere."""
        for condition in self.statement.conditions:
            for term in condition.atom.terms:
                self.assign_slot(term)
            self.assign_slot(condition.left)
            self.assign_slot(condition.right)
            for item in condition.expr:
                self.assign_slot(item.operand)
        for atom in self.statement.atoms:
            for term in atom.terms:
                self.assign_slot(term)
        for term in self.statement.groups:
            self.assign_slot(term)

    def require_known(self, term, anything_allowed):
        if term.kind == CONSTANT or term.name in self.known:
            return
        if term.kind == ANYTHING and anything_allowed:
            return
        raise CommandError(f"{term.name} is not known")

    def check_atoms(self):
        for atom in self.statement.atoms:
            for term in atom.terms:
                self.require_known(term, False)

    def check_conditions(self):
        for condition in self.statement.conditions:
            if condition.kind == MATCH:
                for term in condition.atom.terms:
                    if term.kind == BOUND_NAME:
                        self.known.add(term.name)
            elif condition.kind == ABSENT:
                for term in condition.atom.terms:
                    self.require_known(term, True)
            elif condition.kind == COMPARE:
                self.require_known(condition.left, False)
                self.require_known(condition.right, False)
            else:
                for item in condition.expr:
                    self.require_known(item.operand, False)
                self.known.add(condition.left.name)

    def check(self, command):
        if command in ("forget", "restore"):
            return
        if command != "rule":
            self.check_atoms()
        self.check_conditions()
        if command == "rule":
            self.check_atoms()
        for term in self.statement.groups:
            self.require_known(term, False)


# ---------------------------------------------------------------- facts and what follows


def fit(atom, row, binding):
    """The binding with the variables that make the atom equal to the row, or an empty list
    if that is not possible. (A binding without variables is a list with one unused place.)"""
    result = binding[:] if binding else [UNBOUND]
    for term, value in zip(atom.terms, row):
        if term.kind == CONSTANT:
            if term.value != value:
                return []
        elif term.kind == BOUND_NAME:
            if result[term.slot] == UNBOUND:
                result[term.slot] = value
            elif result[term.slot] != value:
                return []
    return result


class Table:
    """The facts of one relation with their heights, and indexes on some of their terms."""

    def __init__(self):
        self.heights = {}
        self.indexes = {}

    def add(self, row, height):
        self.heights[row] = height
        for positions, index in self.indexes.items():
            key = tuple([row[p] for p in positions])
            index.setdefault(key, []).append(row)

    def find(self, positions, key):
        """All rows that have the values of the key at these positions."""
        if positions not in self.indexes:
            index = {}
            for row in self.heights:
                index.setdefault(tuple([row[p] for p in positions]), []).append(row)
            self.indexes[positions] = index
        return self.indexes[positions].get(key, [])


class Facts:
    """All facts by relation. Given facts have the height 0, derived ones a greater one."""

    def __init__(self):
        self.tables = {}
        self.derived = 0

    def add(self, relation, row, height):
        if relation not in self.tables:
            self.tables[relation] = Table()
        self.tables[relation].add(row, height)
        if height > 0:
            self.derived += 1

    def has(self, relation, row):
        return relation in self.tables and row in self.tables[relation].heights

    def height(self, relation, row):
        return self.tables[relation].heights[row]

    def rows(self, relation):
        """All facts of the relation in order."""
        if relation not in self.tables:
            return []
        return sorted(self.tables[relation].heights)

    def fitting_rows(self, atom, binding, below):
        """The facts with a height less than below that agree with the values known so far.
        A variable that is not known and stands twice in the atom is not looked at."""
        if atom.relation not in self.tables:
            return []
        table = self.tables[atom.relation]
        positions = []
        key = []
        for position, term in enumerate(atom.terms):
            if term.kind != ANYTHING:
                value = term.value_in(binding)
                if value != UNBOUND:
                    positions.append(position)
                    key.append(value)
        rows = table.find(tuple(positions), tuple(key))
        if below == ANY_HEIGHT:
            return rows
        return [row for row in rows if table.heights[row] < below]

    def extend(self, atom, binding, below):
        """All bindings that add values to this one so that the atom fits a fact."""
        rows = self.fitting_rows(atom, binding, below)
        adds_values = False
        for term in atom.terms:
            if term.kind == BOUND_NAME and binding[term.slot] == UNBOUND:
                adds_values = True
        if not adds_values:
            return [binding] if rows else []
        extended = []
        for row in rows:
            fitted = fit(atom, row, binding)
            if fitted:
                extended.append(fitted)
        return extended


def solve(conditions, start, facts, complete, below):
    """Yield the bindings with which all conditions hold, some of them perhaps repeatedly.

    ATOMs are looked up in facts, those with "not" in complete, which must already have
    everything about their relations."""
    stack = [(0, start)]
    while stack:
        done, binding = stack.pop()
        if done == len(conditions):
            yield binding
            continue
        condition = conditions[done]
        if condition.kind == MATCH:
            for extended in facts.extend(condition.atom, binding, below):
                stack.append((done + 1, extended))
        elif condition.kind == ABSENT:
            if not complete.extend(condition.atom, binding, ANY_HEIGHT):
                stack.append((done + 1, binding))
        elif condition.kind == COMPARE:
            left = condition.left.value_in(binding)
            right = condition.right.value_in(binding)
            if compare(left, condition.operator, right):
                stack.append((done + 1, binding))
        else:
            value = evaluate(condition.expr, binding)
            slot = condition.left.slot
            if value == UNBOUND:
                continue
            if binding[slot] == UNBOUND:
                binding = binding[:]
                binding[slot] = value
            if binding[slot] == value:
                stack.append((done + 1, binding))


def firings(rule, fresh, facts, complete):
    """Yield the bindings with which the rule holds and uses at least one fresh fact."""
    conditions = rule.conditions
    for i, condition in enumerate(conditions):
        if condition.kind != MATCH or condition.atom.relation not in fresh:
            continue
        others = conditions[:i] + conditions[i + 1:]
        for row in fresh[condition.atom.relation]:
            start = fit(condition.atom, row, rule.blank_binding())
            if start:
                yield from solve(others, start, facts, complete, ANY_HEIGHT)


def saturate(rules, facts, complete):
    """Add everything that follows by the rules to the facts, in rounds; the number of the
    round is the height of a new fact. Return False if there are too many facts."""
    height = 1
    fresh = {}
    while True:
        found = {}
        count = 0
        for rule in rules:
            head = rule.atoms[0]
            if height == 1:
                bindings = solve(rule.conditions, rule.blank_binding(), facts, complete, ANY_HEIGHT)
            else:
                bindings = firings(rule, fresh, facts, complete)
            for binding in bindings:
                row = head.row(binding)
                if facts.has(head.relation, row):
                    continue
                rows = found.setdefault(head.relation, {})
                if row in rows:
                    continue
                rows[row] = True
                count += 1
                if facts.derived + count > MAX_DERIVED:
                    return False
        if count == 0:
            return True
        fresh = {}
        for relation, new_rows in found.items():
            fresh[relation] = list(new_rows)
            for row in new_rows:
                facts.add(relation, row, height)
        height += 1


def in_order(statements):
    """The same rules or nevers in the order of their numbers."""
    return {number: statements[number] for number in sorted(statements)}


def find_layers(relations, rules):
    """The layer of every relation, or an empty dictionary if layers are not possible."""
    layers = {relation: 0 for relation in relations}
    for rule in rules:
        layers[rule.atoms[0].relation] = 1
    changed = True
    while changed:
        changed = False
        for rule in rules:
            head = rule.atoms[0].relation
            for condition in rule.conditions:
                if condition.kind not in (MATCH, ABSENT):
                    continue
                needed = layers[condition.atom.relation] + (condition.kind == ABSENT)
                if needed > layers[head]:
                    if needed > len(layers):
                        return {}
                    layers[head] = needed
                    changed = True
    return layers


# ---------------------------------------------------------------- commands


def format_title(kind, number, statement):
    """The name of a rule or a never, with its label."""
    label = f" ({statement.label})" if statement.label != "" else ""
    return f"{kind} {number}{label}"


def format_sources(sources):
    """What is printed after a fact with these sources."""
    return ", from " + ", ".join(sources) if sources else ""


class Snapshot:
    """What the guarded commands can change, to take back a command that breaks something."""

    def __init__(self, knowledge):
        self.arity = dict(knowledge.arity)
        self.given = {relation: dict(rows) for relation, rows in knowledge.given.items()}
        self.bin = {relation: dict(rows) for relation, rows in knowledge.bin.items()}
        self.rules = dict(knowledge.rules)
        self.nevers = dict(knowledge.nevers)
        self.last_rule = knowledge.last_rule
        self.last_never = knowledge.last_never
        self.dropped = {kind: dict(dropped) for kind, dropped in knowledge.dropped.items()}
        self.model = knowledge.model
        # The rules and nevers that are on; being on is all that can change in one.
        statements = list(knowledge.rules.values()) + list(knowledge.nevers.values())
        self.switches = [(statement, statement.is_on) for statement in statements]

    def restore(self, knowledge):
        knowledge.arity = self.arity
        knowledge.given = self.given
        knowledge.bin = self.bin
        knowledge.rules = self.rules
        knowledge.nevers = self.nevers
        knowledge.last_rule = self.last_rule
        knowledge.last_never = self.last_never
        knowledge.dropped = self.dropped
        knowledge.model = self.model
        for statement, is_on in self.switches:
            statement.is_on = is_on


class Knowledge:
    """Everything that was told, and the commands that work on it."""

    def __init__(self):
        self.output = []
        self.arity = {}
        # For every relation the given facts, each with the list of its sources by name.
        self.given = {}
        # For every relation the removed given facts that can be restored, as in given.
        self.bin = {}
        self.rules = {}
        self.nevers = {}
        self.last_rule = 0
        self.last_never = 0
        # The dropped rules and nevers by their numbers.
        self.dropped = {"rule": {}, "never": {}}
        self.model = None
        # While the guard is on, no command may break a never.
        self.guard = False

    # Helpers

    def active_rules(self):
        """The rules that are on, the only ones that give facts."""
        return [rule for rule in self.rules.values() if rule.is_on]

    def check_relations(self, statement, new_allowed):
        """Check the relations of all ATOMs and return the new ones with their terms."""
        new = {}
        for atom in statement.all_atoms():
            relation = atom.relation
            if relation in self.arity:
                expected = self.arity[relation]
            elif not new_allowed:
                raise CommandError(f"no relation {relation}")
            else:
                expected = new.setdefault(relation, len(atom.terms))
            if expected != len(atom.terms):
                raise CommandError(f"{relation} has {expected} terms")
        return new

    def add_relations(self, new):
        for relation, terms in new.items():
            self.arity[relation] = terms
            self.given[relation] = {}
            self.bin[relation] = {}
        self.model = None

    def given_facts(self, extra, revoked):
        """The given and the extra facts, without those that have only the revoked source;
        "" stands for no source."""
        facts = Facts()
        for relation, rows in self.given.items():
            for row, sources in rows.items():
                if sources != [revoked]:
                    facts.add(relation, row, 0)
        for atom in extra:
            row = atom.row([])
            if not facts.has(atom.relation, row):
                facts.add(atom.relation, row, 0)
        return facts

    def derive(self, extra, revoked):
        """All facts that follow from the given and the extra ones, as in given_facts."""
        facts = self.given_facts(extra, revoked)
        active = self.active_rules()
        layers = find_layers(self.arity, active)
        for layer in range(1, max(layers.values(), default=0) + 1):
            rules = [r for r in active if layers[r.atoms[0].relation] == layer]
            if not saturate(rules, facts, facts):
                raise CommandError("too many facts")
        return facts

    def current_model(self):
        if self.model is None:
            self.model = self.derive([], "")
        return self.model

    def answers(self, statement, facts):
        """The different answers to the CONDs in order, each a tuple of values."""
        start = statement.blank_binding()
        found = set()
        for binding in solve(statement.conditions, start, facts, facts, ANY_HEIGHT):
            found.add(tuple(binding))
        return sorted(found)

    def format_answer(self, names, values):
        return ", ".join([f"{name} = {format_value(value)}" for name, value in zip(names, values)])

    def format_given(self, relation, row):
        """What is printed after a given fact."""
        return ", given" + format_sources(self.given[relation][row])

    def print_answers(self, statement, facts):
        answers = self.answers(statement, facts)
        if not answers:
            self.output.append("no")
        elif not statement.variables:
            self.output.append("yes")
        else:
            for values in answers:
                self.output.append(self.format_answer(statement.variables, values))
            self.output.append(f"{len(answers)} answers")

    # The guard

    def never_answers(self, facts):
        """The answers of every never that is on, by its number."""
        return {number: self.answers(never, facts)
                for number, never in self.nevers.items() if never.is_on}

    def new_breaks(self, before, after):
        """A line for every answer in after that is not in before; both as never_answers."""
        lines = []
        for number, answers in after.items():
            never = self.nevers[number]
            title = format_title("never", number, never)
            old = set(before[number]) if number in before else set()
            for values in answers:
                if values in old:
                    continue
                if never.variables:
                    text = self.format_answer(never.variables, values)
                    lines.append(f"{title} would be broken: {text}")
                else:
                    lines.append(f"{title} would be broken")
        return lines

    def run_guarded(self, command, line):
        """Run a command, and take it back if it breaks something."""
        before = self.never_answers(self.current_model())
        snapshot = Snapshot(self)
        printed = len(self.output)
        # An error of the command itself comes before anything is changed.
        self.run_command(command, line)
        problem = ""
        try:
            lines = self.new_breaks(before, self.never_answers(self.current_model()))
            if lines:
                problem = lines[0]
        except CommandError as error:
            problem = str(error)
        if problem != "":
            snapshot.restore(self)
            self.output = self.output[:printed]
            raise CommandError(problem)

    def set_guard(self, word):
        if word == "off":
            self.guard = False
            self.output.append("guard off")
        elif word == "on":
            answers = self.never_answers(self.current_model())
            broken = len([number for number in answers if answers[number]])
            self.guard = True
            self.output.append(f"guard on, {broken} broken")
        else:
            raise CommandError(f"bad field {word}")

    # Commands with a text

    def fact(self, statement):
        count = 0
        for atom in statement.atoms:
            row = atom.row([])
            rows = self.given[atom.relation]
            if row not in rows:
                count += 1
                rows[row] = []
            rows[row] = sorted(set(rows[row] + statement.sources))
            if row in self.bin[atom.relation]:
                del self.bin[atom.relation][row]
        self.output.append(f"{count} new facts")

    def move_fact(self, relation, row, origin, target):
        """Take a given fact with its sources from the given facts or the bin to the other."""
        target[relation][row] = origin[relation].pop(row)
        self.model = None

    def fitting_facts(self, statement, origin):
        """The different facts that fit one of the ATOMs, as pairs of relation and row."""
        found = {}
        for atom in statement.atoms:
            for row in origin[atom.relation]:
                if fit(atom, row, statement.blank_binding()):
                    found[(atom.relation, row)] = True
        return list(found)

    def move_fitting(self, statement, origin, target):
        """Move all facts that fit one of the ATOMs and return how many these are."""
        fitting = self.fitting_facts(statement, origin)
        for relation, row in fitting:
            self.move_fact(relation, row, origin, target)
        return len(fitting)

    def take_sources(self, facts, sources):
        """Take the sources away from those of the given facts that have them. The facts that
        lose their last source go into the bin, with all that they had."""
        gone = 0
        staying = 0
        for relation, row in facts:
            old = self.given[relation][row]
            left = [source for source in old if source not in sources]
            if len(left) == len(old):
                continue
            if left:
                self.given[relation][row] = left
                staying += 1
            else:
                self.move_fact(relation, row, self.given, self.bin)
                gone += 1
        self.output.append(f"{gone} facts gone")
        if staying > 0:
            self.output.append(f"{staying} facts stay")

    def forget(self, statement):
        if statement.sources:
            for source in statement.sources:
                self.check_source(source)
            self.take_sources(self.fitting_facts(statement, self.given), statement.sources)
            return
        count = self.move_fitting(statement, self.given, self.bin)
        self.output.append(f"{count} facts gone")

    def restore(self, statement):
        count = self.move_fitting(statement, self.bin, self.given)
        self.output.append(f"{count} facts back")

    def add_rule(self, statement):
        self.last_rule += 1
        self.rules[self.last_rule] = statement
        self.output.append(f"rule {self.last_rule}")

    def check_layers(self, statement, new):
        relations = list(self.arity) + list(new)
        if not find_layers(relations, list(self.rules.values()) + [statement]):
            raise CommandError(f"{statement.atoms[0].relation} depends on its own negation")

    def add_never(self, statement):
        self.last_never += 1
        self.nevers[self.last_never] = statement
        self.output.append(f"never {self.last_never}")

    def suppose(self, statement):
        supposed = self.derive(statement.atoms, "")
        # Made before the answers are printed, as there can still be an error.
        lines = []
        if self.guard:
            before = self.never_answers(self.current_model())
            lines = self.new_breaks(before, self.never_answers(supposed))
        self.print_answers(statement, supposed)
        self.output += lines

    def count(self, statement):
        slots = [term.slot for term in statement.groups]
        names = [term.name for term in statement.groups]
        groups = {}
        for values in self.answers(statement, self.current_model()):
            key = tuple([values[slot] for slot in slots])
            groups[key] = groups.get(key, 0) + 1
        for key in sorted(groups):
            self.output.append(f"{self.format_answer(names, key)}: {groups[key]}")
        self.output.append(f"{len(groups)} groups")

    def why(self, statement):
        atom = statement.atoms[0]
        model = self.current_model()
        if not model.has(atom.relation, atom.row([])):
            self.output.append("no")
            return
        facts = self.given_facts([], "")
        saturate(self.active_rules(), facts, model)
        self.print_proof(atom, facts)

    def print_proof(self, goal, facts):
        shown = set()
        # Lines still to be printed, the next one last: depth, text, or else a fact.
        waiting = [(0, "", goal)]
        while waiting:
            depth, text, atom = waiting.pop()
            indent = "  " * depth
            if text != "":
                self.output.append(indent + text)
                continue
            text = atom.format([])
            if facts.height(atom.relation, atom.row([])) == 0:
                given = self.format_given(atom.relation, atom.row([]))
                self.output.append(f"{indent}{text}{given}")
            elif text in shown:
                self.output.append(f"{indent}{text}, see above")
            else:
                shown.add(text)
                number, binding = self.best_way(atom, facts)
                rule = self.rules[number]
                self.output.append(f"{indent}{text}, by {format_title('rule', number, rule)}")
                height = facts.height(atom.relation, atom.row([]))
                for condition in reversed(rule.conditions):
                    if condition.kind == MATCH:
                        row = min(facts.fitting_rows(condition.atom, binding, height))
                        waiting.append((depth + 1, "", fact_atom(condition.atom.relation, row)))
                    else:
                        waiting.append((depth + 1, condition.format(binding), atom))

    def best_way(self, atom, facts):
        """The number of the rule and the values with which a proof gives the fact."""
        row = atom.row([])
        height = facts.height(atom.relation, row)
        for number, rule in self.rules.items():
            if not rule.is_on or rule.atoms[0].relation != atom.relation:
                continue
            start = fit(rule.atoms[0], row, rule.blank_binding())
            if start:
                ways = list(solve(rule.conditions, start, facts, facts, height))
                if ways:
                    return number, min(ways)
        raise AssertionError("a derived fact has a rule")

    def run_text(self, command, line, start):
        statement = Parser(tokenize(line, start)).statement(command)
        adds = command in ("fact", "rule", "never")
        new = self.check_relations(statement, adds)
        scope = Scope(statement)
        scope.assign_slots()
        scope.check(command)
        if command == "rule":
            self.check_layers(statement, new)
        if adds:
            self.add_relations(new)
        if command == "fact":
            self.fact(statement)
        elif command == "forget":
            self.forget(statement)
        elif command == "restore":
            self.restore(statement)
        elif command == "rule":
            self.add_rule(statement)
        elif command == "never":
            self.add_never(statement)
        elif command == "ask":
            self.print_answers(statement, self.current_model())
        elif command == "suppose":
            self.suppose(statement)
        elif command == "count":
            self.count(statement)
        else:
            self.why(statement)

    # The report of audit

    def count_lost(self, source, model):
        """The number of derived facts of the model that would be gone without the facts
        that have only this source."""
        remaining = self.derive([], source)
        count = 0
        for relation, table in model.tables.items():
            for row, height in table.heights.items():
                if height > 0 and not remaining.has(relation, row):
                    count += 1
        return count

    def audit_sources(self, model):
        given = self.count_sources(self.given)
        binned = self.count_sources(self.bin)
        total = sum([len(rows) for rows in self.given.values()])
        lines = []
        for source in sorted(set(list(given) + list(binned))):
            alone = self.count_alone(source)
            share = format_value(number_value(alone, total)) if total else "0"
            lines.append(f"{source}: {given.get(source, 0)} given, {alone} alone, "
                         f"{binned.get(source, 0)} in the bin, "
                         f"{self.count_lost(source, model)} would go, share {share}")
        return lines

    def derived_by(self, rule, model):
        """The derived facts of the model that the rule gives, each as relation and row."""
        head = rule.atoms[0]
        found = {}
        for binding in solve(rule.conditions, rule.blank_binding(), model, model, ANY_HEIGHT):
            row = head.row(binding)
            if model.height(head.relation, row) > 0:
                found[(head.relation, row)] = True
        return list(found)

    def audit_rules(self, model):
        given_by = {}
        # For every derived fact the number of rules that give it.
        givers = {}
        for number, rule in self.rules.items():
            if rule.is_on:
                given_by[number] = self.derived_by(rule, model)
                for fact in given_by[number]:
                    givers[fact] = givers.get(fact, 0) + 1
        lines = []
        for number, rule in self.rules.items():
            title = format_title("rule", number, rule)
            if not rule.is_on:
                lines.append(f"{title}: off")
                continue
            facts = given_by[number]
            only = len([fact for fact in facts if givers[fact] == 1])
            lines.append(f"{title}: {len(facts)} facts, {only} only by it")
        return lines

    def audit_nevers(self, model):
        lines = []
        for number, never in self.nevers.items():
            title = format_title("never", number, never)
            if never.is_on:
                lines.append(f"{title}: {len(self.answers(never, model))} answers")
            else:
                lines.append(f"{title}: off")
        return lines

    def audit_dropped(self):
        names = []
        for kind in ("rule", "never"):
            for number, statement in in_order(self.dropped[kind]).items():
                names.append(format_title(kind, number, statement))
        return ["dropped: " + ", ".join(names)] if names else []

    def audit(self):
        model = self.current_model()
        # All lines are made before the first is printed, as there can still be an error.
        lines = self.audit_sources(model)
        lines += self.audit_rules(model)
        lines += self.audit_nevers(model)
        lines += self.audit_dropped()
        self.output += lines if lines else ["nothing to report"]

    # Commands with fields

    def statements_of(self, kind, number):
        """The rules or the nevers, whichever has the kind; the number must be there."""
        statements = self.rules if kind == "rule" else self.nevers
        if number not in statements:
            raise CommandError(f"no {kind} {number}")
        return statements

    def with_label(self, label):
        """The rules and then the nevers with this label, as pairs of kind and number."""
        found = [("rule", number) for number, rule in self.rules.items() if rule.label == label]
        found += [("never", number) for number, never in self.nevers.items()
                  if never.label == label]
        return found

    def chosen(self, fields):
        """What the fields "rule N", "never N" or LABEL stand for, as in with_label."""
        if len(fields) == 2:
            check_number_fields(fields[0], fields[1])
            number = int(fields[1])
            self.statements_of(fields[0], number)
            return [(fields[0], number)]
        check_label_field(fields[0])
        found = self.with_label(fields[0])
        if not found:
            raise CommandError(f"no label {fields[0]}")
        return found

    def set_label(self, kind, number, label):
        """Give a label to a rule or a never, or take it away if it is ""."""
        self.statements_of(kind, number)[number].label = label

    def print_labels(self):
        statements = list(self.rules.values()) + list(self.nevers.values())
        labels = {statement.label for statement in statements if statement.label != ""}
        for label in sorted(labels):
            names = [f"{kind} {number}" for kind, number in self.with_label(label)]
            self.output.append(f"{label}: " + ", ".join(names))
        if not labels:
            self.output.append("no labels")

    def drop(self, chosen):
        for kind, number in chosen:
            self.dropped[kind][number] = self.statements_of(kind, number).pop(number)
        self.model = None

    def undrop(self, kind, number):
        statements = self.rules if kind == "rule" else self.nevers
        if number in statements:
            raise CommandError(f"{kind} {number} is there")
        dropped = self.dropped[kind]
        if number not in dropped:
            raise CommandError(f"no {kind} {number}")
        if kind == "rule":
            self.check_layers(dropped[number], {})
        statements[number] = dropped.pop(number)
        if kind == "rule":
            self.rules = in_order(statements)
        else:
            self.nevers = in_order(statements)
        self.model = None
        self.output.append(f"{kind} {number} is back")

    def switch(self, chosen, is_on):
        count = 0
        for kind, number in chosen:
            statement = self.statements_of(kind, number)[number]
            if statement.is_on != is_on:
                statement.is_on = is_on
                count += 1
        self.model = None
        self.output.append(f"{count} switched {'on' if is_on else 'off'}")

    def print_facts(self, relation):
        if relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        model = self.current_model()
        rows = model.rows(relation)
        for row in rows:
            text = fact_atom(relation, row).format([])
            given = self.format_given(relation, row) if model.height(relation, row) == 0 else ""
            self.output.append(text + given)
        self.output.append(f"{len(rows)} facts")

    def stands_in(self, statement, relation):
        """Tell if an ATOM of the statement has the relation; "" stands for any one."""
        return relation == "" or any([atom.relation == relation for atom in statement.all_atoms()])

    def title_with_state(self, kind, number, statement):
        title = format_title(kind, number, statement)
        return title if statement.is_on else f"{title}, off"

    def print_rules(self, relation):
        """Print the rules and nevers with the relation, or all of them if it is ""."""
        if relation != "" and relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        count = 0
        for number, rule in self.rules.items():
            if self.stands_in(rule, relation):
                title = self.title_with_state("rule", number, rule)
                head = rule.atoms[0].format([])
                self.output.append(f"{title}: {head} if {rule.format_conditions()}")
                count += 1
        for number, never in self.nevers.items():
            if self.stands_in(never, relation):
                title = self.title_with_state("never", number, never)
                self.output.append(f"{title}: {never.format_conditions()}")
                count += 1
        if count == 0:
            self.output.append("no rules")

    def check(self):
        model = self.current_model()
        for number, never in self.nevers.items():
            title = format_title("never", number, never)
            if not never.is_on:
                self.output.append(f"{title}: off")
                continue
            answers = self.answers(never, model)
            if not answers:
                self.output.append(f"{title}: holds")
            elif not never.variables:
                self.output.append(f"{title}: broken")
            else:
                for values in answers:
                    text = self.format_answer(never.variables, values)
                    self.output.append(f"{title}: {text}")
        if not self.nevers:
            self.output.append("nothing to check")

    def print_relations(self):
        model = self.current_model()
        layers = find_layers(self.arity, self.active_rules())
        for relation in sorted(self.arity):
            given = len(self.given[relation])
            derived = len(model.rows(relation)) - given
            self.output.append(f"{relation}/{self.arity[relation]}: {given} given, "
                               f"{derived} derived, layer {layers[relation]}")
        if not self.arity:
            self.output.append("no relations")

    def print_bin(self):
        count = 0
        for relation in sorted(self.bin):
            rows = self.bin[relation]
            for row in sorted(rows):
                text = fact_atom(relation, row).format([])
                self.output.append(text + format_sources(rows[row]))
                count += 1
        self.output.append(f"{count} facts" if count else "nothing in the bin")

    def empty_bin(self):
        count = 0
        for rows in self.bin.values():
            count += len(rows)
            rows.clear()
        self.output.append(f"{count} facts lost")

    def rows_from(self, relation, source):
        """The given facts of the relation with this source in order."""
        rows = self.given[relation]
        return sorted([row for row in rows if source in rows[row]])

    def count_sources(self, origin):
        """The number of facts for every source, in the given facts or in the bin."""
        counts = {}
        for rows in origin.values():
            for sources in rows.values():
                for source in sources:
                    counts[source] = counts.get(source, 0) + 1
        return counts

    def count_alone(self, source):
        """The number of given facts that have only this source."""
        count = 0
        for rows in self.given.values():
            for sources in rows.values():
                if sources == [source]:
                    count += 1
        return count

    def check_source(self, source):
        if source not in self.count_sources(self.given):
            raise CommandError(f"no source {source}")

    def print_source(self, source):
        self.check_source(source)
        count = 0
        for relation in sorted(self.given):
            for row in self.rows_from(relation, source):
                text = fact_atom(relation, row).format([])
                others = [other for other in self.given[relation][row] if other != source]
                if others:
                    text += ", also from " + ", ".join(others)
                self.output.append(text)
                count += 1
        self.output.append(f"{count} facts")

    def print_sources(self):
        counts = self.count_sources(self.given)
        for source in sorted(counts):
            self.output.append(f"{source}: {counts[source]} facts, "
                               f"{self.count_alone(source)} alone")
        if not counts:
            self.output.append("no sources")

    def revoke(self, source):
        self.check_source(source)
        facts = [(relation, row) for relation, rows in self.given.items() for row in rows]
        self.take_sources(facts, [source])

    def run_fields(self, command, fields):
        if command == "drop":
            chosen = self.chosen(fields)
            self.drop(chosen)
            if len(fields) == 1:
                self.output.append(f"{len(chosen)} dropped")
        elif command in ("off", "on"):
            self.switch(self.chosen(fields), command == "on")
        elif command == "undrop":
            check_number_fields(fields[0], fields[1])
            self.undrop(fields[0], int(fields[1]))
        elif command == "label":
            check_number_fields(fields[0], fields[1])
            label = "" if fields[2] == "-" else fields[2]
            if label != "":
                check_label_field(label)
            self.set_label(fields[0], int(fields[1]), label)
        elif command == "labels":
            self.print_labels()
        elif command == "facts":
            check_name_field(fields[0])
            self.print_facts(fields[0])
        elif command == "source":
            check_name_field(fields[0])
            self.print_source(fields[0])
        elif command == "sources":
            self.print_sources()
        elif command == "revoke":
            check_name_field(fields[0])
            self.revoke(fields[0])
        elif command == "rules":
            if fields:
                check_name_field(fields[0])
                self.print_rules(fields[0])
            else:
                self.print_rules("")
        elif command == "check":
            self.check()
        elif command == "audit":
            self.audit()
        elif command == "bin":
            self.print_bin()
        elif command == "empty":
            self.empty_bin()
        elif command == "guard":
            self.set_guard(fields[0])
        else:
            self.print_relations()

    def run_line(self, line):
        command = line.split()[0]
        if self.guard and command in GUARDED_COMMANDS:
            self.run_guarded(command, line)
        else:
            self.run_command(command, line)

    def run_command(self, command, line):
        words = line.split()
        if command in TEXT_COMMANDS:
            if len(words) == 1:
                raise CommandError("wrong number of fields")
            self.run_text(command, line, line.index(command) + len(command))
        elif command in FIELD_COUNTS:
            fewest, most = FIELD_COUNTS[command]
            if not fewest <= len(words) - 1 <= most:
                raise CommandError("wrong number of fields")
            self.run_fields(command, words[1:])
        else:
            raise CommandError(f"unknown command {command}")


TEXT_COMMANDS = ("fact", "forget", "restore", "rule", "never", "ask", "suppose", "count", "why")
# The commands that the guard looks at before they are done.
GUARDED_COMMANDS = ("fact", "forget", "restore", "revoke", "rule", "never", "drop", "undrop",
                    "off", "on")
# The fewest and the most fields of the other commands.
FIELD_COUNTS = {"drop": (1, 2), "off": (1, 2), "on": (1, 2), "facts": (1, 1), "rules": (0, 1),
                "check": (0, 0), "relations": (0, 0), "source": (1, 1), "sources": (0, 0),
                "revoke": (1, 1), "undrop": (2, 2), "bin": (0, 0), "empty": (0, 0),
                "audit": (0, 0), "label": (3, 3), "labels": (0, 0), "guard": (1, 1)}


def main():
    knowledge = Knowledge()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        try:
            knowledge.run_line(line)
        except CommandError as error:
            knowledge.output.append(f"line {number}: {error}")
    for text in knowledge.output:
        print(text)


main()
