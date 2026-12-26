"""A small deductive database: facts, rules with negation, queries and proofs.

Reads commands from stdin and prints the answers.  The program has these parts:

  * the language: tokens, syntax tree, parser and formatting
  * the fact store and the evaluation of conditions
  * the models: everything that follows from given facts and rules, with proofs
  * the commands
"""

import re
import sys
from collections import Counter, defaultdict, deque
from dataclasses import dataclass

KEYWORDS = {"if", "not", "is", "mod", "then", "by"}
NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]*")
VARIABLE_PATTERN = re.compile(r"[A-Z][A-Za-z0-9_]*")
NUMBER_PATTERN = re.compile(r"[0-9]+")
TOKEN_PATTERN = re.compile(r" +|([A-Za-z0-9_]+)|(!=|<=|>=|[(),=<>+\-*/])")
LARGEST_NUMBER = 999999
MAX_DERIVED = 2000

COMPARISONS = {"=", "!=", "<", "<=", ">", ">="}
RANKS = {"+": 1, "-": 1, "*": 2, "/": 2, "mod": 2}


class CommandError(Exception):
    """A command cannot be carried out; the text is the message to print."""


# ---------------------------------------------------------------------------
# Syntax tree.  A constant is an int (number) or a str (name).


@dataclass(frozen=True)
class Variable:
    name: str


@dataclass(frozen=True)
class Anything:
    """The term _."""


ANYTHING = Anything()


@dataclass(frozen=True)
class Atom:
    relation: str
    terms: tuple


@dataclass(frozen=True)
class Negation:
    atom: Atom


@dataclass(frozen=True)
class Comparison:
    left: object
    operator: str
    right: object


@dataclass(frozen=True)
class Operation:
    operator: str
    left: object
    right: object


@dataclass(frozen=True)
class Assignment:
    variable: Variable
    expression: object


@dataclass(frozen=True)
class Rule:
    head: Atom
    body: tuple


def expression_variables(expression):
    if isinstance(expression, Variable):
        return [expression.name]
    if isinstance(expression, Operation):
        return expression_variables(expression.left) + expression_variables(
            expression.right
        )
    return []


def condition_variables(condition):
    """The names of the variables in a condition in the order of the text."""
    if isinstance(condition, Atom):
        return [term.name for term in condition.terms if isinstance(term, Variable)]
    if isinstance(condition, Negation):
        return condition_variables(condition.atom)
    if isinstance(condition, Comparison):
        return expression_variables(condition.left) + expression_variables(
            condition.right
        )
    return [condition.variable.name] + expression_variables(condition.expression)


def distinct_variables(conditions):
    names = (name for cond in conditions for name in condition_variables(cond))
    return list(dict.fromkeys(names))


def condition_atom(condition):
    """The atom in a condition, or None."""
    if isinstance(condition, Negation):
        return condition.atom
    return condition if isinstance(condition, Atom) else None


# ---------------------------------------------------------------------------
# Formatting.  `values` replaces variables by their values.


def format_term(term, values):
    if isinstance(term, Variable):
        return str(values.get(term.name, term.name))
    return "_" if term is ANYTHING else str(term)


def format_atom(atom, values={}):
    if not atom.terms:
        return atom.relation
    terms = ", ".join(format_term(term, values) for term in atom.terms)
    return f"{atom.relation}({terms})"


def format_expression(expression, values, lowest_rank=0):
    """Format an expression, in parentheses if its rank is below lowest_rank."""
    if not isinstance(expression, Operation):
        return format_term(expression, values)
    rank = RANKS[expression.operator]
    left = format_expression(expression.left, values, rank)
    right = format_expression(expression.right, values, rank + 1)
    text = f"{left} {expression.operator} {right}"
    return f"({text})" if rank < lowest_rank else text


