"""Keep facts and rules, and answer questions about what follows from them.

Commands are read from standard input, one per line, and answered on
standard output.  The program has these layers:

  - Parser turns the text of a command into atoms and conditions,
  - Search finds all ways in which a list of conditions holds,
  - Model holds all facts that follow from given facts and rules,
  - KnowledgeBase keeps the facts and rules and carries out the commands;
    while its guard is on it undoes those that would break a never.

A value is a tuple (type, number, name) with the type 0 for numbers and 1 for
names, so that values and tuples of values sort in the order that is wanted.
The number is an int or, for exact quotients, a Fraction.
"""

import sys
from fractions import Fraction

MAX_NUMBER = 999999
MAX_DERIVED = 2000
RESERVED = ("if", "not", "is", "mod", "then", "by", "div")
COMPARISONS = ("=", "!=", "<", "<=", ">", ">=")
RANKS = {"+": 1, "-": 1, "*": 2, "/": 2, "mod": 2, "div": 2}
OPERAND_RANK = 3
UNBOUND = (-1, 0, "")  # stands for the value of a variable without one

# Commands that are followed by a text, and the fields of the others.
TEXT_COMMANDS = ("fact", "forget", "restore", "rule", "never", "ask", "suppose",
                 "count", "why")
FORMS = {
    "label": ["rule|never", "number", "label|-"],
    "labels": [],
    "drop": ["rule|never", "number"],
    "off": ["rule|never", "number"],
    "on": ["rule|never", "number"],
    "facts": ["name"],
    "source": ["name"],
    "sources": [],
    "revoke": ["name"],
    "undrop": ["rule|never", "number"],
    "bin": [],
    "audit": [],
    "empty": [],
    "rules": ["name?"],  # a ? marks a field that may be left out
    "check": [],
    "relations": [],
    "guard": ["on|off"],
}
# Commands that are only done under the guard if they break nothing.
GUARDED = ("fact", "forget", "restore", "revoke", "rule", "never", "drop",
           "undrop", "off", "on")
# Commands that can have a label as their only field, instead of the above.
BY_LABEL = ("off", "on", "drop")


class CommandError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class TooManyFacts(CommandError):
    def __init__(self):
        super().__init__("too many facts")


# ---------------------------------------------------------------- words

def is_digits(text):
    return text != "" and all("0" <= c <= "9" for c in text)


def is_word_char(c):
    return "a" <= c <= "z" or "A" <= c <= "Z" or "0" <= c <= "9" or c == "_"


def is_name(text):
    return ("a" <= text[0] <= "z" and text not in RESERVED
            and all(is_word_char(c) for c in text))


def is_variable(text):
    return "A" <= text[0] <= "Z"


def exceeds(digits, limit):
    """Tell whether a run of digits is a number above a limit."""
    significant = digits.lstrip("0")
    return len(significant) > 6 or int("0" + significant) > limit


# ---------------------------------------------------------------- texts

class Term:
    """A value, a variable, or _ (a variable without a name).

    The slot of a variable is its number in the lists of values that a
    search works with.
    """

    def __init__(self, name, value):
        self.name = name
        self.value = value
        self.slot = -1

    def is_value(self):
        return self.name == ""

    def is_any(self):
        return self.name == "_"

    def text(self, values):
        """Print the term, with its value if there are values."""
        if self.is_value():
            return value_text(self.value)
        if self.is_any() or not values:
            return self.name
        return value_text(values[self.slot])


class Atom:
    def __init__(self, relation, terms):
        self.relation = relation
        self.terms = terms

    def text(self, values):
        return atom_text(self.relation,
                         [term.text(values) for term in self.terms])


class Step:
    """A step of an expression in postfix order: an operand or operator."""

    def __init__(self, operator, term):
        self.operator = operator  # "" for an operand
        self.term = term


class Condition:
    """One of: atom, not atom, left OP right, left is steps.

    The type is "atom", "not", "is", or the operator of the comparison.
    """

    def __init__(self, type_name, atom, left, right, steps):
        self.type = type_name
        self.atom = atom
        self.left = left
        self.right = right
        self.steps = steps

    def text(self, values):
        if self.type == "atom":
            return self.atom.text(values)
        if self.type == "not":
            return "not " + self.atom.text(values)
        left = self.left.text(values)
        if self.type == "is":
            return f"{left} is {steps_text(self.steps, values)}"
        return f"{left} {self.type} {self.right.text(values)}"


class Rule:
    """A rule, or without a head something that should never hold."""

    def __init__(self, number, head, conditions, variables):
        self.number = number
        self.head = head
        self.conditions = conditions
        self.variables = variables  # terms, by slot
        self.on = True
        self.label = None

    @property
    def kind(self):
        return "never" if self.head is None else "rule"

    def plain_name(self):
        return f"{self.kind} {self.number}"

    def name(self):
        """Return what the rule or never is called where it is printed."""
        label = "" if self.label is None else f" ({self.label})"
        return self.plain_name() + label

    def atoms(self):
        head = [] if self.head is None else [self.head]
        return head + condition_atoms(self.conditions)

    def text(self):
        """Return the line that the command rules prints for it."""
        off = "" if self.on else ", off"
        body = conditions_text(self.conditions)
        if self.head is not None:
            body = f"{self.head.text([])} if {body}"
        return f"{self.name()}{off}: {body}"


def value_text(value):
    return str(value[1]) if value[0] == 0 else value[2]


def atom_text(relation, texts):
    if not texts:
        return relation
    return f"{relation}({', '.join(texts)})"


def fact_text(relation, fact):
    return atom_text(relation, [value_text(value) for value in fact])


def sources_mark(sources):
    """Return what is printed behind a fact to tell where it is from."""
    return f", from {', '.join(sorted(sources))}" if sources else ""


