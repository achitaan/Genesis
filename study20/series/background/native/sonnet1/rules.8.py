"""Keep facts and rules, and answer questions about everything that follows from them."""

import sys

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

# A value is (0, KEY, NUMERATOR, DENOMINATOR, "") or (1, 0, 0, 0, NAME), so that values
# sort in the order of the task. A number is in lowest terms; its KEY is the number
# times KEY_SCALE, rounded down, which is enough to tell any two numbers apart as
# long as no denominator is above MAX_NUMBER.
UNBOUND = (-1, 0, 0, 0, "")
KEY_SCALE = 10 ** 12
# More than the height of any fact.
ANY_HEIGHT = 10 ** 9


class CommandError(Exception):
    """An error message for the line of the current command."""


def number_value(numerator, denominator=1):
    """The value of a fraction; the denominator is above 0."""
    a = abs(numerator)
    b = denominator
    while b:
        a, b = b, a % b
    numerator //= a
    denominator //= a
    return (0, numerator * KEY_SCALE // denominator, numerator, denominator, "")


def name_value(name):
    return (1, 0, 0, 0, name)


def is_fraction(value):
    """Tell if a value is a number that is not whole."""
    return value[0] == 0 and value[3] != 1


def format_value(value):
    if value[0] == 1:
        return value[4]
    if is_fraction(value):
        return f"{value[2]}/{value[3]}"
    return str(value[2])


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
    """The parsed text of a command: ATOMs, then CONDs, then the variables behind "by"."""

    def __init__(self, atoms, conditions, groups):
        self.atoms = atoms
        self.conditions = conditions
        self.groups = groups
        self.variables = []
        # The NAMEs behind "from" in a fact or forget, each one once.
        self.sources = []
        # False for a rule or never that is switched off.
        self.on = True
        # The LABEL of a rule or never, or "" without one.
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
            term = item.operand
            text = term.format(binding)
            # A fraction put in for a variable must not mix with the operators.
            if len(expr) > 1 and term.kind == BOUND_NAME and binding and is_fraction(binding[term.slot]):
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


def calculate(left, operator, right):
    """The result of one operator, or UNBOUND if it is not possible."""
    if left[0] != 0 or right[0] != 0:
        return UNBOUND
    a, b = left[2], left[3]
    c, d = right[2], right[3]
    if operator in ("/", "div", "mod") and c == 0:
        return UNBOUND
    if operator == "+":
        result = number_value(a * d + c * b, b * d)
    elif operator == "-":
        result = number_value(a * d - c * b, b * d)
    elif operator == "*":
        result = number_value(a * c, b * d)
    elif operator == "/":
        sign = 1 if c > 0 else -1
        result = number_value(sign * a * d, sign * b * c)
    else:
        quotient = (a * d) // (b * c)
        if operator == "div":
            result = number_value(quotient)
        else:
            result = number_value(a * d - c * b * quotient, b * d)
    if abs(result[2]) > MAX_NUMBER * result[3] or result[3] > MAX_NUMBER:
        return UNBOUND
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
        result = calculate(left, item.operator, right)
        if result == UNBOUND:
            return UNBOUND
        stack.append(result)
    # A lone variable can stand for a NAME, and a NAME is no result.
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

    def integer(self):
        """Read NUMBER or - NUMBER."""
        sign = -1 if self.accept("-") else 1
        token = self.expect_kind(NUMBER)
        return sign * int(token.text)

    def number(self):
        return Term(CONSTANT, number_value(self.integer()), "")

    def fraction(self):
        """Read a number that can have a / NUMBER behind it, as a TERM can."""
        numerator = self.integer()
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

    def statement(self, command):
        atoms = []
        conditions = []
        groups = []
        sources = []
        if command == "fact":
            atoms = self.atoms()
            sources = self.sources()
        elif command == "forget":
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
        statement = Statement(atoms, conditions, groups)
        statement.sources = sources
        return statement

    def sources(self):
        """Read "from NAME, NAME, ..." if it is there; from is not a keyword."""
        sources = []
        token = self.peek()
        if token.kind != NAME or token.text != "from":
            return sources
        self.advance()
        while True:
            name = self.expect_kind(NAME).text
            if name not in sources:
                sources.append(name)
            if not self.accept(","):
                return sources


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


def row_atom(relation, row):
    """The atom that says this fact."""
    return Atom(relation, [Term(CONSTANT, value, "") for value in row])


def from_text(sources):
    """What is printed behind a fact for its sources."""
    return ", from " + ", ".join(sources) if sources else ""


def check_name(field):
    if not all([is_word_char(char) for char in field]) or not is_name(field):
        raise CommandError(f"bad field {field}")


# ---------------------------------------------------------------- commands


class SavedState:
    """A copy of all that a guarded command can change, to take it back."""

    def __init__(self, knowledge):
        self.arity = dict(knowledge.arity)
        # The lists of sources are never changed, only replaced.
        self.given = {relation: dict(rows) for relation, rows in knowledge.given.items()}
        self.bin = {relation: dict(rows) for relation, rows in knowledge.bin.items()}
        self.rules = dict(knowledge.rules)
        self.nevers = dict(knowledge.nevers)
        self.dropped_rules = dict(knowledge.dropped_rules)
        self.dropped_nevers = dict(knowledge.dropped_nevers)
        self.switches = [(statement, statement.on)
                         for kind, number, statement in knowledge.all_statements()]
        self.last_rule = knowledge.last_rule
        self.last_never = knowledge.last_never
        self.model = knowledge.model
        self.printed = len(knowledge.output)

    def bring_back(self, knowledge):
        knowledge.arity = self.arity
        knowledge.given = self.given
        knowledge.bin = self.bin
        knowledge.rules = self.rules
        knowledge.nevers = self.nevers
        knowledge.dropped_rules = self.dropped_rules
        knowledge.dropped_nevers = self.dropped_nevers
        for statement, on in self.switches:
            statement.on = on
        knowledge.last_rule = self.last_rule
        knowledge.last_never = self.last_never
        knowledge.model = self.model
        while len(knowledge.output) > self.printed:
            knowledge.output.pop()


def read_number_fields(fields):
    """Read the fields "rule N" or "never N"."""
    if fields[0] not in ("rule", "never"):
        raise CommandError(f"bad field {fields[0]}")
    if not fields[1].isdigit() or not 1 <= int(fields[1]) <= 9999:
        raise CommandError(f"bad field {fields[1]}")
    return fields[0], int(fields[1])


def check_label(field):
    """A LABEL is a NAME, but not rule or never."""
    check_name(field)
    if field in ("rule", "never"):
        raise CommandError(f"bad field {field}")


def title(kind, number, statement):
    """How a rule or never is called where it is printed: with its label."""
    label = f" ({statement.label})" if statement.label else ""
    return f"{kind} {number}{label}"


class Knowledge:
    """Everything that was told, and the commands that work on it."""

    def __init__(self):
        self.output = []
        self.arity = {}
        # For every relation its given facts, each with its sources in order.
        self.given = {}
        # The removed facts that can come back, in the same form as the given ones.
        self.bin = {}
        self.rules = {}
        self.nevers = {}
        self.dropped_rules = {}
        self.dropped_nevers = {}
        self.last_rule = 0
        self.last_never = 0
        self.model = None
        self.guard = False

    # Helpers

    def active_rules(self):
        """The rules that are on, by their numbers."""
        return {number: rule for number, rule in self.rules.items() if rule.on}

    def numbered_statement(self, kind, number):
        """The rule or never with this number."""
        statements = self.rules if kind == "rule" else self.nevers
        if number not in statements:
            raise CommandError(f"no {kind} {number}")
        return statements[number]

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

    def given_facts(self, extra, revoked=""):
        """The given and the extra facts, without those that only have the source revoked."""
        facts = Facts()
        for relation, rows in self.given.items():
            for row, sources in rows.items():
                if not revoked or sources != [revoked]:
                    facts.add(relation, row, 0)
        for atom in extra:
            row = atom.row([])
            if not facts.has(atom.relation, row):
                facts.add(atom.relation, row, 0)
        return facts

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

    # The guard

    def broken_answers(self, facts):
        """The answers of every never that is on and broken with these facts, by number."""
        broken = {}
        for number, never in self.nevers.items():
            if never.on:
                answers = self.answers(never, facts)
                if answers:
                    broken[number] = answers
        return broken

    def new_breaches(self, before, facts):
        """A message for every answer of a never that was not there before."""
        messages = []
        after = self.broken_answers(facts)
        for number in sorted(after):
            never = self.nevers[number]
            known = set(before.get(number, []))
            for values in after[number]:
                if values in known:
                    continue
                message = f"{title('never', number, never)} would be broken"
                if never.variables:
                    message += ": " + self.format_answer(never.variables, values)
                messages.append(message)
        return messages

    def run_guarded(self, command, words, line):
        """Run a command and take it back if it broke something."""
        saved = SavedState(self)
        before = self.broken_answers(self.current_model())
        self.run_command(command, words, line)
        try:
            breaches = self.new_breaches(before, self.current_model())
            if breaches:
                raise CommandError(breaches[0])
        except CommandError:
            saved.bring_back(self)
            raise

    def set_guard(self, word):
        if word not in ("on", "off"):
            raise CommandError(f"bad field {word}")
        if word == "on":
            count = len(self.broken_answers(self.current_model()))
            self.output.append(f"guard on, {count} broken")
        else:
            self.output.append("guard off")
        self.guard = word == "on"

    def suppose(self, statement):
        if not self.guard:
            self.print_answers(statement, self.derive(statement.atoms))
            return
        before = self.broken_answers(self.current_model())
        facts = self.derive(statement.atoms)
        self.print_answers(statement, facts)
        self.output.extend(self.new_breaches(before, facts))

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
            self.bin[atom.relation].pop(row, "")
        self.output.append(f"{count} new facts")

    def forget(self, statement):
        fitting = []
        for atom in statement.atoms:
            for row in self.given[atom.relation]:
                if fit(atom, row, statement.blank_binding()):
                    fitting.append((atom.relation, row))
        # A fact that fits several ATOMs is meant only once.
        fitting = sorted(set(fitting))
        if statement.sources:
            self.check_sources(statement.sources)
            fitting = [(relation, row) for relation, row in fitting
                       if any([name in statement.sources for name in self.given[relation][row]])]
            self.take_sources(fitting, statement.sources)
        else:
            for relation, row in fitting:
                self.throw_away(relation, row)
            self.model = None
            self.output.append(f"{len(fitting)} facts gone")

    def check_sources(self, names):
        known = set()
        for rows in self.given.values():
            for sources in rows.values():
                known.update(sources)
        for name in names:
            if name not in known:
                raise CommandError(f"no source {name}")

    def take_sources(self, facts, names):
        """Take these sources from the facts; those with no source left are gone."""
        gone = 0
        stay = 0
        for relation, row in facts:
            left = [name for name in self.given[relation][row] if name not in names]
            if left:
                self.given[relation][row] = left
                stay += 1
            else:
                # The bin gets the fact with the sources it had before.
                self.throw_away(relation, row)
                gone += 1
        self.model = None
        self.output.append(f"{gone} facts gone")
        if stay:
            self.output.append(f"{stay} facts stay")

    def restore(self, statement):
        count = 0
        for atom in statement.atoms:
            rows = self.bin[atom.relation]
            back = [row for row in rows if fit(atom, row, statement.blank_binding())]
            for row in back:
                self.given[atom.relation][row] = rows.pop(row)
            count += len(back)
        self.model = None
        self.output.append(f"{count} facts back")

    # The bin

    def throw_away(self, relation, row):
        """Move a given fact into the bin, with its sources."""
        self.bin[relation][row] = self.given[relation].pop(row)

    def print_bin(self):
        count = 0
        for relation in sorted(self.bin):
            rows = self.bin[relation]
            for row in sorted(rows):
                text = row_atom(relation, row).format([])
                self.output.append(text + from_text(rows[row]))
                count += 1
        self.output.append(f"{count} facts" if count else "nothing in the bin")

    def empty_bin(self):
        count = 0
        for rows in self.bin.values():
            count += len(rows)
            rows.clear()
        self.output.append(f"{count} facts lost")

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
                given = self.given_text(atom.relation, atom.row([]))
                self.output.append(indent + text + given)
            elif text in shown:
                self.output.append(f"{indent}{text}, see above")
            else:
                shown.add(text)
                number, binding = self.best_way(atom, facts)
                way = title("rule", number, self.rules[number])
                self.output.append(f"{indent}{text}, by {way}")
                height = facts.height(atom.relation, atom.row([]))
                for condition in reversed(self.rules[number].conditions):
                    if condition.kind == MATCH:
                        row = min(facts.fitting_rows(condition.atom, binding, height))
                        waiting.append((depth + 1, "", row_atom(condition.atom.relation, row)))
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

    def drop(self, kind, number):
        self.numbered_statement(kind, number)
        statements, dropped = self.statements_of(kind)
        dropped[number] = statements.pop(number)
        self.model = None

    def statements_of(self, kind):
        """The rules or the nevers: those that are there and those dropped."""
        if kind == "rule":
            return self.rules, self.dropped_rules
        return self.nevers, self.dropped_nevers

    def undrop(self, kind, number):
        statements, dropped = self.statements_of(kind)
        if number in statements:
            raise CommandError(f"{kind} {number} is there")
        if number not in dropped:
            raise CommandError(f"no {kind} {number}")
        if kind == "rule":
            self.check_layers(dropped[number], {})
        statements[number] = dropped.pop(number)
        # Both are kept in the order of the numbers.
        for later in sorted([other for other in statements if other > number]):
            statements[later] = statements.pop(later)
        self.model = None
        self.output.append(f"{kind} {number} is back")

    def switch(self, targets, on):
        """Switch the rules and nevers, given as pairs of kind and number, on or off."""
        count = 0
        for kind, number in targets:
            statement = self.numbered_statement(kind, number)
            if statement.on != on:
                statement.on = on
                count += 1
        self.model = None
        state = "on" if on else "off"
        self.output.append(f"{count} switched {state}")

    # Labels

    def all_statements(self):
        """All rules and then all nevers that are there, as (kind, number, statement)."""
        found = [("rule", number, rule) for number, rule in self.rules.items()]
        found.extend([("never", number, never) for number, never in self.nevers.items()])
        return found

    def labelled(self, label):
        """The rules and nevers with this label as pairs of kind and number."""
        targets = [(kind, number) for kind, number, statement in self.all_statements()
                   if statement.label == label]
        if not targets:
            raise CommandError(f"no label {label}")
        return targets

    def set_label(self, kind, number, label):
        self.numbered_statement(kind, number).label = label

    def print_labels(self):
        names = {}
        for kind, number, statement in self.all_statements():
            if statement.label:
                names.setdefault(statement.label, []).append(f"{kind} {number}")
        for label in sorted(names):
            self.output.append(f"{label}: " + ", ".join(names[label]))
        if not names:
            self.output.append("no labels")

    def print_facts(self, relation):
        if relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        model = self.current_model()
        rows = model.rows(relation)
        for row in rows:
            text = row_atom(relation, row).format([])
            given = self.given_text(relation, row) if model.height(relation, row) == 0 else ""
            self.output.append(text + given)
        self.output.append(f"{len(rows)} facts")

    # Sources of given facts

    def given_text(self, relation, row):
        """What is printed behind a given fact."""
        return ", given" + from_text(self.given[relation][row])

    def facts_from(self, name):
        """The given facts with this source as pairs of relation and row, in order."""
        found = []
        for relation in sorted(self.given):
            rows = self.given[relation]
            found.extend([(relation, row) for row in sorted(rows) if name in rows[row]])
        if not found:
            raise CommandError(f"no source {name}")
        return found

    def print_source(self, name):
        found = self.facts_from(name)
        for relation, row in found:
            text = row_atom(relation, row).format([])
            others = [other for other in self.given[relation][row] if other != name]
            if others:
                text += ", also from " + ", ".join(others)
            self.output.append(text)
        self.output.append(f"{len(found)} facts")

    def print_sources(self):
        counts = {}
        alone = {}
        for rows in self.given.values():
            for sources in rows.values():
                for source in sources:
                    counts[source] = counts.get(source, 0) + 1
                    alone[source] = alone.get(source, 0) + (1 if len(sources) == 1 else 0)
        for source in sorted(counts):
            self.output.append(f"{source}: {counts[source]} facts, {alone[source]} alone")
        if not counts:
            self.output.append("no sources")

    def revoke(self, name):
        self.take_sources(self.facts_from(name), [name])

    # The audit; all of its lines are made before the first one is printed.

    def audit(self):
        model = self.current_model()
        derived = set()
        for relation, table in model.tables.items():
            derived.update([(relation, row) for row, height in table.heights.items() if height > 0])
        lines = self.audit_sources(derived)
        lines.extend(self.audit_rules(model, derived))
        lines.extend(self.audit_nevers(model))
        lines.extend(self.audit_dropped())
        if not lines:
            lines.append("nothing to report")
        self.output.extend(lines)

    def audit_sources(self, derived):
        given = {}
        alone = {}
        binned = {}
        total = 0
        for rows in self.given.values():
            total += len(rows)
            for sources in rows.values():
                for source in sources:
                    given[source] = given.get(source, 0) + 1
                    alone[source] = alone.get(source, 0) + (1 if len(sources) == 1 else 0)
        for rows in self.bin.values():
            for sources in rows.values():
                for source in sources:
                    binned[source] = binned.get(source, 0) + 1
        lines = []
        for source in sorted(set(list(given) + list(binned))):
            sole = alone.get(source, 0)
            lost = 0
            if sole:
                without = self.derive([], source)
                lost = len([1 for relation, row in derived if not without.has(relation, row)])
            share = format_value(number_value(sole, total)) if total else "0"
            lines.append(f"{source}: {given.get(source, 0)} given, {sole} alone, "
                         f"{binned.get(source, 0)} in the bin, {lost} would go, share {share}")
        return lines

    def audit_rules(self, model, derived):
        # For every rule that is on the derived facts that it gives, and for
        # every such fact the number of rules that give it.
        given_by = {}
        ways = {}
        for number, rule in self.active_rules().items():
            head = rule.atoms[0]
            facts = set()
            for binding in solve(rule.conditions, rule.blank_binding(), model, model, ANY_HEIGHT):
                fact = (head.relation, head.row(binding))
                if fact in derived:
                    facts.add(fact)
            given_by[number] = facts
            for fact in facts:
                ways[fact] = ways.get(fact, 0) + 1
        lines = []
        for number, rule in self.rules.items():
            if not rule.on:
                lines.append(f"{title('rule', number, rule)}: off")
                continue
            facts = given_by[number]
            only = len([1 for fact in facts if ways[fact] == 1])
            name = title("rule", number, rule)
            lines.append(f"{name}: {len(facts)} facts, {only} only by it")
        return lines

    def audit_nevers(self, model):
        lines = []
        for number, never in self.nevers.items():
            name = title("never", number, never)
            if never.on:
                lines.append(f"{name}: {len(self.answers(never, model))} answers")
            else:
                lines.append(f"{name}: off")
        return lines

    def audit_dropped(self):
        names = [title("rule", number, self.dropped_rules[number])
                 for number in sorted(self.dropped_rules)]
        names.extend([title("never", number, self.dropped_nevers[number])
                      for number in sorted(self.dropped_nevers)])
        return ["dropped: " + ", ".join(names)] if names else []

    def print_rules(self, relation):
        """Print the rules and nevers, only those with the relation unless it is ""."""
        if relation and relation not in self.arity:
            raise CommandError(f"no relation {relation}")
        shown = 0
        for kind, statements in (("rule", self.rules), ("never", self.nevers)):
            for number, statement in statements.items():
                if relation and all([atom.relation != relation for atom in statement.all_atoms()]):
                    continue
                off = "" if statement.on else ", off"
                text = statement.format_conditions()
                if kind == "rule":
                    text = f"{statement.atoms[0].format([])} if {text}"
                self.output.append(f"{title(kind, number, statement)}{off}: {text}")
                shown += 1
        if not shown:
            self.output.append("no rules")

    def check(self):
        model = self.current_model()
        for number, never in self.nevers.items():
            name = title("never", number, never)
            if not never.on:
                self.output.append(f"{name}: off")
                continue
            answers = self.answers(never, model)
            if not answers:
                self.output.append(f"{name}: holds")
            elif not never.variables:
                self.output.append(f"{name}: broken")
            else:
                for values in answers:
                    text = self.format_answer(never.variables, values)
                    self.output.append(f"{name}: {text}")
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

    def switch_or_drop(self, command, fields):
        """Run on, off or drop, whose fields are a LABEL, or "rule N" or "never N"."""
        if len(fields) == 1:
            check_label(fields[0])
            targets = self.labelled(fields[0])
        else:
            targets = [read_number_fields(fields)]
        if command != "drop":
            self.switch(targets, command == "on")
            return
        for kind, number in targets:
            self.drop(kind, number)
        if len(fields) == 1:
            self.output.append(f"{len(targets)} dropped")

    def run_fields(self, command, fields):
        if command in ("on", "off", "drop"):
            self.switch_or_drop(command, fields)
        elif command == "label":
            kind, number = read_number_fields(fields[:2])
            label = ""
            if fields[2] != "-":
                check_label(fields[2])
                label = fields[2]
            self.set_label(kind, number, label)
        elif command == "labels":
            self.print_labels()
        elif command == "guard":
            self.set_guard(fields[0])
        elif command == "audit":
            self.audit()
        elif command == "undrop":
            kind, number = read_number_fields(fields)
            self.undrop(kind, number)
        elif command == "bin":
            self.print_bin()
        elif command == "empty":
            self.empty_bin()
        elif command == "facts":
            check_name(fields[0])
            self.print_facts(fields[0])
        elif command == "source":
            check_name(fields[0])
            self.print_source(fields[0])
        elif command == "sources":
            self.print_sources()
        elif command == "revoke":
            check_name(fields[0])
            self.revoke(fields[0])
        elif command == "rules":
            relation = ""
            if fields:
                check_name(fields[0])
                relation = fields[0]
            self.print_rules(relation)
        elif command == "check":
            self.check()
        else:
            self.print_relations()

    def run_line(self, line):
        words = line.split()
        command = words[0]
        if self.guard and command in GUARDED_COMMANDS:
            self.run_guarded(command, words, line)
        else:
            self.run_command(command, words, line)

    def run_command(self, command, words, line):
        if command in TEXT_COMMANDS:
            if len(words) == 1:
                raise CommandError("wrong number of fields")
            self.run_text(command, line, line.index(command) + len(command))
        elif command in FIELD_COUNTS:
            least, most = FIELD_COUNTS[command]
            if not least <= len(words) - 1 <= most:
                raise CommandError("wrong number of fields")
            self.run_fields(command, words[1:])
        else:
            raise CommandError(f"unknown command {command}")


TEXT_COMMANDS = ("fact", "forget", "rule", "never", "ask", "suppose", "count", "why", "restore")
# While the guard is on, these are only done if they break nothing.
GUARDED_COMMANDS = ("fact", "forget", "restore", "revoke", "rule", "never", "drop", "undrop",
                    "off", "on")
# The least and the most fields of the other commands.
FIELD_COUNTS = {"drop": (1, 2), "on": (1, 2), "off": (1, 2), "facts": (1, 1), "rules": (0, 1),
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
