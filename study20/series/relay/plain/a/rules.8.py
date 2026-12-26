"""Keep facts and rules, and answer questions about everything that follows from them."""

import sys
from fractions import Fraction

MAX_DERIVED = 2000
# The largest NUMBER in a text; also the limit for results and their denominators.
MAX_NUMBER = 999999
KEYWORDS = ("if", "not", "is", "mod", "then", "by", "div")
COMPARISONS = ("=", "!=", "<", "<=", ">", ">=")
RANKS = {"+": 1, "-": 1, "*": 2, "/": 2, "mod": 2, "div": 2}
LEAF_RANK = 3
# A fraction as an operand always needs parentheses.
FRACTION_RANK = 0

# Kinds of tokens; keywords, signs and _ are symbols.
NAME, VARIABLE, NUMBER, SYMBOL, END = "name", "variable", "number", "symbol", "end"
# Kinds of terms.
CONSTANT, BOUND_NAME, ANYTHING = "constant", "variable", "anything"
# Kinds of conditions.
MATCH, ABSENT, COMPARE, ASSIGN = "match", "absent", "compare", "assign"

# A value is (0, NUMBER, "") or (1, 0, NAME), so that values sort in the order of the task.
# The NUMBER is an int or a Fraction; equal ones are the same value and are printed alike.
UNBOUND = (-1, 0, "")
# More than the height of any fact.
ANY_HEIGHT = 10 ** 9


class CommandError(Exception):
    """An error message for the line of the current command."""


def number_value(number):
    return (0, number, "")


def name_value(name):
    return (1, 0, name)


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