def conditions_text(conditions):
    return ", ".join(condition.text([]) for condition in conditions)


def operand_text(term, values):
    """Print an operand that stands next to an operator.

    A fraction that takes the place of a variable needs parentheses.
    """
    text = term.text(values)
    if not term.is_value() and values and "/" in text:
        return f"({text})"
    return text


def steps_text(steps, values):
    """Print an expression with only the parentheses that it needs."""
    if len(steps) == 1:
        return steps[0].term.text(values)
    stack = []
    for step in steps:
        if step.operator == "":
            stack.append((operand_text(step.term, values), OPERAND_RANK))
            continue
        rank = RANKS[step.operator]
        right, right_rank = stack.pop()
        left, left_rank = stack.pop()
        if left_rank < rank:
            left = f"({left})"
        if right_rank <= rank:
            right = f"({right})"
        stack.append((f"{left} {step.operator} {right}", rank))
    return stack[0][0]


class Token:
    def __init__(self, text, column):
        self.text = text
        self.column = column


def cut(line, start):
    """Cut the line from the index start on into tokens."""
    tokens = []
    i = start
    while i < len(line):
        c = line[i]
        if c == " ":
            i += 1
            continue
        end = i + 1
        if is_word_char(c):
            while end < len(line) and is_word_char(line[end]):
                end += 1
            check_word(line[i:end], i + 1)
        elif c in "!<>" and line[end:end + 1] == "=":
            end += 1
        elif c not in "(),=<>+-*/":
            raise CommandError(f"column {i + 1}: unexpected character {c}")
        tokens.append(Token(line[i:end], i + 1))
        i = end
    return tokens


def check_word(word, column):
    if is_digits(word):
        if exceeds(word, MAX_NUMBER):
            raise CommandError(f"column {column}: number too large")
    elif not (word == "_" or word in RESERVED or is_name(word)
              or is_variable(word)):
        raise CommandError(f"column {column}: bad word {word}")


class Parser:
    """Reads the parts of a text; next is the index of the next token."""

    def __init__(self, line, start):
        self.tokens = cut(line, start)
        self.next = 0
        self.end_column = len(line.rstrip()) + 1

    def peek(self, ahead=0):
        """Return the text of a token that follows, or "" at the end."""
        if self.next + ahead < len(self.tokens):
            return self.tokens[self.next + ahead].text
        return ""

    def fail(self):
        """Complain about the next token."""
        if self.next == len(self.tokens):
            raise CommandError(f"column {self.end_column}: unexpected end")
        token = self.tokens[self.next]
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def take(self):
        text = self.peek()
        self.next += 1
        return text

    def accept(self, text):
        """Go on behind the next token if it is this one."""
        if self.peek() != text:
            return False
        self.next += 1
        return True

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def expect_end(self):
        if self.next < len(self.tokens):
            self.fail()

    def atoms(self):
        found = [self.atom()]
        while self.accept(","):
            found.append(self.atom())
        return found

    def conditions(self):
        found = [self.condition()]
        while self.accept(","):
            found.append(self.condition())
        return found

    def sources(self):
        """Read "from NAME, ..." if it follows.

        Returns the names in the order of the text, each once.
        """
        if not self.accept("from"):
            return []
        found = [self.source_name()]
        while self.accept(","):
            found.append(self.source_name())
        return list(dict.fromkeys(found))

    def source_name(self):
        text = self.peek()
        if text == "" or not is_name(text):
            self.fail()
        return self.take()

    def variables(self):
        found = [self.variable()]
        while self.accept(","):
            found.append(self.variable())
        return found

    def variable(self):
        text = self.peek()
        if text == "" or not is_variable(text):
            self.fail()
        return Term(self.take(), UNBOUND)

    def atom(self):
        text = self.peek()
        if text == "" or not is_name(text):
            self.fail()
        relation = self.take()
        terms = []
        if self.accept("("):
            terms.append(self.term(True))
            while self.accept(","):
                terms.append(self.term(True))
            self.expect(")")
        return Atom(relation, terms)

    def term(self, any_allowed):
        text = self.peek()
        if text == "-" or is_digits(text):
            return self.fraction()
        if text == "_" and any_allowed:
            return Term(self.take(), UNBOUND)
        if text != "" and is_variable(text):
            return self.variable()
        if text == "" or not is_name(text):
            self.fail()
        return Term("", (1, 0, self.take()))

    def fraction(self):
        """Read a number or a quotient of two numbers as one value."""
        term = self.number()
        if not self.accept("/"):
            return term
        if not is_digits(self.peek()):
            self.fail()
        if int(self.peek()) == 0:
            column = self.tokens[self.next].column
            raise CommandError(f"column {column}: division by zero")
        value = Fraction(term.value[1], int(self.take()))
        return Term("", (0, value, ""))

    def number(self):
        """Read a whole number, which may have a - before it."""
        sign = -1 if self.accept("-") else 1
        if not is_digits(self.peek()):
            self.fail()
        return Term("", (0, sign * int(self.take()), ""))

    def condition(self):
        if self.accept("not"):
            return Condition("not", self.atom(), None, None, [])
        text = self.peek()
        if text != "" and is_name(text) and self.peek(1) not in COMPARISONS:
            return Condition("atom", self.atom(), None, None, [])
        left = self.term(False)
        if not left.is_value() and self.accept("is"):
            return Condition("is", None, left, None, self.expression())
        if self.peek() not in COMPARISONS:
            self.fail()
        operator = self.take()
        return Condition(operator, None, left, self.term(False), [])

    def expression(self):
        """Read an expression and return its steps in postfix order."""
        steps = []
        waiting = []  # operators and open parentheses
        depth = 0
        while True:
            while self.accept("("):
                waiting.append("(")
                depth += 1
            text = self.peek()
            if text == "-" or is_digits(text):
                steps.append(Step("", self.number()))
            else:
                steps.append(Step("", self.variable()))
            while depth > 0 and self.accept(")"):
                while waiting[-1] != "(":
                    steps.append(Step(waiting.pop(), None))
                waiting.pop()
                depth -= 1
            operator = self.peek()
            if operator not in RANKS:
                break
            self.next += 1
            while (waiting and waiting[-1] != "("
                   and RANKS[waiting[-1]] >= RANKS[operator]):
                steps.append(Step(waiting.pop(), None))
            waiting.append(operator)
        if depth > 0:
            self.fail()
        while waiting:
            steps.append(Step(waiting.pop(), None))
        return steps