def format_condition(condition, values={}):
    if isinstance(condition, Atom):
        return format_atom(condition, values)
    if isinstance(condition, Negation):
        return "not " + format_atom(condition.atom, values)
    if isinstance(condition, Comparison):
        left = format_term(condition.left, values)
        right = format_term(condition.right, values)
        return f"{left} {condition.operator} {right}"
    variable = format_term(condition.variable, values)
    return f"{variable} is {format_expression(condition.expression, values)}"


def format_conditions(conditions):
    return ", ".join(format_condition(condition) for condition in conditions)


def format_values(names, values):
    return ", ".join(f"{name} = {value}" for name, value in zip(names, values))


# ---------------------------------------------------------------------------
# Tokens and parser


@dataclass(frozen=True)
class Token:
    kind: str  # "name", "variable", "number", "end", or the text itself
    text: str
    column: int


def classify_word(word, column):
    if word in KEYWORDS or word == "_":
        return word
    if NAME_PATTERN.fullmatch(word):
        return "name"
    if VARIABLE_PATTERN.fullmatch(word):
        return "variable"
    if NUMBER_PATTERN.fullmatch(word):
        if int(word) > LARGEST_NUMBER:
            raise CommandError(f"column {column}: number too large")
        return "number"
    raise CommandError(f"column {column}: bad word {word}")


def tokenize(line, start):
    """Cut line[start:] into tokens; columns count from the start of the line."""
    line = line.rstrip(" ")
    tokens = []
    position = start
    while position < len(line):
        column = position + 1
        match = TOKEN_PATTERN.match(line, position)
        if not match:
            raise CommandError(
                f"column {column}: unexpected character {line[position]}"
            )
        word, symbol = match.groups()
        if word:
            tokens.append(Token(classify_word(word, column), word, column))
        elif symbol:
            tokens.append(Token(symbol, symbol, column))
        position = match.end()
    tokens.append(Token("end", "end", len(line) + 1))
    return tokens


class Parser:
    """Recursive descent parser that stops at the first impossible token."""

    def __init__(self, line, start):
        self.tokens = tokenize(line, start)
        self.position = 0

    @property
    def kind(self):
        return self.tokens[self.position].kind

    def fail(self):
        token = self.tokens[self.position]
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def expect(self, kind):
        if self.kind != kind:
            self.fail()
        token = self.tokens[self.position]
        self.position += 1
        return token.text

    def accept(self, kind):
        if self.kind != kind:
            return False
        self.position += 1
        return True

    def sequence(self, parse_item):
        items = [parse_item()]
        while self.accept(","):
            items.append(parse_item())
        return tuple(items)

    def atoms(self):
        return self.sequence(self.atom)

    def conditions(self):
        return self.sequence(self.condition)

    def variables(self):
        return self.sequence(self.variable)

    def variable(self):
        return Variable(self.expect("variable"))

    def atom(self):
        return self.atom_after_name(self.expect("name"))

    def atom_after_name(self, relation):
        terms = ()
        if self.accept("("):
            terms = self.sequence(self.term)
            self.expect(")")
        return Atom(relation, terms)

    def term(self):
        return ANYTHING if self.accept("_") else self.operand()

    def operand(self):
        """A term other than _."""
        if self.kind == "name":
            return self.expect("name")
        if self.kind == "variable":
            return self.variable()
        return self.number()

    def number(self):
        if self.accept("-"):
            return -int(self.expect("number"))
        return int(self.expect("number"))

    def condition(self):
        if self.accept("not"):
            return Negation(self.atom())
        left = self.operand()
        if isinstance(left, str) and self.kind not in COMPARISONS:
            return self.atom_after_name(left)
        if isinstance(left, Variable) and self.accept("is"):
            return Assignment(left, self.expression())
        if self.kind not in COMPARISONS:
            self.fail()
        operator = self.expect(self.kind)
        return Comparison(left, operator, self.operand())

    def expression(self, rank=1):
        """Operations of at least this rank, grouped from left to right."""
        if rank > max(RANKS.values()):
            return self.factor()
        left = self.expression(rank + 1)
        while RANKS.get(self.kind) == rank:
            operator = self.expect(self.kind)
            left = Operation(operator, left, self.expression(rank + 1))
        return left

    def factor(self):
        if self.accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        if self.kind == "variable":
            return self.variable()
        return self.number()