def fact_atom(relation, row):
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
    The sources are the NAMEs behind "from", from left to right."""

    def __init__(self, atoms, conditions, groups, sources):
        self.atoms = atoms
        self.conditions = conditions
        self.groups = groups
        self.sources = sources
        self.variables = []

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
            text = item.operand.format(binding)
            stack.append((text, FRACTION_RANK if "/" in text else LEAF_RANK))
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


def calculate(operator, a, b):
    """The exact result of one step of a calculation, or None if it is not possible."""
    if operator in ("/", "mod", "div") and b == 0:
        return None
    if operator == "+":
        result = a + b
    elif operator == "-":
        result = a - b
    elif operator == "*":
        result = a * b
    elif operator == "/":
        result = Fraction(a, b)
    elif operator == "div":
        result = a // b
    else:
        result = a % b
    if abs(result) > MAX_NUMBER or result.denominator > MAX_NUMBER:
        return None
    return result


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
        result = calculate(item.operator, left[1], right[1])
        if result is None:
            return UNBOUND
        stack.append(number_value(result))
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


def name_field(field):
    """Return the field of a command if it is a NAME."""
    if not all([is_word_char(char) for char in field]) or not is_name(field):
        raise CommandError(f"bad field {field}")
    return field


def numbered_fields(fields):
    """Return the two fields "rule N" or "never N" of a command."""
    kind, number = fields
    if kind not in ("rule", "never"):
        raise CommandError(f"bad field {kind}")
    if not number.isdigit() or not 1 <= int(number) <= 9999:
        raise CommandError(f"bad field {number}")
    return kind, int(number)


def label_field(field):
    """Return the field of a command if it is a LABEL."""
    if field in ("rule", "never"):
        raise CommandError(f"bad field {field}")
    return name_field(field)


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

    def fraction(self):
        """Read a number that can have a second one behind a /."""
        number = self.number()
        if not self.accept("/"):
            return number
        token = self.expect_kind(NUMBER)
        if int(token.text) == 0:
            raise CommandError(f"column {token.column}: division by zero")
        return Term(CONSTANT, number_value(Fraction(number.value[1], int(token.text))), "")

    def number(self):
        sign = -1 if self.accept("-") else 1
        token = self.expect_kind(NUMBER)
        return Term(CONSTANT, number_value(sign * int(token.text)), "")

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

    def sources(self):
        """Read the sources of facts, if there are any; "from" is a usual NAME elsewhere."""
        token = self.peek()
        if token.kind != NAME or token.text != "from":
            return []
        self.advance()
        sources = [self.expect_kind(NAME).text]
        while self.accept(","):
            sources.append(self.expect_kind(NAME).text)
        return sources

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


def copy_containers(value):
    """A copy of the dictionaries and sets in a value; all else in them never changes."""
    if isinstance(value, dict):
        return {key: copy_containers(item) for key, item in value.items()}
    if isinstance(value, set):
        return set(value)
    return value


def count_sources(facts):
    """For every source of the facts, given or binned, the number of facts that have it
    and the number of those that have no other one."""
    counts = {}
    alone = {}
    for rows in facts.values():
        for sources in rows.values():
            for source in sources:
                counts[source] = counts.get(source, 0) + 1
                alone[source] = alone.get(source, 0) + (len(sources) == 1)
    return counts, alone


def format_sources(sources, words):
    """What is printed after a fact with these sources, by name; nothing if there are none."""
    return f", {words} {', '.join(sorted(sources))}" if sources else ""


class Knowledge:
    """Everything that was told, and the commands that work on it."""

    def __init__(self):
        self.output = []
        self.arity = {}
        # For every relation its given facts, each with the frozenset of its sources.
        self.given = {}
        # The same for the facts that were removed and can be restored; none is in both.
        self.binned = {}
        self.rules = {}
        self.nevers = {}
        # The numbers of the rules and nevers that are switched off.
        self.off = {"rule": set(), "never": set()}
        # The dropped rules and nevers by number, each with whether it was off.
        self.dropped = {"rule": {}, "never": {}}
        # The labels of rules and nevers by number; dropped ones keep theirs.
        self.labels = {"rule": {}, "never": {}}
        self.last_rule = 0
        self.last_never = 0
        self.model = None
        # While the guard is on, commands that would break a never are refused.
        self.guard = False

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
        """What is printed after a given fact."""
        return ", given" + format_sources(self.given[relation][row], "from")

    def require_source(self, source):
        for rows in self.given.values():
            if any(source in sources for sources in rows.values()):
                return
        raise CommandError(f"no source {source}")

    def facts_from(self, source):
        """The relations and rows of all given facts with this source, in order."""
        self.require_source(source)
        found = []
        for relation, rows in self.given.items():
            found.extend([(relation, row) for row in rows if source in rows[row]])
        return sorted(found)

    def fitting_facts(self, atom, statement, facts):
        """The rows of facts, given or binned, that fit one ATOM of the statement."""
        rows = facts[atom.relation]
        return [row for row in rows if fit(atom, row, statement.blank_binding())]

    def move_to_bin(self, relation, row):
        self.binned[relation][row] = self.given[relation].pop(row)
        self.model = None

    def take_sources(self, found, sources):
        """Take the sources away from the found given facts, all of which have one of them.
        Those that have no other source go into the bin."""
        gone = 0
        for relation, row in found:
            left = self.given[relation][row].difference(sources)
            if left:
                self.given[relation][row] = left
            else:
                self.move_to_bin(relation, row)
                gone += 1
        self.output.append(f"{gone} facts gone")
        if gone < len(found):
            self.output.append(f"{len(found) - gone} facts stay")

    def binned_facts(self):
        """The relations and rows of all facts in the bin, in order."""
        return sorted([(relation, row) for relation, rows in self.binned.items() for row in rows])

    def statements(self, kind):
        """All rules or all nevers by number; kind is "rule" or "never"."""
        return self.rules if kind == "rule" else self.nevers

    def require_statement(self, kind, number):
        if number not in self.statements(kind):
            raise CommandError(f"no {kind} {number}")

    def title(self, kind, number):
        """A rule or a never as it is printed, with its label if it has one."""
        label = self.labels[kind].get(number)
        return f"{kind} {number} ({label})" if label else f"{kind} {number}"

    def labelled(self):
        """For every label the kinds and numbers of the rules, then of the nevers, that
        have it and are there."""
        found = {}
        for kind in ("rule", "never"):
            for number in self.statements(kind):
                if number in self.labels[kind]:
                    found.setdefault(self.labels[kind][number], []).append((kind, number))
        return found

    def chosen(self, fields):
        """The kinds and numbers of what the fields "rule N", "never N" or "LABEL" name."""
        if len(fields) == 2:
            kind, number = numbered_fields(fields)
            self.require_statement(kind, number)
            return [(kind, number)]
        label = label_field(fields[0])
        labelled = self.labelled()
        if label not in labelled:
            raise CommandError(f"no label {label}")
        return labelled[label]

    def active_rules(self):
        """The rules that are on, by number; only these give facts."""
        return {n: r for n, r in self.rules.items() if n not in self.off["rule"]}

    def given_facts(self, extra, without=frozenset()):
        """The given facts, except those in without (relations and rows), and the extra ones."""
        facts = Facts()
        for relation, rows in self.given.items():
            for row in rows:
                if (relation, row) not in without:
                    facts.add(relation, row, 0)
        for atom in extra:
            row = atom.row([])
            if not facts.has(atom.relation, row):
                facts.add(atom.relation, row, 0)
        return facts

    def derive(self, extra, without=frozenset()):
        """All facts that follow from the given ones, except those in without, and the extra ones."""
        facts = self.given_facts(extra, without)
        active = self.active_rules().values()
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

    # The guard

    def broken(self, model):
        """For every never that is on, by number, its answers in the model."""
        return {number: self.answers(never, model) for number, never in self.nevers.items()
                if number not in self.off["never"]}

    def new_breaks(self, before, after):
        """The answers, as numbers of nevers and values, that are in after and not in before,
        both as returned by broken; by number, then in the order of ask."""
        breaks = []
        for number, answers in after.items():
            old = set(before.get(number, []))
            breaks.extend([(number, values) for values in answers if values not in old])
        return breaks

    def format_break(self, number, values):
        text = f"{self.title('never', number)} would be broken"
        variables = self.nevers[number].variables
        return f"{text}: {self.format_answer(variables, values)}" if variables else text

    def save(self):
        """All that a guarded command can change, to be given to load."""
        return {name: copy_containers(getattr(self, name)) for name in GUARDED_STATE}

    def load(self, saved):
        for name, value in saved.items():
            setattr(self, name, value)

    def run_guarded(self, line):
        """Run a command, but change and print nothing if it would break something."""
        before = self.broken(self.current_model())
        saved = self.save()
        printed = len(self.output)
        try:
            self.run_command(line)
            breaks = self.new_breaks(before, self.broken(self.current_model()))
            if breaks:
                raise CommandError(self.format_break(*breaks[0]))
        except CommandError:
            self.load(saved)
            del self.output[printed:]
            raise

    def set_guard(self, state):
        """Switch the guard "on" or "off"."""
        if state not in ("on", "off"):
            raise CommandError(f"bad field {state}")
        if state == "off":
            self.output.append("guard off")
        else:
            answers = self.broken(self.current_model()).values()
            count = sum(1 for found in answers if found)
            self.output.append(f"guard on, {count} broken")
        self.guard = state == "on"

    # Commands with a text

    def suppose(self, statement):
        supposed = self.derive(statement.atoms)
        breaks = []
        if self.guard:
            breaks = self.new_breaks(self.broken(self.current_model()), self.broken(supposed))
        self.print_answers(statement, supposed)
        self.output.extend([self.format_break(number, values) for number, values in breaks])

    def fact(self, statement):
        count = 0
        for atom in statement.atoms:
            row = atom.row([])
            rows = self.given[atom.relation]
            if row not in rows:
                count += 1
            rows[row] = rows.get(row, frozenset()).union(statement.sources)
            self.binned[atom.relation].pop(row, None)
        self.output.append(f"{count} new facts")

    def forget(self, statement):
        for source in statement.sources:
            self.require_source(source)
        found = {(atom.relation, row) for atom in statement.atoms
                 for row in self.fitting_facts(atom, statement, self.given)}
        if statement.sources:
            concerned = [(relation, row) for relation, row in found
                         if self.given[relation][row].intersection(statement.sources)]
            self.take_sources(concerned, statement.sources)
            return
        for relation, row in found:
            self.move_to_bin(relation, row)
        self.output.append(f"{len(found)} facts gone")

    def restore(self, statement):
        count = 0
        for atom in statement.atoms:
            back = self.fitting_facts(atom, statement, self.binned)
            for row in back:
                self.given[atom.relation][row] = self.binned[atom.relation].pop(row)
            count += len(back)
        self.model = None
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
            row = atom.row([])
            if facts.height(atom.relation, row) == 0:
                self.output.append(indent + text + self.given_mark(atom.relation, row))
            elif text in shown:
                self.output.append(f"{indent}{text}, see above")
            else:
                shown.add(text)
                number, binding = self.best_way(atom, facts)
                self.output.append(f"{indent}{text}, by {self.title('rule', number)}")
                height = facts.height(atom.relation, row)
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

    def set_label(self, kind, number, label):
        """Give a rule or a never this label, or none if it is ""."""
        self.require_statement(kind, number)
        if label:
            self.labels[kind][number] = label
        else:
            self.labels[kind].pop(number, None)

    def print_labels(self):
        labelled = self.labelled()
        for label in sorted(labelled):
            names = [f"{kind} {number}" for kind, number in labelled[label]]
            self.output.append(f"{label}: {', '.join(names)}")
        if not labelled:
            self.output.append("no labels")

    def drop_label(self, label):
        chosen = self.chosen([label])
        for kind, number in chosen:
            self.drop(kind, number)
        self.output.append(f"{len(chosen)} dropped")

    def drop(self, kind, number):
        self.require_statement(kind, number)
        statement = self.statements(kind).pop(number)
        self.dropped[kind][number] = (statement, number in self.off[kind])
        self.off[kind].discard(number)
        self.model = None

    def undrop(self, kind, number):
        statements = self.statements(kind)
        if number in statements:
            raise CommandError(f"{kind} {number} is there")
        if number not in self.dropped[kind]:
            raise CommandError(f"no {kind} {number}")
        statement, was_off = self.dropped[kind][number]
        if kind == "rule":
            self.check_layers(statement, {})
        del self.dropped[kind][number]
        # The dictionary is kept in the order of the numbers.
        statements[number] = statement
        ordered = sorted(statements.items())
        statements.clear()
        statements.update(ordered)
        if was_off:
            self.off[kind].add(number)
        self.model = None
        self.output.append(f"{kind} {number} is back")

    def switch(self, chosen, state):
        """Switch the chosen rules and nevers (kinds and numbers) "on" or "off"."""
        count = 0
        for kind, number in chosen:
            numbers = self.off[kind]
            if (number in numbers) == (state == "off"):
                continue
            if state == "off":
                numbers.add(number)
            else:
                numbers.remove(number)
            count += 1
        self.model = None
        self.output.append(f"{count} switched {state}")

    def print_facts(self, relation):
        if relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        model = self.current_model()
        rows = model.rows(relation)
        for row in rows:
            given = self.given_mark(relation, row) if model.height(relation, row) == 0 else ""
            self.output.append(fact_atom(relation, row).format([]) + given)
        self.output.append(f"{len(rows)} facts")

    def print_source(self, source):
        found = self.facts_from(source)
        for relation, row in found:
            others = self.given[relation][row] - {source}
            self.output.append(fact_atom(relation, row).format([])
                               + format_sources(others, "also from"))
        self.output.append(f"{len(found)} facts")

    def print_sources(self):
        counts, alone = count_sources(self.given)
        for source in sorted(counts):
            self.output.append(f"{source}: {counts[source]} facts, {alone[source]} alone")
        if not counts:
            self.output.append("no sources")

    def revoke(self, source):
        self.take_sources(self.facts_from(source), [source])

    def print_bin(self):
        found = self.binned_facts()
        for relation, row in found:
            origin = format_sources(self.binned[relation][row], "from")
            self.output.append(fact_atom(relation, row).format([]) + origin)
        self.output.append(f"{len(found)} facts" if found else "nothing in the bin")

    def empty_bin(self):
        count = len(self.binned_facts())
        for rows in self.binned.values():
            rows.clear()
        self.output.append(f"{count} facts lost")

    def print_rules(self, relation):
        """Print all rules and nevers, or those with an ATOM of the relation, "" being all."""
        if relation and relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        lines = []
        for kind in ("rule", "never"):
            for number, statement in self.statements(kind).items():
                if relation and all(a.relation != relation for a in statement.all_atoms()):
                    continue
                title = self.title(kind, number)
                if number in self.off[kind]:
                    title += ", off"
                text = statement.format_conditions()
                if kind == "rule":
                    text = f"{statement.atoms[0].format([])} if {text}"
                lines.append(f"{title}: {text}")
        self.output.extend(lines or ["no rules"])

    def check(self):
        model = self.current_model()
        for number, never in self.nevers.items():
            title = self.title("never", number)
            if number in self.off["never"]:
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

    # The report

    def count_lost(self, source, model):
        """The number of facts that are derived now but are no facts without the given
        facts that have only this source."""
        removed = {(relation, row) for relation, rows in self.given.items()
                   for row, sources in rows.items() if sources == {source}}
        if not removed:
            return 0
        left = self.derive([], removed)
        return sum(1 for relation, table in model.tables.items()
                   for row, height in table.heights.items()
                   if height > 0 and not left.has(relation, row))

    def audit_sources(self, model):
        given, alone = count_sources(self.given)
        binned = count_sources(self.binned)[0]
        total = sum(len(rows) for rows in self.given.values())
        lines = []
        for source in sorted(given.keys() | binned.keys()):
            only = alone.get(source, 0)
            share = Fraction(only, total) if total else 0
            lines.append(f"{source}: {given.get(source, 0)} given, {only} alone, "
                         f"{binned.get(source, 0)} in the bin, "
                         f"{self.count_lost(source, model)} would go, share {share}")
        return lines

    def derived_by(self, rule, model):
        """The derived facts that a rule gives, as relations and rows."""
        head = rule.atoms[0]
        bindings = solve(rule.conditions, rule.blank_binding(), model, model, ANY_HEIGHT)
        rows = {head.row(binding) for binding in bindings}
        return {(head.relation, row) for row in rows if model.height(head.relation, row) > 0}

    def audit_rules(self, model):
        gives = {number: self.derived_by(rule, model)
                 for number, rule in self.active_rules().items()}
        # For every derived fact the number of rules that give it.
        givers = {}
        for facts in gives.values():
            for fact in facts:
                givers[fact] = givers.get(fact, 0) + 1
        lines = []
        for number in self.rules:
            title = self.title("rule", number)
            if number in self.off["rule"]:
                lines.append(f"{title}: off")
                continue
            only = sum(1 for fact in gives[number] if givers[fact] == 1)
            lines.append(f"{title}: {len(gives[number])} facts, {only} only by it")
        return lines

    def audit_nevers(self, model):
        lines = []
        for number, never in self.nevers.items():
            title = self.title("never", number)
            if number in self.off["never"]:
                lines.append(f"{title}: off")
            else:
                lines.append(f"{title}: {len(self.answers(never, model))} answers")
        return lines

    def audit_dropped(self):
        names = [self.title(kind, number) for kind in ("rule", "never")
                 for number in sorted(self.dropped[kind])]
        return [f"dropped: {', '.join(names)}"] if names else []

    def audit(self):
        """Print what everything depends on; nothing of it if there are too many facts."""
        model = self.current_model()
        lines = (self.audit_sources(model) + self.audit_rules(model)
                 + self.audit_nevers(model) + self.audit_dropped())
        self.output.extend(lines or ["nothing to report"])

    def print_relations(self):
        model = self.current_model()
        layers = find_layers(self.arity, self.active_rules().values())
        for relation in sorted(self.arity):
            given = len(self.given[relation])
            derived = len(model.rows(relation)) - given
            self.output.append(f"{relation}/{self.arity[relation]}: {given} given, "
                               f"{derived} derived, layer {layers[relation]}")
        if not self.arity:
            self.output.append("no relations")

    def run_fields(self, command, fields):
        if command == "drop":
            if len(fields) == 1:
                self.drop_label(fields[0])
            else:
                self.drop(*numbered_fields(fields))
        elif command == "undrop":
            self.undrop(*numbered_fields(fields))
        elif command == "bin":
            self.print_bin()
        elif command == "empty":
            self.empty_bin()
        elif command in ("on", "off"):
            self.switch(self.chosen(fields), command)
        elif command == "label":
            kind, number = numbered_fields(fields[:2])
            self.set_label(kind, number, "" if fields[2] == "-" else label_field(fields[2]))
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
        elif command == "revoke":
            self.revoke(name_field(fields[0]))
        elif command == "rules":
            self.print_rules(name_field(fields[0]) if fields else "")
        elif command == "check":
            self.check()
        elif command == "audit":
            self.audit()
        else:
            self.print_relations()

    def run_line(self, line):
        if self.guard and line.split()[0] in GUARDED_COMMANDS:
            self.run_guarded(line)
        else:
            self.run_command(line)

    def run_command(self, line):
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


TEXT_COMMANDS = ("fact", "forget", "rule", "never", "ask", "suppose", "count", "why",
                 "restore")
# How many fields each of the other commands can have.
FIELD_COUNTS = {"drop": (1, 2), "off": (1, 2), "on": (1, 2), "label": (3,), "labels": (0,),
                "facts": (1,), "source": (1,), "sources": (0,), "revoke": (1,), "rules": (0, 1),
                "check": (0,), "relations": (0,), "undrop": (2,), "bin": (0,),
                "empty": (0,), "audit": (0,), "guard": (1,)}
# The commands that the guard can refuse.
GUARDED_COMMANDS = ("fact", "forget", "restore", "revoke", "rule", "never", "drop", "undrop",
                    "off", "on")
# The attributes of Knowledge that these commands can change.
GUARDED_STATE = ("arity", "given", "binned", "rules", "nevers", "off", "dropped", "labels",
                 "last_rule", "last_never", "model")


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