# ---------------------------------------------------------------- variables

class Scope:
    """The variables that are known so far, each with its slot."""

    def __init__(self):
        self.variables = []
        self.slots = {}

    def learn(self, term):
        """Make a variable known, and give it its slot."""
        if term.name not in self.slots:
            self.slots[term.name] = len(self.variables)
            self.variables.append(term)
        term.slot = self.slots[term.name]

    def require(self, term):
        """Check that a term is a value or a known variable."""
        if term.is_value():
            return
        if term.name not in self.slots:
            raise CommandError(f"{term.name} is not known")
        term.slot = self.slots[term.name]

    def require_atom(self, atom):
        for term in atom.terms:
            self.require(term)

    def add_conditions(self, conditions):
        """Go through conditions from left to right."""
        for condition in conditions:
            if condition.type == "atom":
                for term in condition.atom.terms:
                    if not term.is_value() and not term.is_any():
                        self.learn(term)
            elif condition.type == "not":
                for term in condition.atom.terms:
                    if not term.is_any():
                        self.require(term)
            elif condition.type == "is":
                for step in condition.steps:
                    if step.operator == "":
                        self.require(step.term)
                self.learn(condition.left)
            else:
                self.require(condition.left)
                self.require(condition.right)


# ---------------------------------------------------------------- searching

def calculate(operator, a, b):
    """Return the result of one step, or None if there is none.

    A result must be within the limits, also the number behind its /.
    """
    if operator == "+":
        result = a + b
    elif operator == "-":
        result = a - b
    elif operator == "*":
        result = a * b
    elif b == 0:
        return None
    elif operator == "/":
        result = Fraction(a, b)
    elif operator == "div":
        result = a // b
    else:
        result = a % b
    if -MAX_NUMBER <= result <= MAX_NUMBER and result.denominator <= MAX_NUMBER:
        return result
    return None


def evaluate(steps, values):
    """Return the value of an expression, or UNBOUND if it has none."""
    stack = []
    for step in steps:
        if step.operator == "":
            stack.append(term_value(step.term, values))
            continue
        right = stack.pop()
        left = stack.pop()
        if left[0] != 0 or right[0] != 0:
            return UNBOUND
        result = calculate(step.operator, left[1], right[1])
        if result is None:
            return UNBOUND
        stack.append((0, result, ""))
    # A name has no value either if it is all that the expression has.
    return stack[0] if stack[0][0] == 0 else UNBOUND


def term_value(term, values):
    return term.value if term.is_value() else values[term.slot]


def compare(operator, left, right):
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


def match(atom, fact, values):
    """Fit an atom to a fact, and give values to its new variables.

    Returns the slots of these variables, or None if the atom does not fit;
    then the values are as before.
    """
    bound = []
    for term, value in zip(atom.terms, fact):
        if term.is_any():
            continue
        known = term_value(term, values)
        if known == UNBOUND:
            values[term.slot] = value
            bound.append(term.slot)
        elif known != value:
            release(bound, values)
            return None
    return bound


def release(slots, values):
    for slot in slots:
        values[slot] = UNBOUND


class Table:
    """The facts of one relation, each with its height."""

    def __init__(self):
        self.heights = {}
        self.facts = []
        self.index = {}  # (position of a term, value) -> facts

    def add(self, fact, height):
        self.heights[fact] = height
        self.facts.append(fact)
        for position, value in enumerate(fact):
            self.index.setdefault((position, value), []).append(fact)

    def candidates(self, atom, values):
        """Return some facts, among them all that the atom fits."""
        best = self.facts
        for position, term in enumerate(atom.terms):
            if term.is_any():
                continue
            value = term_value(term, values)
            if value != UNBOUND:
                facts = self.index.get((position, value), [])
                if len(facts) < len(best):
                    best = facts
        return best

    def fitting(self, atom, values, max_height):
        """Return the facts up to a height that fit without new variables."""
        return [fact for fact in self.candidates(atom, values)
                if self.heights[fact] <= max_height
                and match(atom, fact, values) is not None]


EMPTY_TABLE = Table()