# ---------------------------------------------------------------------------
# Facts and conditions.  A fact is a pair (relation, tuple of constants).


def value_key(value):
    """Sort key: all numbers come before all names."""
    return (isinstance(value, str), value)


def values_key(values):
    return tuple(value_key(value) for value in values)


class FactStore:
    """A set of facts with hash indexes, which are built when first needed."""

    def __init__(self, facts=()):
        self.facts = set()
        self.indexes = defaultdict(dict)  # relation -> positions -> values -> rows
        for fact in facts:
            self.add(fact)

    def __contains__(self, fact):
        return fact in self.facts

    def add(self, fact):
        """Add a fact; tell whether it is new."""
        if fact in self.facts:
            return False
        self.facts.add(fact)
        relation, row = fact
        for positions, index in self.indexes[relation].items():
            index[tuple(row[p] for p in positions)].append(row)
        return True

    def rows(self, relation, positions=(), values=()):
        """The rows of a relation that have these values at these positions.

        Rows added later may show up in a list that was returned before.
        """
        indexes = self.indexes[relation]
        if positions not in indexes:
            index = defaultdict(list)
            for fact_relation, row in self.facts:
                if fact_relation == relation:
                    index[tuple(row[p] for p in positions)].append(row)
            indexes[positions] = index
        return indexes[positions].get(values, ())

    def matching_rows(self, atom, binding):
        """Rows that agree with the constants and bound variables of an atom."""
        positions = []
        values = []
        for position, term in enumerate(atom.terms):
            if isinstance(term, Variable):
                if term.name not in binding:
                    continue
                term = binding[term.name]
            elif term is ANYTHING:
                continue
            positions.append(position)
            values.append(term)
        return self.rows(atom.relation, tuple(positions), tuple(values))


def match_atom(atom, row, binding):
    """The binding extended so that the atom equals the row, or None."""
    extended = dict(binding)
    for term, value in zip(atom.terms, row):
        if isinstance(term, Variable):
            if extended.setdefault(term.name, value) != value:
                return None
        elif term is not ANYTHING and term != value:
            return None
    return extended


def instantiate(atom, binding):
    """The fact that an atom without _ stands for under a binding."""
    row = tuple(
        binding[term.name] if isinstance(term, Variable) else term
        for term in atom.terms
    )
    return atom.relation, row


def evaluate(expression, binding):
    """The value of an expression, or None if it cannot be calculated."""
    if isinstance(expression, Variable):
        return binding[expression.name]
    if not isinstance(expression, Operation):
        return expression
    left = evaluate(expression.left, binding)
    right = evaluate(expression.right, binding)
    if not isinstance(left, int) or not isinstance(right, int):
        return None
    operator = expression.operator
    if operator in ("/", "mod") and right == 0:
        return None
    if operator == "+":
        result = left + right
    elif operator == "-":
        result = left - right
    elif operator == "*":
        result = left * right
    elif operator == "/":
        result = left // right
    else:
        result = left % right
    return result if abs(result) <= LARGEST_NUMBER else None


def compare(comparison, binding):
    left = value_key(evaluate(comparison.left, binding))
    right = value_key(evaluate(comparison.right, binding))
    return {
        "=": left == right,
        "!=": left != right,
        "<": left < right,
        "<=": left <= right,
        ">": left > right,
        ">=": left >= right,
    }[comparison.operator]


