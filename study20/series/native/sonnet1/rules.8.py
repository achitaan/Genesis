"""Keep facts and rules, and answer questions about everything that follows from them."""

import sys
from fractions import Fraction

MAX_DERIVED = 2000
MAX_NUMBER = 999999
KEYWORDS = ("if", "not", "is", "mod", "then", "by", "div")
COMPARISONS = ("=", "!=", "<", "<=", ">", ">=")
RANKS = {"+": 1, "-": 1, "*": 2, "/": 2, "mod": 2, "div": 2}
LEAF_RANK = 3

# Kinds of tokens; keywords, signs and _ are symbols.
NAME, VARIABLE, NUMBER, SYMBOL, END = "name", "variable", "number", "symbol", "end"
# Kinds of terms.
CONSTANT, BOUND_NAME, ANYTHING = "constant", "variable", "anything"
# Kinds of conditions.
MATCH, ABSENT, COMPARE, ASSIGN = "match", "absent", "compare", "assign"

# A value is (0, NUMBER, "") or (1, 0, NAME), so that values sort in the order of the task.
# The NUMBER is an exact fraction.
UNBOUND = (-1, Fraction(0), "")
# More than the height of any fact.
ANY_HEIGHT = 10 ** 9


class CommandError(Exception):
    """An error message for the line of the current command."""


def number_value(number):
    return (0, number, "")


def name_value(name):
    return (1, Fraction(0), name)