class Search:
    """Finds all ways in which conditions hold.

    For each way the values of the terms of result are put into found.  The
    search ends early if there are more than limit of them (if limit >= 0).
    Facts for atoms come from tables, up to a height if it is >= 0; negatives
    are the tables that decide about not.
    """

    def __init__(self, conditions, result, slots, tables, negatives):
        self.conditions = conditions
        self.result = result
        self.tables = tables
        self.negatives = negatives
        self.values = [UNBOUND] * slots
        self.max_height = -1
        self.limit = -1
        self.found = set()
        self.skipped = -1

    def run(self):
        self.skipped = -1
        self.go_on(0)

    def run_with(self, position, fact):
        """Search only for ways that use a fact for one of the atoms."""
        bound = match(self.conditions[position].atom, fact, self.values)
        if bound is not None:
            self.skipped = position
            self.go_on(0)
            release(bound, self.values)

    def is_full(self):
        return 0 <= self.limit < len(self.found)

    def go_on(self, position):
        """Satisfy the conditions from this position on."""
        if position == self.skipped:
            position += 1
        if position == len(self.conditions):
            self.found.add(tuple([term_value(term, self.values)
                                  for term in self.result]))
            return
        condition = self.conditions[position]
        if condition.type == "atom":
            self.try_facts(condition.atom, position)
        elif condition.type == "is":
            self.assign(condition, position)
        elif self.holds(condition):
            self.go_on(position + 1)

    def try_facts(self, atom, position):
        table = self.tables.get(atom.relation, EMPTY_TABLE)
        for fact in table.candidates(atom, self.values):
            if 0 <= self.max_height < table.heights[fact]:
                continue
            bound = match(atom, fact, self.values)
            if bound is not None:
                self.go_on(position + 1)
                release(bound, self.values)
                if self.is_full():
                    return

    def assign(self, condition, position):
        value = evaluate(condition.steps, self.values)
        slot = condition.left.slot
        if value == UNBOUND:
            return
        if self.values[slot] == UNBOUND:
            self.values[slot] = value
            self.go_on(position + 1)
            self.values[slot] = UNBOUND
        elif self.values[slot] == value:
            self.go_on(position + 1)

    def holds(self, condition):
        """Decide about a not or a comparison."""
        if condition.type != "not":
            return compare(condition.type,
                           term_value(condition.left, self.values),
                           term_value(condition.right, self.values))
        atom = condition.atom
        table = self.negatives.get(atom.relation, EMPTY_TABLE)
        for fact in table.candidates(atom, self.values):
            if match(atom, fact, self.values) is not None:
                return False
        return True


# ---------------------------------------------------------------- the model

def find_layers(rules, relations):
    """Return the layer of each relation, or None if they are impossible."""
    layers = {relation: 0 for relation in relations}
    for rule in rules:
        layers[rule.head.relation] = 1
    highest = sum(layers.values())
    changed = True
    while changed:
        changed = False
        for rule in rules:
            relation = rule.head.relation
            least = layers[relation]
            for condition in rule.conditions:
                if condition.type == "atom":
                    least = max(least, layers[condition.atom.relation])
                elif condition.type == "not":
                    least = max(least, layers[condition.atom.relation] + 1)
            if least > highest:
                return None
            if least > layers[relation]:
                layers[relation] = least
                changed = True
    return layers


class Derivation:
    """Tables of facts, and the number of those that are derived."""

    def __init__(self, given):
        self.tables = {}
        self.derived = 0
        for relation in given:
            table = Table()
            for fact in given[relation]:
                table.add(fact, 0)
            self.tables[relation] = table

    def extend(self, rules, negatives):
        """Add all facts that follow from the rules.

        This is done in rounds.  Each one finds the facts that follow from
        those of the rounds before, and at least one from the last round.
        The height of a fact is the number of its round.
        """
        searches = []
        for rule in rules:
            search = Search(rule.conditions, rule.head.terms,
                            len(rule.variables), self.tables, negatives)
            table = self.tables[rule.head.relation]
            search.limit = len(table.facts) + MAX_DERIVED
            searches.append(search)
            search.run()
        height = 1
        latest = self.add_found(rules, searches, height)
        while latest:
            for search in searches:
                for i, condition in enumerate(search.conditions):
                    if condition.type != "atom":
                        continue
                    for fact in latest.get(condition.atom.relation, []):
                        search.run_with(i, fact)
            height += 1
            latest = self.add_found(rules, searches, height)

    def add_found(self, rules, searches, height):
        """Add what the searches found, and return the new facts."""
        latest = {}
        for rule, search in zip(rules, searches):
            relation = rule.head.relation
            table = self.tables[relation]
            for fact in search.found:
                if fact not in table.heights:
                    table.add(fact, height)
                    latest.setdefault(relation, []).append(fact)
                    self.derived += 1
            search.found.clear()
            if self.derived > MAX_DERIVED:
                raise TooManyFacts()
        return latest


class Model:
    """All facts that follow from given facts and rules.

    given has an entry for every relation.
    """

    def __init__(self, given, rules):
        self.given = given
        self.rules = rules
        self.layers = find_layers(rules, list(given))
        derivation = Derivation(given)
        self.tables = derivation.tables
        for layer in range(1, max(self.layers.values(), default=0) + 1):
            chosen = [rule for rule in rules
                      if self.layers[rule.head.relation] == layer]
            derivation.extend(chosen, self.tables)
        self.proof_tables = None

    def is_given(self, relation, fact):
        return fact in self.given[relation]

    def given_mark(self, relation, fact):
        """Return what is printed behind a fact to tell that it is given."""
        if not self.is_given(relation, fact):
            return ""
        return ", given" + sources_mark(self.given[relation][fact])

    def answers(self, conditions, variables):
        """Return the values of the variables for all answers, sorted."""
        search = Search(conditions, variables, len(variables), self.tables,
                        self.tables)
        search.run()
        return sorted(search.found)

    def derived_facts(self):
        """Return the set of (relation, fact) that are not given."""
        return {(relation, fact)
                for relation, table in self.tables.items()
                for fact in table.facts
                if not self.is_given(relation, fact)}

    def derived_by(self, rule):
        """Return the derived facts that a rule of the model gives."""
        search = Search(rule.conditions, rule.head.terms,
                        len(rule.variables), self.tables, self.tables)
        search.run()
        relation = rule.head.relation
        return {(relation, fact) for fact in search.found
                if not self.is_given(relation, fact)}

    def prove(self, relation, fact):
        """Return the lines of a proof of a fact that is in the model."""
        if self.proof_tables is None:
            # All rules at once, so that the heights are the smallest ones.
            derivation = Derivation(self.given)
            derivation.extend(self.rules, self.tables)
            self.proof_tables = derivation.tables
        lines = []
        shown = set()
        todo = [(0, relation, fact, "")]  # the text is for other conditions
        while todo:
            depth, relation, fact, text = todo.pop()
            if text == "":
                text = fact_text(relation, fact)
                if self.is_given(relation, fact):
                    text += self.given_mark(relation, fact)
                elif (relation, fact) in shown:
                    text += ", see above"
                else:
                    shown.add((relation, fact))
                    rule, values = self.best_way(relation, fact)
                    text += f", by {rule.name()}"
                    height = self.proof_tables[relation].heights[fact]
                    for condition in reversed(rule.conditions):
                        if condition.type == "atom":
                            atom = condition.atom
                            table = self.proof_tables[atom.relation]
                            used = min(table.fitting(atom, values, height - 1))
                            todo.append((depth + 1, atom.relation, used, ""))
                        else:
                            todo.append((depth + 1, "", (),
                                         condition.text(values)))
            lines.append("  " * depth + text)
        return lines

    def best_way(self, relation, fact):
        """Return the rule that gives a derived fact, and its values."""
        height = self.proof_tables[relation].heights[fact]
        for rule in self.rules:
            if rule.head.relation != relation:
                continue
            search = Search(rule.conditions, rule.variables,
                            len(rule.variables), self.proof_tables,
                            self.tables)
            search.max_height = height - 1
            if match(rule.head, fact, search.values) is not None:
                search.run()
                if search.found:
                    return rule, list(min(search.found))
        raise AssertionError("a derived fact follows from some rule")