def solve(conditions, store, complete, binding, usable=None):
    """Yield every binding that extends `binding` and makes all conditions hold.

    Atoms are looked up in `store`, negated ones in `complete`.  If `usable` is
    given, only the facts for which it is true count for the atoms.
    """
    if not conditions:
        yield binding
        return
    condition, rest = conditions[0], conditions[1:]
    if isinstance(condition, Atom):
        for row in store.matching_rows(condition, binding):
            if usable and not usable((condition.relation, row)):
                continue
            extended = match_atom(condition, row, binding)
            if extended is not None:
                yield from solve(rest, store, complete, extended, usable)
        return
    if isinstance(condition, Negation):
        # All variables are bound here, so every matching row really fits.
        holds = not complete.matching_rows(condition.atom, binding)
    elif isinstance(condition, Comparison):
        holds = compare(condition, binding)
    else:
        value = evaluate(condition.expression, binding)
        name = condition.variable.name
        holds = value is not None and binding.get(name, value) == value
        if holds and name not in binding:
            binding = {**binding, name: value}
    if holds:
        yield from solve(rest, store, complete, binding, usable)


# ---------------------------------------------------------------------------
# Rules and models


def compute_layers(rules):
    """The layers of all relations that have rules, or None if impossible."""
    layers = {rule.head.relation: 1 for rule in rules}
    highest_possible = len(layers)
    changed = True
    while changed:
        changed = False
        for rule in rules:
            relation = rule.head.relation
            layer = layers[relation]
            for condition in rule.body:
                atom = condition_atom(condition)
                if atom:
                    step = isinstance(condition, Negation)
                    layer = max(layer, layers.get(atom.relation, 0) + step)
            if layer > highest_possible:
                return None
            if layer > layers[relation]:
                layers[relation] = layer
                changed = True
    return layers


class RuleGroup:
    """Rules that are applied together until nothing new follows."""

    def __init__(self, rules):
        self.rules = list(rules)
        # relation -> (rule, atom of its body, the other conditions)
        self.uses = defaultdict(list)
        for rule in self.rules:
            for i, condition in enumerate(rule.body):
                if isinstance(condition, Atom):
                    others = rule.body[:i] + rule.body[i + 1 :]
                    self.uses[condition.relation].append((rule, condition, others))

    def consequences(self, store, complete):
        """Yield all facts that the rules give at once."""
        for rule in self.rules:
            for binding in solve(rule.body, store, complete, {}):
                yield instantiate(rule.head, binding)

    def consequences_of(self, fact, store, complete):
        """Yield the facts that the rules give with the help of this fact."""
        relation, row = fact
        for rule, atom, others in self.uses[relation]:
            start = match_atom(atom, row, {})
            if start is not None:
                for binding in solve(others, store, complete, start):
                    yield instantiate(rule.head, binding)