def format_value(value):
    return value[2] if value[0] == 1 else str(value[1])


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

    def format(self, binding):
        if self.kind == CONSTANT:
            return format_value(self.value)
        if self.kind == BOUND_NAME and binding and binding[self.slot] != UNBOUND:
            return format_value(binding[self.slot])
        return self.name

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
    The sources are the NAMEs behind "from" of a fact or a forget, as they stand there."""

    def __init__(self, atoms, conditions, groups, sources):
        self.sources = sources
        # A rule or never that is switched off does nothing.
        self.off = False
        # The label of a rule or never, or empty without one.
        self.label = ""
        self.atoms = atoms
        self.conditions = conditions
        self.groups = groups
        self.variables = []

    def all_atoms(self):
        return self.atoms + [c.atom for c in self.conditions if c.kind in (MATCH, ABSENT)]

    def blank_binding(self):
        return [UNBOUND] * len(self.variables)

    def state_mark(self):
        """What the command rules prints behind the number."""
        return ", off" if self.off else ""

    def title(self, number):
        """The number of a rule or never, with its label behind it."""
        return f"{number} ({self.label})" if self.label else str(number)

    def format_conditions(self):
        return ", ".join([condition.format([]) for condition in self.conditions])


def format_expr(expr, binding):
    """Write an expression with only the parentheses that it needs."""
    stack = []
    for item in expr:
        if item.operator == "":
            text = item.operand.format(binding)
            # A fraction next to an operator needs parentheses.
            if len(expr) > 1 and "/" in text:
                text = f"({text})"
            stack.append((text, LEAF_RANK))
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


def evaluate(expr, binding):
    """The value of an expression, or UNBOUND if a step of it is not possible."""
    stack = []
    for item in expr:
        if item.operator == "":
            stack.append(item.operand.value_in(binding))
            continue
        right = stack.pop()
        left = stack.pop()
        if left[0] != 0 or right[0] != 0:
            return UNBOUND
        a = left[1]
        b = right[1]
        if item.operator in ("/", "div", "mod") and b == 0:
            return UNBOUND
        if item.operator == "+":
            result = a + b
        elif item.operator == "-":
            result = a - b
        elif item.operator == "*":
            result = a * b
        elif item.operator == "/":
            result = a / b
        elif item.operator == "div":
            result = Fraction(a // b)
        else:
            result = a % b
        if abs(result) > MAX_NUMBER or result.denominator > MAX_NUMBER:
            return UNBOUND
        stack.append(number_value(result))
    # The value of an EXPR is a number, also if it is a single VARIABLE.
    return stack[0] if stack[0][0] == 0 else UNBOUND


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

    def number(self):
        """A whole number, perhaps with a - before it."""
        sign = -1 if self.accept("-") else 1
        token = self.expect_kind(NUMBER)
        return Term(CONSTANT, number_value(Fraction(sign * int(token.text))), "")

    def fraction(self):
        """A number as a TERM, which can have a second NUMBER behind a /."""
        term = self.number()
        if self.accept("/"):
            token = self.expect_kind(NUMBER)
            divisor = int(token.text)
            if divisor == 0:
                raise CommandError(f"column {token.column}: division by zero")
            term = Term(CONSTANT, number_value(term.value[1] / divisor), "")
        return term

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

    def statement(self, command):
        atoms = []
        conditions = []
        groups = []
        sources = []
        if command in ("fact", "forget", "restore"):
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
        if command in ("fact", "forget") and self.peek().kind == NAME and self.peek().text == "from":
            self.advance()
            sources.append(self.expect_kind(NAME).text)
            while self.accept(","):
                sources.append(self.expect_kind(NAME).text)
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


def fact_atom(relation, row):
    """The ATOM of a fact."""
    return Atom(relation, [Term(CONSTANT, value, "") for value in row])


def sorted_facts(store):
    """The facts of a store, by the name of the relation and then by their terms."""
    return [(relation, row) for relation in sorted(store) for row in sorted(store[relation])]


def from_mark(sources):
    """What is printed behind a fact with these sources."""
    return ", from " + ", ".join(sources) if sources else ""


def name_field(field):
    if not all([is_word_char(char) for char in field]) or not is_name(field):
        raise CommandError(f"bad field {field}")
    return field


def label_field(field):
    if field in ("rule", "never"):
        raise CommandError(f"bad field {field}")
    return name_field(field)


def numbered_fields(fields):
    """Read the fields "rule N" or "never N"."""
    if fields[0] not in ("rule", "never"):
        raise CommandError(f"bad field {fields[0]}")
    if not fields[1].isdigit() or not 1 <= int(fields[1]) <= 9999:
        raise CommandError(f"bad field {fields[1]}")
    return fields[0], int(fields[1])


def mentions(statement, relation):
    """Whether an ATOM of the relation is in a rule or never; true for an empty name."""
    return relation == "" or any(atom.relation == relation for atom in statement.all_atoms())


def copy_store(store):
    """A copy of the facts of every relation, with their sources."""
    return {relation: {row: sources for row, sources in rows.items()}
            for relation, rows in store.items()}


def copy_numbered(statements):
    return {number: statement for number, statement in statements.items()}


class Snapshot:
    """What a command that the guard watches can change, as it was before."""

    def __init__(self, knowledge):
        self.arity = {relation: terms for relation, terms in knowledge.arity.items()}
        self.given = copy_store(knowledge.given)
        self.binned = copy_store(knowledge.binned)
        self.rules = copy_numbered(knowledge.rules)
        self.nevers = copy_numbered(knowledge.nevers)
        self.dropped_rules = copy_numbered(knowledge.dropped_rules)
        self.dropped_nevers = copy_numbered(knowledge.dropped_nevers)
        # The number of a refused rule or never goes to the next one.
        self.last_rule = knowledge.last_rule
        self.last_never = knowledge.last_never
        statements = list(self.rules.values()) + list(self.nevers.values())
        statements.extend(self.dropped_rules.values())
        statements.extend(self.dropped_nevers.values())
        self.switches = [(statement, statement.off) for statement in statements]
        self.printed = len(knowledge.output)


class Knowledge:
    """Everything that was told, and the commands that work on it."""

    def __init__(self):
        self.output = []
        self.arity = {}
        # The given facts of every relation, each with the tuple of its sources by name.
        self.given = {}
        # Removed facts, kept in the same way as the given ones.
        self.binned = {}
        self.rules = {}
        self.nevers = {}
        self.dropped_rules = {}
        self.dropped_nevers = {}
        self.last_rule = 0
        self.last_never = 0
        self.model = None
        self.guarding = False

    # Helpers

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
            self.binned[relation] = {}
        self.model = None

    def given_mark(self, relation, row):
        """What is printed behind a given fact."""
        return ", given" + from_mark(self.given[relation][row])

    def facts_from(self, source):
        """The given facts with this source, by relation and then by their terms."""
        found = [(relation, row) for relation, row in sorted_facts(self.given)
                 if source in self.given[relation][row]]
        if not found:
            raise CommandError(f"no source {source}")
        return found

    def given_facts(self, extra, revoked=""):
        """The given facts and the extra ones, as they are without the facts that only
        have the revoked source."""
        facts = Facts()
        for relation, rows in self.given.items():
            for row, sources in rows.items():
                if sources != (revoked,):
                    facts.add(relation, row, 0)
        for atom in extra:
            row = atom.row([])
            if not facts.has(atom.relation, row):
                facts.add(atom.relation, row, 0)
        return facts

    def active_rules(self):
        """The rules that are on, by number."""
        return {number: rule for number, rule in self.rules.items() if not rule.off}

    def derive(self, extra, revoked=""):
        """All facts that follow from the given and the extra ones."""
        facts = self.given_facts(extra, revoked)
        active = list(self.active_rules().values())
        layers = find_layers(self.arity, active)
        for layer in range(1, max(layers.values(), default=0) + 1):
            rules = [r for r in active if layers[r.atoms[0].relation] == layer]
            if not saturate(rules, facts, facts):
                raise CommandError("too many facts")
        return facts

    def current_model(self):
        if self.model is None:
            self.model = self.derive([])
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

    # Commands with a text

    def fact(self, statement):
        count = 0
        for atom in statement.atoms:
            row = atom.row([])
            rows = self.given[atom.relation]
            if row not in rows:
                count += 1
                rows[row] = ()
            rows[row] = tuple(sorted(set(rows[row]) | set(statement.sources)))
            if row in self.binned[atom.relation]:
                del self.binned[atom.relation][row]
        self.output.append(f"{count} new facts")

    def move_fitting(self, statement, source, target):
        """Move the facts that fit one of the ATOMs from one store to the other,
        and return how many there were."""
        count = 0
        for atom in statement.atoms:
            rows = source[atom.relation]
            fitting = [row for row in rows if fit(atom, row, statement.blank_binding())]
            for row in fitting:
                target[atom.relation][row] = rows[row]
                del rows[row]
            count += len(fitting)
        self.model = None
        return count

    def take_sources(self, facts, sources):
        """Take the sources away from the given facts. Those that have none left go into
        the bin, with all that they had. Print how many are gone and how many stay."""
        gone = 0
        stay = 0
        for relation, row in facts:
            before = self.given[relation][row]
            left = tuple([name for name in before if name not in sources])
            if left:
                self.given[relation][row] = left
                stay += 1
            else:
                self.binned[relation][row] = before
                del self.given[relation][row]
                gone += 1
        self.model = None
        self.output.append(f"{gone} facts gone")
        if stay:
            self.output.append(f"{stay} facts stay")

    def forget(self, statement):
        if statement.sources:
            self.forget_from(statement)
        else:
            count = self.move_fitting(statement, self.given, self.binned)
            self.output.append(f"{count} facts gone")

    def forget_from(self, statement):
        for source in statement.sources:
            self.facts_from(source)
        concerned = []
        for relation, row in sorted_facts(self.given):
            if not any(name in statement.sources for name in self.given[relation][row]):
                continue
            if any(atom.relation == relation and fit(atom, row, statement.blank_binding())
                   for atom in statement.atoms):
                concerned.append((relation, row))
        self.take_sources(concerned, statement.sources)

    def restore(self, statement):
        count = self.move_fitting(statement, self.binned, self.given)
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
        facts = self.given_facts([])
        saturate(list(self.active_rules().values()), facts, model)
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
                mark = self.given_mark(atom.relation, atom.row([]))
                self.output.append(f"{indent}{text}{mark}")
            elif text in shown:
                self.output.append(f"{indent}{text}, see above")
            else:
                shown.add(text)
                number, binding = self.best_way(atom, facts)
                self.output.append(f"{indent}{text}, by rule {self.rules[number].title(number)}")
                height = facts.height(atom.relation, atom.row([]))
                for condition in reversed(self.rules[number].conditions):
                    if condition.kind == MATCH:
                        row = min(facts.fitting_rows(condition.atom, binding, height))
                        waiting.append((depth + 1, "", fact_atom(condition.atom.relation, row)))
                    else:
                        waiting.append((depth + 1, condition.format(binding), atom))

    def best_way(self, atom, facts):
        """The number of the rule and the values with which a proof gives the fact."""
        row = atom.row([])
        height = facts.height(atom.relation, row)
        for number, rule in self.active_rules().items():
            if rule.atoms[0].relation != atom.relation:
                continue
            start = fit(rule.atoms[0], row, rule.blank_binding())
            if start:
                ways = list(solve(rule.conditions, start, facts, facts, height))
                if ways:
                    return number, min(ways)
        raise AssertionError("a derived fact has a rule")

    # The guard

    def answers_of_nevers(self, model):
        """The answers of every never that is on, by number."""
        return {number: self.answers(never, model)
                for number, never in self.nevers.items() if not never.off}

    def new_breaks(self, before, model):
        """A line for every answer of a never that is on that it did not have before."""
        lines = []
        for number, answers in self.answers_of_nevers(model).items():
            never = self.nevers[number]
            old = set(before.get(number, []))
            for values in answers:
                if values in old:
                    continue
                line = f"never {never.title(number)} would be broken"
                if never.variables:
                    line += ": " + self.format_answer(never.variables, values)
                lines.append(line)
        return lines

    def roll_back(self, saved):
        self.arity = saved.arity
        self.given = saved.given
        self.binned = saved.binned
        self.rules = saved.rules
        self.nevers = saved.nevers
        self.dropped_rules = saved.dropped_rules
        self.dropped_nevers = saved.dropped_nevers
        self.last_rule = saved.last_rule
        self.last_never = saved.last_never
        for statement, off in saved.switches:
            statement.off = off
        self.output = self.output[:saved.printed]
        self.model = None

    def run_guarded(self, line):
        """Run a command, and take it back if it breaks something."""
        before = self.answers_of_nevers(self.current_model())
        saved = Snapshot(self)
        self.perform(line)
        try:
            breaks = self.new_breaks(before, self.current_model())
        except CommandError:
            self.roll_back(saved)
            raise
        if breaks:
            self.roll_back(saved)
            raise CommandError(breaks[0])

    def set_guard(self, word):
        if word == "on":
            broken = [answers for answers in self.answers_of_nevers(self.current_model()).values()
                      if answers]
            self.guarding = True
            self.output.append(f"guard on, {len(broken)} broken")
        elif word == "off":
            self.guarding = False
            self.output.append("guard off")
        else:
            raise CommandError(f"bad field {word}")

    def suppose(self, statement):
        if not self.guarding:
            self.print_answers(statement, self.derive(statement.atoms))
            return
        before = self.answers_of_nevers(self.current_model())
        model = self.derive(statement.atoms)
        breaks = self.new_breaks(before, model)
        self.print_answers(statement, model)
        self.output.extend(breaks)

    # The report of audit

    def audit(self):
        model = self.current_model()
        lines = (self.audit_sources(model) + self.audit_rules(model)
                 + self.audit_nevers(model) + self.audit_dropped())
        if not lines:
            lines = ["nothing to report"]
        self.output.extend(lines)

    def audit_sources(self, model):
        given = [self.given[relation][row] for relation, row in sorted_facts(self.given)]
        binned = [self.binned[relation][row] for relation, row in sorted_facts(self.binned)]
        names = set()
        for sources in given + binned:
            names.update(sources)
        lines = []
        for name in sorted(names):
            count = len([sources for sources in given if name in sources])
            alone = len([sources for sources in given if sources == (name,)])
            in_bin = len([sources for sources in binned if name in sources])
            lost = self.lost_without(name, model) if alone else 0
            share = Fraction(alone, len(given)) if given else Fraction(0)
            lines.append(f"{name}: {count} given, {alone} alone, {in_bin} in the bin, "
                         f"{lost} would go, share {format_value(number_value(share))}")
        return lines

    def lost_without(self, source, model):
        """How many of the derived facts would not be facts after revoking the source."""
        rest = self.derive([], source)
        count = 0
        for relation in self.arity:
            for row in model.rows(relation):
                if model.height(relation, row) > 0 and not rest.has(relation, row):
                    count += 1
        return count

    def audit_rules(self, model):
        # The derived facts that every rule that is on gives.
        gives = {}
        givers = {}
        for number, rule in self.active_rules().items():
            head = rule.atoms[0]
            facts = set()
            for binding in solve(rule.conditions, rule.blank_binding(), model, model,
                                 ANY_HEIGHT):
                row = head.row(binding)
                if model.height(head.relation, row) > 0:
                    facts.add((head.relation, row))
            gives[number] = facts
            for fact in facts:
                givers[fact] = givers.get(fact, 0) + 1
        lines = []
        for number, rule in self.rules.items():
            title = rule.title(number)
            if rule.off:
                lines.append(f"rule {title}: off")
            else:
                only = len([fact for fact in gives[number] if givers[fact] == 1])
                lines.append(f"rule {title}: {len(gives[number])} facts, {only} only by it")
        return lines

    def audit_nevers(self, model):
        lines = []
        for number, never in self.nevers.items():
            title = never.title(number)
            if never.off:
                lines.append(f"never {title}: off")
            else:
                lines.append(f"never {title}: {len(self.answers(never, model))} answers")
        return lines

    def audit_dropped(self):
        dropped = [f"rule {self.dropped_rules[number].title(number)}"
                   for number in sorted(self.dropped_rules)]
        dropped.extend([f"never {self.dropped_nevers[number].title(number)}"
                        for number in sorted(self.dropped_nevers)])
        return ["dropped: " + ", ".join(dropped)] if dropped else []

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

    # Commands with fields

    def numbered(self, kind, number):
        """The rules or the nevers, of which the number has to be one."""
        statements = self.rules if kind == "rule" else self.nevers
        if number not in statements:
            raise CommandError(f"no {kind} {number}")
        return statements

    def drop(self, kind, number):
        statements = self.numbered(kind, number)
        dropped = self.dropped_rules if kind == "rule" else self.dropped_nevers
        dropped[number] = statements[number]
        del statements[number]
        self.model = None

    def undrop(self, kind, number):
        statements = self.rules if kind == "rule" else self.nevers
        dropped = self.dropped_rules if kind == "rule" else self.dropped_nevers
        if number in statements:
            raise CommandError(f"{kind} {number} is there")
        if number not in dropped:
            raise CommandError(f"no {kind} {number}")
        if kind == "rule":
            self.check_layers(dropped[number], {})
        statements[number] = dropped[number]
        del dropped[number]
        # Both are kept in the order of the numbers.
        in_order = {key: statements[key] for key in sorted(statements)}
        if kind == "rule":
            self.rules = in_order
        else:
            self.nevers = in_order
        self.model = None
        self.output.append(f"{kind} {number} is back")

    def labelled(self, label):
        """Kind and number of all rules and nevers that are there with this label."""
        found = [("rule", number) for number, rule in self.rules.items() if rule.label == label]
        found.extend([("never", number) for number, never in self.nevers.items()
                      if never.label == label])
        if not found:
            raise CommandError(f"no label {label}")
        return found

    def switch(self, targets, off):
        count = 0
        for kind, number in targets:
            statement = self.numbered(kind, number)[number]
            if statement.off != off:
                statement.off = off
                count += 1
        self.model = None
        state = "off" if off else "on"
        self.output.append(f"{count} switched {state}")

    def set_label(self, kind, number, label):
        self.numbered(kind, number)[number].label = label

    def print_labels(self):
        found = {}
        for number, rule in self.rules.items():
            if rule.label:
                found.setdefault(rule.label, []).append(f"rule {number}")
        for number, never in self.nevers.items():
            if never.label:
                found.setdefault(never.label, []).append(f"never {number}")
        for label in sorted(found):
            self.output.append(f"{label}: " + ", ".join(found[label]))
        if not found:
            self.output.append("no labels")

    def print_facts(self, relation):
        if relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        model = self.current_model()
        rows = model.rows(relation)
        for row in rows:
            text = fact_atom(relation, row).format([])
            mark = self.given_mark(relation, row) if model.height(relation, row) == 0 else ""
            self.output.append(text + mark)
        self.output.append(f"{len(rows)} facts")

    def print_source(self, source):
        found = self.facts_from(source)
        for relation, row in found:
            others = [name for name in self.given[relation][row] if name != source]
            mark = ", also from " + ", ".join(others) if others else ""
            self.output.append(fact_atom(relation, row).format([]) + mark)
        self.output.append(f"{len(found)} facts")

    def print_sources(self):
        counts = {}
        alone = {}
        for rows in self.given.values():
            for sources in rows.values():
                for source in sources:
                    counts[source] = counts.get(source, 0) + 1
                    if len(sources) == 1:
                        alone[source] = alone.get(source, 0) + 1
        for source in sorted(counts):
            self.output.append(f"{source}: {counts[source]} facts, {alone.get(source, 0)} alone")
        if not counts:
            self.output.append("no sources")

    def revoke(self, source):
        self.take_sources(self.facts_from(source), [source])

    def print_bin(self):
        found = sorted_facts(self.binned)
        for relation, row in found:
            mark = from_mark(self.binned[relation][row])
            self.output.append(fact_atom(relation, row).format([]) + mark)
        self.output.append(f"{len(found)} facts" if found else "nothing in the bin")

    def empty_bin(self):
        self.output.append(f"{len(sorted_facts(self.binned))} facts lost")
        for rows in self.binned.values():
            rows.clear()

    def print_rules(self, relation):
        """Print the rules and nevers, only those with the relation if it is not empty."""
        found = False
        for number, rule in self.rules.items():
            if mentions(rule, relation):
                head = rule.atoms[0].format([])
                self.output.append(f"rule {rule.title(number)}{rule.state_mark()}: "
                                   f"{head} if {rule.format_conditions()}")
                found = True
        for number, never in self.nevers.items():
            if mentions(never, relation):
                self.output.append(f"never {never.title(number)}{never.state_mark()}: "
                                   f"{never.format_conditions()}")
                found = True
        if not found:
            self.output.append("no rules")

    def check(self):
        model = self.current_model()
        for number, never in self.nevers.items():
            title = never.title(number)
            if never.off:
                self.output.append(f"never {title}: off")
                continue
            answers = self.answers(never, model)
            if not answers:
                self.output.append(f"never {title}: holds")
            elif not never.variables:
                self.output.append(f"never {title}: broken")
            else:
                for values in answers:
                    text = self.format_answer(never.variables, values)
                    self.output.append(f"never {title}: {text}")
        if not self.nevers:
            self.output.append("nothing to check")

    def print_relations(self):
        model = self.current_model()
        layers = find_layers(self.arity, list(self.active_rules().values()))
        for relation in sorted(self.arity):
            given = len(self.given[relation])
            derived = len(model.rows(relation)) - given
            self.output.append(f"{relation}/{self.arity[relation]}: {given} given, "
                               f"{derived} derived, layer {layers[relation]}")
        if not self.arity:
            self.output.append("no relations")

    def run_fields(self, command, fields):
        if command in ("drop", "off", "on") and len(fields) == 1:
            targets = self.labelled(label_field(fields[0]))
            if command == "drop":
                for kind, number in targets:
                    self.drop(kind, number)
                self.output.append(f"{len(targets)} dropped")
            else:
                self.switch(targets, command == "off")
        elif command in ("drop", "undrop", "off", "on"):
            kind, number = numbered_fields(fields)
            if command == "drop":
                self.drop(kind, number)
            elif command == "undrop":
                self.undrop(kind, number)
            else:
                self.switch([(kind, number)], command == "off")
        elif command == "label":
            kind, number = numbered_fields(fields)
            label = "" if fields[2] == "-" else label_field(fields[2])
            self.set_label(kind, number, label)
        elif command == "labels":
            self.print_labels()
        elif command == "facts":
            self.print_facts(name_field(fields[0]))
        elif command == "source":
            self.print_source(name_field(fields[0]))
        elif command == "sources":
            self.print_sources()
        elif command == "guard":
            self.set_guard(fields[0])
        elif command == "audit":
            self.audit()
        elif command == "bin":
            self.print_bin()
        elif command == "empty":
            self.empty_bin()
        elif command == "revoke":
            self.revoke(name_field(fields[0]))
        elif command == "rules":
            relation = ""
            if fields:
                relation = name_field(fields[0])
                if relation not in self.arity:
                    raise CommandError(f"no relation {relation}")
            self.print_rules(relation)
        elif command == "check":
            self.check()
        else:
            self.print_relations()

    def run_line(self, line):
        if self.guarding and line.split()[0] in GUARDED_COMMANDS:
            self.run_guarded(line)
        else:
            self.perform(line)

    def perform(self, line):
        words = line.split()
        command = words[0]
        if command in TEXT_COMMANDS:
            if len(words) == 1:
                raise CommandError("wrong number of fields")
            self.run_text(command, line, line.index(command) + len(command))
        elif command in FIELD_COUNTS:
            if len(words) - 1 not in FIELD_COUNTS[command]:
                raise CommandError("wrong number of fields")
            self.run_fields(command, words[1:])
        else:
            raise CommandError(f"unknown command {command}")


TEXT_COMMANDS = ("fact", "forget", "restore", "rule", "never", "ask", "suppose", "count", "why")
# How many fields every command with fields can have.
FIELD_COUNTS = {"label": (3,), "labels": (0,), "drop": (1, 2), "off": (1, 2), "on": (1, 2), "facts": (1,), "rules": (0, 1),
                "check": (0,), "relations": (0,), "source": (1,), "sources": (0,),
                "revoke": (1,), "undrop": (2,), "bin": (0,), "empty": (0,),
                "audit": (0,), "guard": (1,)}
GUARDED_COMMANDS = ("fact", "forget", "restore", "revoke", "rule", "never", "drop",
                    "undrop", "off", "on")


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