# ---------------------------------------------------------------- commands

def answer_text(variables, values):
    return ", ".join(f"{variable.name} = {value_text(value)}"
                     for variable, value in zip(variables, values))


class KnowledgeBase:
    def __init__(self, output):
        self.output = output
        self.arities = {}  # relation -> number of terms
        self.given = {}  # relation -> {fact: frozenset of its sources}
        self.bin = {}  # like given, the facts that were removed
        self.rules = []
        self.nevers = []
        self.dropped = {"rule": {}, "never": {}}  # number -> rule or never
        self.last_rule = 0
        self.last_never = 0
        self.model = None  # None if it must be built again
        self.overflow = False  # whether building it was in vain
        self.guard = False

    def say(self, text):
        self.output.append(text)

    # ------------------------------------------------ help for commands

    def current_model(self):
        if self.overflow:
            raise TooManyFacts()
        if self.model is None:
            self.overflow = True
            self.model = Model(self.given, self.active_rules())
            self.overflow = False
        return self.model

    def active_rules(self):
        return [rule for rule in self.rules if rule.on]

    def rules_of(self, what):
        """Return the list of rules or of nevers; what says which."""
        return self.rules if what == "rule" else self.nevers

    def find_rule(self, what, number):
        """Return the rule or never with this number that is there."""
        for rule in self.rules_of(what):
            if rule.number == number:
                return rule
        raise CommandError(f"no {what} {number}")

    def require_layers(self, rule, relations):
        """Check that the layers stay possible with one more rule."""
        if find_layers(self.rules + [rule], relations) is None:
            relation = rule.head.relation
            raise CommandError(f"{relation} depends on its own negation")

    def changed(self):
        self.model = None
        self.overflow = False

    def check_atoms(self, atoms, new_allowed):
        """Check the relations of atoms, and return the new ones."""
        new = {}
        for atom in atoms:
            terms = len(atom.terms)
            relation = atom.relation
            if relation in self.arities:
                expected = self.arities[relation]
            elif not new_allowed:
                raise CommandError("no relation " + relation)
            else:
                expected = new.setdefault(relation, terms)
            if terms != expected:
                raise CommandError(f"{relation} has {expected} terms")
        return new

    def copy_given(self):
        """Return a copy of the given facts that may be changed."""
        return {relation: dict(facts)
                for relation, facts in self.given.items()}

    def add_relations(self, new):
        for relation in new:
            self.arities[relation] = new[relation]
            self.given[relation] = {}
            self.bin[relation] = {}
        self.changed()

    # ------------------------------------------------ the guard

    def run(self, command, action):
        """Carry out a command, which action does, with the guard in mind."""
        if self.guard and command in GUARDED:
            self.run_guarded(action)
        else:
            action()

    def run_guarded(self, action):
        """Do a command, but undo it all if it breaks something."""
        before = never_answers(self.current_model(), self.nevers)
        saved = self.save()
        printed = len(self.output)
        action()
        try:
            breaks = new_breaks(before, self.current_model(), self.nevers)
            if breaks:
                raise CommandError(breaks[0])
        except CommandError:
            self.load(saved)
            del self.output[printed:]
            raise

    def save(self):
        """Return a copy of all that a guarded command can change."""
        rules = self.rules + self.nevers
        for dropped in self.dropped.values():
            rules += dropped.values()
        return (dict(self.arities), self.copy_given(),
                {relation: dict(facts) for relation, facts in self.bin.items()},
                list(self.rules), list(self.nevers),
                {what: dict(found) for what, found in self.dropped.items()},
                self.last_rule, self.last_never,
                [(rule, rule.on) for rule in rules])

    def load(self, saved):
        (self.arities, self.given, self.bin, self.rules, self.nevers,
         self.dropped, self.last_rule, self.last_never, states) = saved
        for rule, on in states:
            rule.on = on
        self.changed()

    def set_guard(self, word):
        if word == "off":
            self.guard = False
            self.say("guard off")
            return
        broken = never_answers(self.current_model(), self.nevers)
        self.guard = True
        number = sum(bool(answers) for answers in broken.values())
        self.say(f"guard on, {number} broken")

    # ------------------------------------------------ commands with a text

    def run_text(self, command, parser):
        if command == "fact":
            self.add_facts(parser)
        elif command == "forget":
            self.forget(parser)
        elif command == "restore":
            self.restore(parser)
        elif command == "rule":
            self.add_rule(parser)
        elif command == "never":
            self.add_never(parser)
        elif command == "ask":
            self.ask(parser)
        elif command == "suppose":
            self.suppose(parser)
        elif command == "count":
            self.count(parser)
        else:
            self.explain(parser)

    def add_facts(self, parser):
        atoms = parser.atoms()
        sources = parser.sources()
        parser.expect_end()
        new = self.check_atoms(atoms, True)
        facts = ground_facts(atoms)
        self.add_relations(new)
        number = 0
        for atom, fact in zip(atoms, facts):
            given = self.given[atom.relation]
            if fact not in given:
                number += 1
            given[fact] = given.get(fact, frozenset()).union(sources)
            self.bin[atom.relation].pop(fact, None)
        self.say(f"{number} new facts")

    def forget(self, parser):
        atoms = parser.atoms()
        sources = parser.sources()
        parser.expect_end()
        self.check_atoms(atoms, False)
        if not sources:
            facts = self.fitting_facts(atoms, self.given)
            for relation, fact in facts:
                move_fact(relation, fact, self.given, self.bin)
            self.changed()
            self.say(f"{len(facts)} facts gone")
            return
        known = self.facts_by_source()
        for source in sources:
            if source not in known:
                raise CommandError("no source " + source)
        self.take_sources(self.fitting_facts(atoms, self.given), sources)

    def restore(self, parser):
        atoms = parser.atoms()
        parser.expect_end()
        self.check_atoms(atoms, False)
        facts = self.fitting_facts(atoms, self.bin)
        for relation, fact in facts:
            move_fact(relation, fact, self.bin, self.given)
        self.changed()
        self.say(f"{len(facts)} facts back")

    def fitting_facts(self, atoms, store):
        """Return (relation, fact) for the facts that fit one of the atoms."""
        found = {}
        for atom in atoms:
            scope = Scope()
            scope.add_conditions([Condition("atom", atom, None, None, [])])
            for fact in store[atom.relation]:
                if match(atom, fact, [UNBOUND] * len(scope.variables)) \
                        is not None:
                    found[atom.relation, fact] = None
        return list(found)

    def take_sources(self, facts, sources):
        """Take sources away from given facts, and print what happened.

        A fact that loses its last source goes into the bin, with all the
        sources that it had before.
        """
        gone = 0
        stay = 0
        for relation, fact in facts:
            before = self.given[relation][fact]
            after = before.difference(sources)
            if after == before:
                continue
            if after:
                self.given[relation][fact] = after
                stay += 1
            else:
                move_fact(relation, fact, self.given, self.bin)
                gone += 1
        self.changed()
        self.say(f"{gone} facts gone")
        if stay:
            self.say(f"{stay} facts stay")

    def add_rule(self, parser):
        head = parser.atom()
        parser.expect("if")
        conditions = parser.conditions()
        parser.expect_end()
        new = self.check_atoms([head] + condition_atoms(conditions), True)
        scope = Scope()
        scope.add_conditions(conditions)
        scope.require_atom(head)
        rule = Rule(self.last_rule + 1, head, conditions, scope.variables)
        relations = list(self.arities) + list(new)
        self.require_layers(rule, relations)
        self.add_relations(new)
        self.last_rule += 1
        self.rules.append(rule)
        self.say(f"rule {rule.number}")

    def add_never(self, parser):
        conditions = parser.conditions()
        parser.expect_end()
        new = self.check_atoms(condition_atoms(conditions), True)
        scope = Scope()
        scope.add_conditions(conditions)
        self.add_relations(new)
        self.last_never += 1
        self.nevers.append(Rule(self.last_never, None, conditions,
                                scope.variables))
        self.say(f"never {self.last_never}")

    def ask(self, parser):
        conditions = parser.conditions()
        parser.expect_end()
        self.check_atoms(condition_atoms(conditions), False)
        scope = Scope()
        scope.add_conditions(conditions)
        self.print_answers(self.current_model(), conditions, scope.variables)

    def suppose(self, parser):
        atoms = parser.atoms()
        parser.expect("then")
        conditions = parser.conditions()
        parser.expect_end()
        self.check_atoms(atoms + condition_atoms(conditions), False)
        facts = ground_facts(atoms)
        scope = Scope()
        scope.add_conditions(conditions)
        given = self.copy_given()
        for atom, fact in zip(atoms, facts):
            given[atom.relation].setdefault(fact, frozenset())
        before = None
        if self.guard:
            before = never_answers(self.current_model(), self.nevers)
        model = Model(given, self.active_rules())
        self.print_answers(model, conditions, scope.variables)
        if self.guard:
            for line in new_breaks(before, model, self.nevers):
                self.say(line)

    def print_answers(self, model, conditions, variables):
        answers = model.answers(conditions, variables)
        if not answers:
            self.say("no")
        elif not variables:
            self.say("yes")
        else:
            for values in answers:
                self.say(answer_text(variables, values))
            self.say(f"{len(answers)} answers")

    def count(self, parser):
        conditions = parser.conditions()
        parser.expect("by")
        chosen = parser.variables()
        parser.expect_end()
        self.check_atoms(condition_atoms(conditions), False)
        scope = Scope()
        scope.add_conditions(conditions)
        for variable in chosen:
            scope.require(variable)
        groups = {}
        for values in self.current_model().answers(conditions,
                                                   scope.variables):
            key = tuple([values[variable.slot] for variable in chosen])
            groups[key] = groups.get(key, 0) + 1
        for key in sorted(groups):
            self.say(f"{answer_text(chosen, key)}: {groups[key]}")
        self.say(f"{len(groups)} groups")

    def explain(self, parser):
        atom = parser.atom()
        parser.expect_end()
        self.check_atoms([atom], False)
        fact = ground_facts([atom])[0]
        model = self.current_model()
        if fact in model.tables[atom.relation].heights:
            for line in model.prove(atom.relation, fact):
                self.say(line)
        else:
            self.say("no")

    # ------------------------------------------------ commands with fields

    def run_fields(self, command, fields):
        if command in BY_LABEL and len(fields) == 1:
            self.run_by_label(command, fields[0])
        elif command == "label":
            self.set_label(fields[0], int(fields[1]), fields[2])
        elif command == "labels":
            self.print_labels()
        elif command == "drop":
            self.drop(self.find_rule(fields[0], int(fields[1])))
        elif command == "undrop":
            self.undrop(fields[0], int(fields[1]))
        elif command == "bin":
            self.print_bin()
        elif command == "empty":
            self.empty()
        elif command in ("off", "on"):
            rule = self.find_rule(fields[0], int(fields[1]))
            self.switch([rule], command == "on")
        elif command == "facts":
            self.print_facts(fields[0])
        elif command == "source":
            self.print_source(fields[0])
        elif command == "sources":
            self.print_sources()
        elif command == "revoke":
            self.revoke(fields[0])
        elif command == "rules":
            self.print_rules(*fields)
        elif command == "check":
            self.check()
        elif command == "guard":
            self.set_guard(fields[0])
        elif command == "audit":
            self.audit()
        else:
            self.print_relations()

    def run_by_label(self, command, label):
        chosen = [rule for rule in self.rules + self.nevers
                  if rule.label == label]
        if not chosen:
            raise CommandError("no label " + label)
        if command == "drop":
            for rule in chosen:
                self.drop(rule)
            self.say(f"{len(chosen)} dropped")
        else:
            self.switch(chosen, command == "on")

    def drop(self, rule):
        self.rules_of(rule.kind).remove(rule)
        self.dropped[rule.kind][rule.number] = rule
        self.changed()

    def switch(self, chosen, on):
        number = sum(rule.on != on for rule in chosen)
        for rule in chosen:
            rule.on = on
        self.changed()
        self.say(f"{number} switched {'on' if on else 'off'}")

    def set_label(self, what, number, label):
        rule = self.find_rule(what, number)
        rule.label = None if label == "-" else label

    def print_labels(self):
        found = {}  # label -> names of those that have it
        for rule in self.rules + self.nevers:
            if rule.label is not None:
                found.setdefault(rule.label, []).append(rule.plain_name())
        for label in sorted(found):
            self.say(f"{label}: {', '.join(found[label])}")
        if not found:
            self.say("no labels")

    def undrop(self, what, number):
        rules = self.rules_of(what)
        if any(rule.number == number for rule in rules):
            raise CommandError(f"{what} {number} is there")
        rule = self.dropped[what].get(number)
        if rule is None:
            raise CommandError(f"no {what} {number}")
        if what == "rule":
            self.require_layers(rule, list(self.arities))
        del self.dropped[what][number]
        rules.append(rule)
        rules.sort(key=lambda other: other.number)
        self.changed()
        self.say(f"{what} {number} is back")

    def print_facts(self, relation):
        if relation not in self.arities:
            raise CommandError("no relation " + relation)
        model = self.current_model()
        facts = sorted(model.tables[relation].facts)
        for fact in facts:
            mark = model.given_mark(relation, fact)
            self.say(fact_text(relation, fact) + mark)
        self.say(f"{len(facts)} facts")

    def facts_by_source(self):
        """Return the given facts of each source as (relation, fact)."""
        found = {}
        for relation, facts in self.given.items():
            for fact, sources in facts.items():
                for source in sources:
                    found.setdefault(source, []).append((relation, fact))
        return found

    def facts_of_source(self, source):
        facts = self.facts_by_source().get(source)
        if facts is None:
            raise CommandError("no source " + source)
        return sorted(facts)

    def print_source(self, source):
        facts = self.facts_of_source(source)
        for relation, fact in facts:
            others = sorted(self.given[relation][fact] - {source})
            also = f", also from {', '.join(others)}" if others else ""
            self.say(fact_text(relation, fact) + also)
        self.say(f"{len(facts)} facts")

    def print_sources(self):
        found = self.facts_by_source()
        for source in sorted(found):
            alone = sum(len(self.given[relation][fact]) == 1
                        for relation, fact in found[source])
            self.say(f"{source}: {len(found[source])} facts, {alone} alone")
        if not found:
            self.say("no sources")

    def revoke(self, source):
        self.take_sources(self.facts_of_source(source), [source])

    def print_bin(self):
        facts = sorted((relation, fact)
                       for relation in self.bin for fact in self.bin[relation])
        for relation, fact in facts:
            mark = sources_mark(self.bin[relation][fact])
            self.say(fact_text(relation, fact) + mark)
        self.say(f"{len(facts)} facts" if facts else "nothing in the bin")

    def empty(self):
        number = sum(len(facts) for facts in self.bin.values())
        for facts in self.bin.values():
            facts.clear()
        self.say(f"{number} facts lost")

    def print_rules(self, relation=None):
        """Print all rules and nevers, or only those with a relation."""
        if relation is not None and relation not in self.arities:
            raise CommandError("no relation " + relation)
        chosen = [rule for rule in self.rules + self.nevers
                  if relation is None
                  or any(atom.relation == relation for atom in rule.atoms())]
        for rule in chosen:
            self.say(rule.text())
        if not chosen:
            self.say("no rules")

    def check(self):
        model = self.current_model()
        for never in self.nevers:
            if not never.on:
                self.say(f"{never.name()}: off")
                continue
            answers = model.answers(never.conditions, never.variables)
            for values in answers:
                broken = answer_text(never.variables, values) or "broken"
                self.say(f"{never.name()}: {broken}")
            if not answers:
                self.say(f"{never.name()}: holds")
        if not self.nevers:
            self.say("nothing to check")

    # ------------------------------------------------ the report

    def audit(self):
        model = self.current_model()
        # All lines are made first, as an error may still come up.
        lines = (self.audit_sources(model) + self.audit_rules(model)
                 + self.audit_nevers(model) + self.audit_dropped())
        for line in lines or ["nothing to report"]:
            self.say(line)

    def audit_sources(self, model):
        given = self.facts_by_source()
        binned = {}  # source -> number of facts in the bin
        for facts in self.bin.values():
            for sources in facts.values():
                for source in sources:
                    binned[source] = binned.get(source, 0) + 1
        total = sum(len(facts) for facts in self.given.values())
        derived = model.derived_facts()
        lines = []
        for source in sorted(set(given) | set(binned)):
            facts = given.get(source, [])
            alone = [(relation, fact) for relation, fact in facts
                     if len(self.given[relation][fact]) == 1]
            share = Fraction(len(alone), total) if total else 0
            lines.append(f"{source}: {len(facts)} given, {len(alone)} alone, "
                         f"{binned.get(source, 0)} in the bin, "
                         f"{self.count_lost(alone, derived)} would go, "
                         f"share {share}")
        return lines

    def count_lost(self, removed, derived):
        """Count the derived facts that go if some facts are not given."""
        if not removed:
            return 0
        given = self.copy_given()
        for relation, fact in removed:
            del given[relation][fact]
        model = Model(given, self.active_rules())
        return sum(fact not in model.tables[relation].heights
                   for relation, fact in derived)

    def audit_rules(self, model):
        gives = {rule.number: model.derived_by(rule)
                 for rule in self.active_rules()}
        ways = {}  # derived fact -> number of rules that give it
        for facts in gives.values():
            for fact in facts:
                ways[fact] = ways.get(fact, 0) + 1
        lines = []
        for rule in self.rules:
            if not rule.on:
                lines.append(f"{rule.name()}: off")
                continue
            facts = gives[rule.number]
            only = sum(ways[fact] == 1 for fact in facts)
            lines.append(f"{rule.name()}: {len(facts)} facts, "
                         f"{only} only by it")
        return lines

    def audit_nevers(self, model):
        lines = []
        for never in self.nevers:
            if not never.on:
                lines.append(f"{never.name()}: off")
                continue
            answers = model.answers(never.conditions, never.variables)
            lines.append(f"{never.name()}: {len(answers)} answers")
        return lines

    def audit_dropped(self):
        names = [self.dropped[what][number].name()
                 for what in ("rule", "never")
                 for number in sorted(self.dropped[what])]
        return ["dropped: " + ", ".join(names)] if names else []

    # ------------------------------------------------ other commands

    def print_relations(self):
        model = self.current_model()
        for relation in sorted(self.arities):
            given = len(self.given[relation])
            derived = len(model.tables[relation].facts) - given
            self.say(f"{relation}/{self.arities[relation]}: {given} given, "
                     f"{derived} derived, layer {model.layers[relation]}")
        if not self.arities:
            self.say("no relations")