class Model:
    """All facts that follow from given facts and numbered rules."""

    def __init__(self, given, numbered_rules, layers):
        self.given = frozenset(given)
        self.numbered_rules = numbered_rules
        self.store = FactStore(self.given)
        self.derived_count = 0
        self._heights = None
        for layer in sorted(set(layers.values())):
            self._complete_layer(
                RuleGroup(
                    rule
                    for rule in numbered_rules.values()
                    if layers[rule.head.relation] == layer
                )
            )

    def _complete_layer(self, group):
        agenda = deque()

        def add_all(facts):
            for fact in facts:
                if self.store.add(fact):
                    agenda.append(fact)
                    self.derived_count += 1
                    if self.derived_count > MAX_DERIVED:
                        raise CommandError("too many facts")

        add_all(group.consequences(self.store, self.store))
        while agenda:
            fact = agenda.popleft()
            add_all(group.consequences_of(fact, self.store, self.store))

    def answers(self, conditions):
        """The variables of the conditions and the sorted list of their values."""
        names = distinct_variables(conditions)
        found = {
            tuple(binding[name] for name in names)
            for binding in solve(conditions, self.store, self.store, {})
        }
        return names, sorted(found, key=values_key)

    @property
    def heights(self):
        """The heights of all facts, calculated when first needed."""
        if self._heights is None:
            self._heights = self._compute_heights()
        return self._heights

    def _compute_heights(self):
        group = RuleGroup(self.numbered_rules.values())
        heights = dict.fromkeys(self.given, 0)
        lower = FactStore(self.given)  # all facts below the current height
        height = 1
        found = set(group.consequences(lower, self.store)) - heights.keys()
        while found:
            heights.update(dict.fromkeys(found, height))
            for fact in found:
                lower.add(fact)
            height += 1
            found = {
                consequence
                for fact in found
                for consequence in group.consequences_of(fact, lower, self.store)
                if consequence not in heights
            }
        return heights

    def _best_way(self, fact):
        """The number of the rule that proves a derived fact, and the values."""
        relation, row = fact
        height = self.heights[fact]

        def is_lower(other):
            return self.heights[other] < height

        for number, rule in sorted(self.numbered_rules.items()):
            if rule.head.relation != relation:
                continue
            start = match_atom(rule.head, row, {})
            if start is None:
                continue
            names = distinct_variables(rule.body)
            ways = solve(rule.body, self.store, self.store, start, is_lower)
            best = min(
                ways,
                key=lambda way: values_key(way[name] for name in names),
                default=None,
            )
            if best is not None:
                return number, best
        raise AssertionError("a derived fact has no proof")

    def _first_fact(self, atom, binding, height):
        """The first fact below a height that fits an atom."""
        facts = ((atom.relation, row) for row in self.store.matching_rows(atom, binding))
        return min(
            (fact for fact in facts if self.heights[fact] < height),
            key=lambda fact: values_key(fact[1]),
        )

    def proof(self, goal):
        """The lines of the proof of a fact."""
        lines = []
        proved = set()
        todo = [(0, goal)]  # a stack of facts and of finished texts
        while todo:
            depth, entry = todo.pop()
            indent = "  " * depth
            if isinstance(entry, str):
                lines.append(indent + entry)
                continue
            text = format_atom(Atom(*entry))
            if entry in self.given:
                lines.append(f"{indent}{text}, given")
            elif entry in proved:
                lines.append(f"{indent}{text}, see above")
            else:
                proved.add(entry)
                number, binding = self._best_way(entry)
                lines.append(f"{indent}{text}, by rule {number}")
                parts = [
                    self._first_fact(condition, binding, self.heights[entry])
                    if isinstance(condition, Atom)
                    else format_condition(condition, binding)
                    for condition in self.numbered_rules[number].body
                ]
                todo.extend((depth + 1, part) for part in reversed(parts))
        return lines


# ---------------------------------------------------------------------------
# Checks of variables


def require_known(names, known):
    for name in names:
        if name not in known:
            raise CommandError(f"{name} is not known")


def require_constants(atoms):
    for atom in atoms:
        for term in atom.terms:
            if isinstance(term, Variable) or term is ANYTHING:
                raise CommandError(f"{format_term(term, {})} is not known")


def check_conditions(conditions):
    """Check the variables from left to right and return all known ones."""
    known = set()
    for condition in conditions:
        if isinstance(condition, Atom):
            known.update(condition_variables(condition))
        elif isinstance(condition, Assignment):
            require_known(expression_variables(condition.expression), known)
            known.add(condition.variable.name)
        else:
            require_known(condition_variables(condition), known)
    return known


# ---------------------------------------------------------------------------
# Commands


def parse_name(field):
    if NAME_PATTERN.fullmatch(field) and field not in KEYWORDS:
        return field
    return None


def parse_rule_number(field):
    if NUMBER_PATTERN.fullmatch(field) and 1 <= int(field) <= 9999:
        return int(field)
    return None


def parse_drop_kind(field):
    return field if field in ("rule", "never") else None