def never_answers(model, nevers):
    """Return the answers of the nevers that are on, by their numbers."""
    return {never.number: model.answers(never.conditions, never.variables)
            for never in nevers if never.on}


def new_breaks(before, model, nevers):
    """Return a line for every answer of a never that was not there before."""
    after = never_answers(model, nevers)
    lines = []
    for never in nevers:
        old = set(before.get(never.number, []))
        for values in after.get(never.number, []):
            if values not in old:
                broken = answer_text(never.variables, values)
                lines.append(f"{never.name()} would be broken"
                             + (f": {broken}" if broken else ""))
    return lines


def condition_atoms(conditions):
    return [condition.atom for condition in conditions
            if condition.atom is not None]


def ground_facts(atoms):
    """Return the facts for atoms in which no variables are allowed."""
    scope = Scope()
    for atom in atoms:
        scope.require_atom(atom)
    return [tuple([term.value for term in atom.terms]) for atom in atoms]


def move_fact(relation, fact, origin, target):
    """Move a fact, with its sources, from the given ones or the bin."""
    target[relation][fact] = origin[relation].pop(fact)


def check_fields(forms, fields):
    required = sum(not form.endswith("?") for form in forms)
    if not required <= len(fields) <= len(forms):
        raise CommandError("wrong number of fields")
    for form, field in zip(forms, fields):
        form = form.rstrip("?")
        if form == "name":
            good = is_name(field)
        elif form == "number":
            good = (is_digits(field) and not exceeds(field, 9999)
                    and int(field) > 0)
        elif form.startswith("label"):
            good = (is_name(field) and field not in ("rule", "never")
                    or form == "label|-" and field == "-")
        else:
            good = field in form.split("|")
        if not good:
            raise CommandError("bad field " + field)


def run_program(text):
    """Run all commands and return the lines of the output."""
    output = []
    base = KnowledgeBase(output)
    for i, line in enumerate(text.split("\n")):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        command = words[0]
        try:
            if command in TEXT_COMMANDS:
                if len(words) == 1:
                    raise CommandError("wrong number of fields")
                start = line.index(command) + len(command)
                base.run(command,
                         lambda: base.run_text(command, Parser(line, start)))
            elif command in FORMS:
                forms = FORMS[command]
                if command in BY_LABEL and len(words) == 2:
                    forms = ["label"]
                check_fields(forms, words[1:])
                base.run(command,
                         lambda: base.run_fields(command, words[1:]))
            else:
                raise CommandError("unknown command " + command)
        except CommandError as error:
            output.append(f"line {i + 1}: {error.message}")
    return output


def main():
    output = run_program(sys.stdin.read())
    if output:
        print("\n".join(output))


if __name__ == "__main__":
    main()