class KnowledgeBase:
    """The state of the program; every cmd_ method carries out one command."""

    def __init__(self, output):
        self.output = output
        self.arities = {}
        self.given = set()
        self.rules = {}
        self.nevers = {}
        self.next_rule = 1
        self.next_never = 1
        self.layers = {}
        self._model = None

        self.text_commands = {
            "fact": self.cmd_fact,
            "forget": self.cmd_forget,
            "rule": self.cmd_rule,
            "never": self.cmd_never,
            "ask": self.cmd_ask,
            "suppose": self.cmd_suppose,
            "count": self.cmd_count,
            "why": self.cmd_why,
        }
        self.field_commands = {
            "drop": (self.cmd_drop, [parse_drop_kind, parse_rule_number]),
            "facts": (self.cmd_facts, [parse_name]),
            "rules": (self.cmd_rules, []),
            "check": (self.cmd_check, []),
            "relations": (self.cmd_relations, []),
        }

    def execute(self, line):
        word, *fields = line.split()
        if word in self.text_commands:
            if not fields:
                raise CommandError("wrong number of fields")
            parser = Parser(line, line.index(word) + len(word))
            self.text_commands[word](parser)
        elif word in self.field_commands:
            handler, field_parsers = self.field_commands[word]
            if len(fields) != len(field_parsers):
                raise CommandError("wrong number of fields")
            values = []
            for field, parse in zip(fields, field_parsers):
                value = parse(field)
                if value is None:
                    raise CommandError(f"bad field {field}")
                values.append(value)
            handler(*values)
        else:
            raise CommandError(f"unknown command {word}")

    # Helpers

    @property
    def model(self):
        if self._model is None:
            self._model = Model(self.given, dict(self.rules), self.layers)
        return self._model

    def check_relations(self, parts, may_be_new=False):
        """Check the atoms of conditions; return the relations that are new."""
        new = {}
        for atom in filter(None, map(condition_atom, parts)):
            relation = atom.relation
            arity = self.arities.get(relation, new.get(relation))
            if arity is None:
                if not may_be_new:
                    raise CommandError(f"no relation {relation}")
                new[relation] = len(atom.terms)
            elif arity != len(atom.terms):
                raise CommandError(f"{relation} has {arity} terms")
        return new

    def print_answers(self, model, conditions):
        names, answers = model.answers(conditions)
        if not answers:
            self.output.append("no")
        elif not names:
            self.output.append("yes")
        else:
            self.output.extend(format_values(names, values) for values in answers)
            self.output.append(f"{len(answers)} answers")

    # Commands with a text

    def cmd_fact(self, parser):
        atoms = parser.atoms()
        parser.expect("end")
        new_relations = self.check_relations(atoms, may_be_new=True)
        require_constants(atoms)
        self.arities.update(new_relations)
        new = {instantiate(atom, {}) for atom in atoms} - self.given
        self.given |= new
        self._model = None
        self.output.append(f"{len(new)} new facts")

    def cmd_forget(self, parser):
        atoms = parser.atoms()
        parser.expect("end")
        self.check_relations(atoms)
        gone = {
            (relation, row)
            for relation, row in self.given
            for atom in atoms
            if atom.relation == relation and match_atom(atom, row, {}) is not None
        }
        self.given -= gone
        self._model = None
        self.output.append(f"{len(gone)} facts gone")

    def cmd_rule(self, parser):
        head = parser.atom()
        parser.expect("if")
        body = parser.conditions()
        parser.expect("end")
        new_relations = self.check_relations((head, *body), may_be_new=True)
        known = check_conditions(body)
        for term in head.terms:
            if isinstance(term, Variable):
                require_known([term.name], known)
            elif term is ANYTHING:
                raise CommandError("_ is not known")
        rule = Rule(head, body)
        layers = compute_layers([*self.rules.values(), rule])
        if layers is None:
            raise CommandError(f"{head.relation} depends on its own negation")
        self.arities.update(new_relations)
        self.layers = layers
        self.rules[self.next_rule] = rule
        self._model = None
        self.output.append(f"rule {self.next_rule}")
        self.next_rule += 1

    def cmd_never(self, parser):
        conditions = parser.conditions()
        parser.expect("end")
        new_relations = self.check_relations(conditions, may_be_new=True)
        check_conditions(conditions)
        self.arities.update(new_relations)
        self.nevers[self.next_never] = conditions
        self.output.append(f"never {self.next_never}")
        self.next_never += 1

    def cmd_ask(self, parser):
        conditions = parser.conditions()
        parser.expect("end")
        self.check_relations(conditions)
        check_conditions(conditions)
        self.print_answers(self.model, conditions)

    def cmd_suppose(self, parser):
        atoms = parser.atoms()
        parser.expect("then")
        conditions = parser.conditions()
        parser.expect("end")
        self.check_relations(atoms + conditions)
        require_constants(atoms)
        check_conditions(conditions)
        given = self.given | {instantiate(atom, {}) for atom in atoms}
        self.print_answers(Model(given, self.rules, self.layers), conditions)

    def cmd_count(self, parser):
        conditions = parser.conditions()
        parser.expect("by")
        group_names = [variable.name for variable in parser.variables()]
        parser.expect("end")
        self.check_relations(conditions)
        require_known(group_names, check_conditions(conditions))
        names, answers = self.model.answers(conditions)
        places = [names.index(name) for name in group_names]
        groups = Counter(tuple(values[p] for p in places) for values in answers)
        for values in sorted(groups, key=values_key):
            self.output.append(f"{format_values(group_names, values)}: {groups[values]}")
        self.output.append(f"{len(groups)} groups")

    def cmd_why(self, parser):
        atom = parser.atom()
        parser.expect("end")
        self.check_relations([atom])
        require_constants([atom])
        fact = instantiate(atom, {})
        if fact in self.model.store:
            self.output.extend(self.model.proof(fact))
        else:
            self.output.append("no")

    # Commands with fields

    def cmd_drop(self, kind, number):
        entries = self.rules if kind == "rule" else self.nevers
        if number not in entries:
            raise CommandError(f"no {kind} {number}")
        del entries[number]
        if kind == "rule":
            self.layers = compute_layers(list(self.rules.values()))
            self._model = None

    def cmd_facts(self, relation):
        if relation not in self.arities:
            raise CommandError(f"no relation {relation}")
        model = self.model
        rows = sorted(model.store.rows(relation), key=values_key)
        for row in rows:
            mark = ", given" if (relation, row) in model.given else ""
            self.output.append(format_atom(Atom(relation, row)) + mark)
        self.output.append(f"{len(rows)} facts")

    def cmd_rules(self):
        if not self.rules and not self.nevers:
            self.output.append("no rules")
        for number, rule in sorted(self.rules.items()):
            body = format_conditions(rule.body)
            self.output.append(f"rule {number}: {format_atom(rule.head)} if {body}")
        for number, conditions in sorted(self.nevers.items()):
            self.output.append(f"never {number}: {format_conditions(conditions)}")

    def cmd_check(self):
        model = self.model
        if not self.nevers:
            self.output.append("nothing to check")
        for number, conditions in sorted(self.nevers.items()):
            names, answers = model.answers(conditions)
            if not answers:
                self.output.append(f"never {number}: holds")
            elif not names:
                self.output.append(f"never {number}: broken")
            else:
                for values in answers:
                    self.output.append(f"never {number}: {format_values(names, values)}")

    def cmd_relations(self):
        model = self.model
        if not self.arities:
            self.output.append("no relations")
        given = Counter(relation for relation, _ in model.given)
        total = Counter(relation for relation, _ in model.store.facts)
        for relation, arity in sorted(self.arities.items()):
            derived = total[relation] - given[relation]
            self.output.append(
                f"{relation}/{arity}: {given[relation]} given, {derived} derived, "
                f"layer {self.layers.get(relation, 0)}"
            )


def run(text):
    """Carry out all commands of the input and return the lines of the output."""
    output = []
    knowledge = KnowledgeBase(output)
    for number, line in enumerate(text.split("\n"), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            knowledge.execute(line)
        except CommandError as error:
            output.append(f"line {number}: {error}")
    return output


def main():
    sys.setrecursionlimit(20000)  # expressions can be nested deeply
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
