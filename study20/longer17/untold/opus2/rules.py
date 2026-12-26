#!/usr/bin/env python3
"""Keep facts and rules and answer questions about everything that follows from them.

Reads commands from standard input and prints the answers.  The program has these layers:

  * tokens and parser: text of a command -> syntax tree (Atom, Not, Compare, Assign)
  * checks:            relations and known variables of a text
  * FactStore, solve:  indexed facts and the search for all ways to make conditions hold
  * Model:             everything that follows from given facts and rules, and why
  * KnowledgeBase:     the state that is kept between commands
  * Interpreter:       the command lines and the printed output
"""

import re
import sys
from dataclasses import dataclass

MAX_NUMBER = 999999
MAX_DERIVED = 2000
MAX_RULE_NUMBER = 9999
RESERVED = {"if", "not", "is", "mod", "then", "by"}

NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]*")
VARIABLE_PATTERN = re.compile(r"[A-Z][A-Za-z0-9_]*")
NUMBER_PATTERN = re.compile(r"[0-9]+")
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_]+|!=|<=|>=|[(),=<>+\-*/]")


class CommandError(Exception):
    """A mistake in the current command; its text is the message to print."""


def is_name(word):
    return NAME_PATTERN.fullmatch(word) is not None and word not in RESERVED


# ---------------------------------------------------------------- syntax tree
# Values are ints (numbers) and strs (names).


@dataclass(frozen=True)
class Constant:
    value: object


@dataclass(frozen=True)
class Variable:
    name: str


@dataclass(frozen=True)
class Wildcard:
    """The word _ which fits everything."""


@dataclass(frozen=True)
class Operation:
    operator: str
    left: object
    right: object


@dataclass(frozen=True)
class Atom:
    """An atom; used as a condition it holds for every fact that it fits."""

    relation: str
    terms: tuple


@dataclass(frozen=True)
class Not:
    atom: Atom


@dataclass(frozen=True)
class Compare:
    operator: str
    left: object
    right: object


@dataclass(frozen=True)
class Assign:
    variable: Variable
    expression: object


@dataclass(frozen=True)
class Rule:
    number: int
    head: Atom
    conditions: tuple


def variables_in(node):
    """Yield the names of all variables of a term, expression or condition, as they stand."""
    if isinstance(node, Variable):
        yield node.name
    elif isinstance(node, Atom):
        for term in node.terms:
            yield from variables_in(term)
    elif isinstance(node, Not):
        yield from variables_in(node.atom)
    elif isinstance(node, (Operation, Compare)):
        yield from variables_in(node.left)
        yield from variables_in(node.right)
    elif isinstance(node, Assign):
        yield node.variable.name
        yield from variables_in(node.expression)


def distinct_variables(conditions):
    """The variables of the conditions in the order in which they first occur."""
    return list(dict.fromkeys(name for cond in conditions for name in variables_in(cond)))


def atoms_in(conditions):
    """All atoms of the conditions, also those behind a not."""
    for cond in conditions:
        if isinstance(cond, Atom):
            yield cond
        elif isinstance(cond, Not):
            yield cond.atom


# ---------------------------------------------------------------- tokens


@dataclass(frozen=True)
class Token:
    kind: str  # "name", "variable", "number", "end", or the text of a symbol or reserved word
    text: str
    column: int


def word_kind(word, column):
    if word in RESERVED or word == "_":
        return word
    if NAME_PATTERN.fullmatch(word):
        return "name"
    if VARIABLE_PATTERN.fullmatch(word):
        return "variable"
    if NUMBER_PATTERN.fullmatch(word):
        if int(word) > MAX_NUMBER:
            raise CommandError(f"column {column}: number too large")
        return "number"
    raise CommandError(f"column {column}: bad word {word}")


def tokenize(line, start):
    """Cut the line from index start on into tokens; the last one has the kind "end"."""
    tokens = []
    end = len(line.rstrip(" "))
    position = start
    while position < end:
        if line[position] == " ":
            position += 1
            continue
        column = position + 1
        match = TOKEN_PATTERN.match(line, position)
        if match is None:
            raise CommandError(f"column {column}: unexpected character {line[position]}")
        text = match.group()
        kind = word_kind(text, column) if text[0].isalnum() or text[0] == "_" else text
        tokens.append(Token(kind, text, column))
        position = match.end()
    tokens.append(Token("end", "end", end + 1))
    return tokens


# ---------------------------------------------------------------- parser

COMPARISONS = ("=", "!=", "<", "<=", ">", ">=")
SUM_OPERATORS = ("+", "-")
PRODUCT_OPERATORS = ("*", "/", "mod")


class Parser:
    """Recursive descent; every choice depends on the next token only, so that the first
    token that fits nowhere is the one that is reported."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    @property
    def kind(self):
        return self.tokens[self.position].kind

    def advance(self):
        token = self.tokens[self.position]
        self.position += 1
        return token

    def fail(self):
        token = self.tokens[self.position]
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def expect(self, kind):
        if self.kind != kind:
            self.fail()
        return self.advance()

    def list_of(self, parse_item):
        items = [parse_item()]
        while self.kind == ",":
            self.advance()
            items.append(parse_item())
        return tuple(items)

    def atoms(self):
        return self.list_of(self.atom)

    def conditions(self):
        return self.list_of(self.condition)

    def variables(self):
        return self.list_of(self.variable)

    def variable(self):
        return Variable(self.expect("variable").text)

    def atom(self):
        return self.atom_after(self.expect("name").text)

    def atom_after(self, relation):
        terms = ()
        if self.kind == "(":
            self.advance()
            terms = self.list_of(self.term)
            self.expect(")")
        return Atom(relation, terms)

    def term(self):
        if self.kind == "_":
            self.advance()
            return Wildcard()
        return self.plain_term()

    def plain_term(self):
        """A term that is not _."""
        if self.kind == "name":
            return Constant(self.advance().text)
        if self.kind == "variable":
            return self.variable()
        return self.signed_number()

    def signed_number(self):
        sign = 1
        if self.kind == "-":
            self.advance()
            sign = -1
        return Constant(sign * int(self.expect("number").text))

    def condition(self):
        if self.kind == "not":
            self.advance()
            return Not(self.atom())
        if self.kind == "name":
            name = self.advance().text
            if self.kind not in COMPARISONS:
                return self.atom_after(name)
            left = Constant(name)
        else:
            left = self.plain_term()
            if isinstance(left, Variable) and self.kind == "is":
                self.advance()
                return Assign(left, self.expression())
        if self.kind not in COMPARISONS:
            self.fail()
        operator = self.advance().text
        return Compare(operator, left, self.plain_term())

    def expression(self):
        return self.operations(SUM_OPERATORS, self.product)

    def product(self):
        return self.operations(PRODUCT_OPERATORS, self.operand)

    def operations(self, operators, parse_operand):
        left = parse_operand()
        while self.kind in operators:
            operator = self.advance().text
            left = Operation(operator, left, parse_operand())
        return left

    def operand(self):
        if self.kind == "(":
            self.advance()
            inner = self.expression()
            self.expect(")")
            return inner
        if self.kind == "variable":
            return self.variable()
        return self.signed_number()


# ---------------------------------------------------------------- printing


def format_term(term, values):
    if isinstance(term, Wildcard):
        return "_"
    if isinstance(term, Variable):
        return str(values.get(term.name, term.name))
    return str(term.value)


def format_expression(node, values):
    if not isinstance(node, Operation):
        return format_term(node, values)
    left = format_expression(node.left, values)
    right = format_expression(node.right, values)
    if rank(node.left) < rank(node):
        left = f"({left})"
    if rank(node.right) <= rank(node):
        right = f"({right})"
    return f"{left} {node.operator} {right}"


def rank(node):
    """How tightly the outermost operator of an expression binds."""
    if not isinstance(node, Operation):
        return 3
    return 2 if node.operator in PRODUCT_OPERATORS else 1


def format_atom(atom, values):
    return format_fact((atom.relation, [format_term(term, values) for term in atom.terms]))


def format_fact(fact):
    relation, terms = fact
    return f"{relation}({', '.join(map(str, terms))})" if terms else relation


def format_condition(cond, values):
    """The condition in its standard form, with values in place of the variables that have one."""
    if isinstance(cond, Atom):
        return format_atom(cond, values)
    if isinstance(cond, Not):
        return "not " + format_atom(cond.atom, values)
    if isinstance(cond, Compare):
        left, right = format_term(cond.left, values), format_term(cond.right, values)
        return f"{left} {cond.operator} {right}"
    expression = format_expression(cond.expression, values)
    return f"{format_term(cond.variable, values)} is {expression}"


def format_conditions(conditions):
    return ", ".join(format_condition(cond, {}) for cond in conditions)


def format_answer(names, answer):
    return ", ".join(f"{name} = {value}" for name, value in zip(names, answer))


# ---------------------------------------------------------------- values


def value_key(value):
    """Sort key: all numbers by size, then all names in ASCII order."""
    return (1, 0, value) if isinstance(value, str) else (0, value, "")


def values_key(values):
    return tuple(map(value_key, values))


def term_value(term, env):
    return env[term.name] if isinstance(term, Variable) else term.value


def evaluate(node, env):
    """The value of an expression, or None if a step of the calculation is impossible."""
    if not isinstance(node, Operation):
        return term_value(node, env)
    left = evaluate(node.left, env)
    right = evaluate(node.right, env)
    if not isinstance(left, int) or not isinstance(right, int):
        return None
    if node.operator == "+":
        result = left + right
    elif node.operator == "-":
        result = left - right
    elif node.operator == "*":
        result = left * right
    elif right == 0:
        return None
    elif node.operator == "/":
        result = left // right
    else:
        result = left % right
    return result if abs(result) <= MAX_NUMBER else None


def compare(operator, left, right):
    if operator == "=":
        return left == right
    if operator == "!=":
        return left != right
    left, right = value_key(left), value_key(right)
    if operator == "<":
        return left < right
    if operator == "<=":
        return left <= right
    if operator == ">":
        return left > right
    return left >= right


# ---------------------------------------------------------------- facts and matching
# A fact is a pair (relation, tuple of values).


class FactStore:
    """A set of facts with indexes, built when needed, on any choice of term positions."""

    def __init__(self, facts=()):
        self.by_relation = {}
        self.indexes = {}  # relation -> {positions -> {values there -> [terms]}}
        for fact in facts:
            self.add(fact)

    def __contains__(self, fact):
        return fact[1] in self.by_relation.get(fact[0], ())

    def add(self, fact):
        relation, terms = fact
        known = self.by_relation.setdefault(relation, {})
        if terms in known:
            return
        known[terms] = True
        for positions, index in self.indexes.get(relation, {}).items():
            index.setdefault(tuple(terms[i] for i in positions), []).append(terms)

    def relation(self, relation):
        """All facts of the relation, as a collection of term tuples."""
        return self.by_relation.get(relation, {})

    def lookup(self, relation, positions, values):
        """The term tuples of the relation that have these values at these positions."""
        indexes = self.indexes.setdefault(relation, {})
        index = indexes.get(positions)
        if index is None:
            index = indexes[positions] = {}
            for terms in self.relation(relation):
                index.setdefault(tuple(terms[i] for i in positions), []).append(terms)
        return index.get(values, ())


def fitting_terms(atom, env, store):
    """Term tuples of the store that agree with the constants and known variables of the atom.

    Also returns the open variables as pairs (position, name); a variable that stands twice
    there still has to be compared.
    """
    positions, values, open_variables = [], [], []
    for position, term in enumerate(atom.terms):
        if isinstance(term, Constant):
            positions.append(position)
            values.append(term.value)
        elif isinstance(term, Variable):
            if term.name in env:
                positions.append(position)
                values.append(env[term.name])
            else:
                open_variables.append((position, term.name))
    return store.lookup(atom.relation, tuple(positions), tuple(values)), open_variables


def bind(terms, open_variables):
    """The values that the open variables get from a fact, or None if they contradict."""
    bindings = {}
    for position, name in open_variables:
        value = terms[position]
        if bindings.setdefault(name, value) != value:
            return None
    return bindings


def match_atom(atom, env, store, usable=None):
    """Yield every different extension of env with which the atom fits a (usable) fact."""
    candidates, open_variables = fitting_terms(atom, env, store)
    if usable is not None:
        candidates = [terms for terms in candidates if usable((atom.relation, terms))]
    if not open_variables:
        if candidates:
            yield env
        return
    # Only a _ can make two facts give the same values.
    seen = set() if any(isinstance(term, Wildcard) for term in atom.terms) else None
    for terms in candidates:
        bindings = bind(terms, open_variables)
        if bindings is None:
            continue
        if seen is not None:
            key = tuple(bindings.values())
            if key in seen:
                continue
            seen.add(key)
        yield {**env, **bindings}


def solve(conditions, env, facts, model_facts=None, usable=None, first=0):
    """Yield all extensions of env with which the conditions from index first on hold.

    Atoms are looked up in facts, negated ones in model_facts (the same store if not given).
    If usable is given, atoms may only fit facts for which it is true.
    """
    if first == len(conditions):
        yield env
        return
    if model_facts is None:
        model_facts = facts
    cond = conditions[first]
    if isinstance(cond, Atom):
        for extended in match_atom(cond, env, facts, usable):
            yield from solve(conditions, extended, facts, model_facts, usable, first + 1)
        return
    if isinstance(cond, Not):
        holds = not fitting_terms(cond.atom, env, model_facts)[0]
    elif isinstance(cond, Compare):
        left, right = term_value(cond.left, env), term_value(cond.right, env)
        holds = compare(cond.operator, left, right)
    else:
        value = evaluate(cond.expression, env)
        holds = value is not None and env.get(cond.variable.name, value) == value
        env = {**env, cond.variable.name: value}
    if holds:
        yield from solve(conditions, env, facts, model_facts, usable, first + 1)


def solve_with_new(conditions, facts, new_facts, model_facts):
    """Yield the solutions in which at least one atom fits a new fact (maybe repeatedly)."""
    for index, cond in enumerate(conditions):
        if isinstance(cond, Atom) and new_facts.relation(cond.relation):
            others = conditions[:index] + conditions[index + 1:]
            for env in match_atom(cond, {}, new_facts):
                yield from solve(others, env, facts, model_facts)


def fact_from(atom, env):
    return atom.relation, tuple(term_value(term, env) for term in atom.terms)


# ---------------------------------------------------------------- layers


def compute_layers(relations, rules):
    """Map every relation to its layer, or return None if a relation needs its own negation."""
    layers = dict.fromkeys(relations, 0)
    for rule in rules:
        layers[rule.head.relation] = 1
    highest_possible = len(layers)
    changed = True
    while changed:
        changed = False
        for rule in rules:
            needed = layers[rule.head.relation]
            for cond in rule.conditions:
                if isinstance(cond, Atom):
                    needed = max(needed, layers[cond.relation])
                elif isinstance(cond, Not):
                    needed = max(needed, layers[cond.atom.relation] + 1)
            if needed > layers[rule.head.relation]:
                if needed > highest_possible:
                    return None
                layers[rule.head.relation] = needed
                changed = True
    return layers


# ---------------------------------------------------------------- model


class Model:
    """All facts that follow from given facts and rules."""

    def __init__(self, given, rules, layers):
        self.given = given
        self.rules = rules
        self.layers = layers
        self.facts = FactStore(given)
        self.derived_count = 0
        self._heights = None
        for layer in sorted({layers[rule.head.relation] for rule in rules}):
            self._derive([rule for rule in rules if layers[rule.head.relation] == layer])

    def _derive(self, rules):
        """Add everything that follows from the rules of one layer."""
        new = self._consequences(rules, self.facts, None)
        while new:
            for fact in new:
                self.facts.add(fact)
            self.derived_count += len(new)
            new = self._consequences(rules, self.facts, FactStore(new))

    def _consequences(self, rules, facts, new_facts):
        """Facts not among facts that follow in one step, using at least one new fact.

        With new_facts None, everything that follows in one step is found.
        """
        found = {}
        for rule in rules:
            if new_facts is None:
                solutions = solve(rule.conditions, {}, facts, self.facts)
            else:
                solutions = solve_with_new(rule.conditions, facts, new_facts, self.facts)
            for env in solutions:
                fact = fact_from(rule.head, env)
                if fact not in facts and fact not in found:
                    found[fact] = True
                    if self.derived_count + len(found) > MAX_DERIVED and facts is self.facts:
                        raise CommandError("too many facts")
        return found

    def answers(self, conditions):
        """The variables of the conditions and the sorted list of all different answers."""
        names = distinct_variables(conditions)
        answers = set()
        for env in solve(conditions, {}, self.facts):
            answers.add(tuple(env[name] for name in names))
            if not names:
                break
        return names, sorted(answers, key=values_key)

    def heights(self):
        """Map every fact to the height of its lowest proof."""
        if self._heights is None:
            heights = dict.fromkeys(self.given, 0)
            reached = FactStore(self.given)
            height = 1
            new = self._consequences(self.rules, reached, None)
            while new:
                for fact in new:
                    heights[fact] = height
                    reached.add(fact)
                height += 1
                new = self._consequences(self.rules, reached, FactStore(new))
            self._heights = heights
        return self._heights

    def best_way(self, fact):
        """The rule, the values and the facts for its atoms that prove a derived fact."""
        heights = self.heights()

        def usable(other):
            return heights[other] < heights[fact]

        for rule in self.rules:
            if rule.head.relation != fact[0]:
                continue
            env = next(match_atom(rule.head, {}, FactStore([fact])), None)
            if env is None:
                continue
            names = distinct_variables(rule.conditions)
            best = min(
                solve(rule.conditions, env, self.facts, usable=usable),
                key=lambda solution: values_key(solution[name] for name in names),
                default=None,
            )
            if best is not None:
                return rule, best, self._first_facts(rule, best, usable)
        raise AssertionError(f"no way to derive {format_fact(fact)}")

    def _first_facts(self, rule, env, usable):
        """For every condition the first usable fact that it fits, None if it is no atom."""
        chosen = []
        for cond in rule.conditions:
            if not isinstance(cond, Atom):
                chosen.append(None)
                continue
            candidates, _ = fitting_terms(cond, env, self.facts)
            facts = [(cond.relation, terms) for terms in candidates]
            chosen.append(min(filter(usable, facts), key=lambda fact: values_key(fact[1])))
        return chosen

    def proof(self, fact):
        """The lines of the proof of a fact that is in the model."""
        lines = []
        proved = set()
        waiting = [(0, fact, None)]  # indentation, fact or None, text if there is no fact
        while waiting:
            depth, fact, text = waiting.pop()
            indent = "  " * depth
            if fact is None:
                lines.append(indent + text)
            elif fact in self.given:
                lines.append(f"{indent}{format_fact(fact)}, given")
            elif fact in proved:
                lines.append(f"{indent}{format_fact(fact)}, see above")
            else:
                proved.add(fact)
                rule, env, facts = self.best_way(fact)
                lines.append(f"{indent}{format_fact(fact)}, by rule {rule.number}")
                steps = [
                    (depth + 1, used, None if used else format_condition(cond, env))
                    for cond, used in zip(rule.conditions, facts)
                ]
                waiting.extend(reversed(steps))
        return lines


# ---------------------------------------------------------------- knowledge base


class KnowledgeBase:
    """The relations, given facts, rules and nevers, and the model that belongs to them."""

    def __init__(self):
        self.relations = {}  # name -> number of terms
        self.given = {}  # used as an ordered set
        self.rules = {}  # number -> Rule
        self.nevers = {}  # number -> conditions
        self.last_rule = 0
        self.last_never = 0
        self._model = None

    def check_relations(self, atoms, may_be_new=False):
        """Check the atoms from left to right; return the relations that are new."""
        new = {}
        for atom in atoms:
            count = self.relations.get(atom.relation, new.get(atom.relation))
            if count is None:
                if not may_be_new:
                    raise CommandError(f"no relation {atom.relation}")
                new[atom.relation] = len(atom.terms)
            elif count != len(atom.terms):
                raise CommandError(f"{atom.relation} has {count} terms")
        return new

    def model(self):
        if self._model is None:
            self._model = self._build_model(self.given)
        return self._model

    def model_with(self, extra_facts):
        """The model as it would be with some more given facts."""
        return self._build_model({**self.given, **dict.fromkeys(extra_facts)})

    def _build_model(self, given):
        rules = list(self.rules.values())
        return Model(given, rules, compute_layers(self.relations, rules))

    def add_facts(self, facts, new_relations):
        self.relations.update(new_relations)
        before = len(self.given)
        self.given.update(dict.fromkeys(facts))
        self._model = None
        return len(self.given) - before

    def forget(self, atoms):
        store = FactStore(self.given)
        gone = set()
        for atom in atoms:
            candidates, open_variables = fitting_terms(atom, {}, store)
            for terms in candidates:
                if bind(terms, open_variables) is not None:
                    gone.add((atom.relation, terms))
        for fact in gone:
            del self.given[fact]
        self._model = None
        return len(gone)

    def add_rule(self, head, conditions, new_relations):
        relations = {**self.relations, **new_relations}
        rule = Rule(self.last_rule + 1, head, conditions)
        if compute_layers(relations, [*self.rules.values(), rule]) is None:
            raise CommandError(f"{head.relation} depends on its own negation")
        self.relations = relations
        self.last_rule = rule.number
        self.rules[rule.number] = rule
        self._model = None
        return rule.number

    def add_never(self, conditions, new_relations):
        self.relations.update(new_relations)
        self.last_never += 1
        self.nevers[self.last_never] = conditions
        self._model = None
        return self.last_never

    def drop(self, kind, number):
        table = self.rules if kind == "rule" else self.nevers
        if number not in table:
            raise CommandError(f"no {kind} {number}")
        del table[number]
        self._model = None


# ---------------------------------------------------------------- known variables


def require_known(nodes, known):
    """Check that the terms, expressions or atoms have only known variables and no _."""
    for node in nodes:
        if isinstance(node, Atom):
            require_known(node.terms, known)
        elif isinstance(node, Wildcard):
            raise CommandError("_ is not known")
        else:
            for name in variables_in(node):
                if name not in known:
                    raise CommandError(f"{name} is not known")


def check_conditions(conditions):
    """Check the variables of the conditions from left to right; return the known ones."""
    known = set()
    for cond in conditions:
        if isinstance(cond, Atom):
            known.update(variables_in(cond))
        elif isinstance(cond, Not):
            terms = cond.atom.terms
            require_known([term for term in terms if not isinstance(term, Wildcard)], known)
        elif isinstance(cond, Compare):
            require_known([cond.left, cond.right], known)
        else:
            require_known([cond.expression], known)
            known.add(cond.variable.name)
    return known


# ---------------------------------------------------------------- commands


def number_field(field):
    if NUMBER_PATTERN.fullmatch(field) and 1 <= int(field) <= MAX_RULE_NUMBER:
        return int(field)
    raise CommandError(f"bad field {field}")


def relation_field(field):
    if is_name(field):
        return field
    raise CommandError(f"bad field {field}")


def drop_kind_field(field):
    if field in ("rule", "never"):
        return field
    raise CommandError(f"bad field {field}")


class Interpreter:
    """Carries out command lines; every command method returns the lines to print."""

    def __init__(self):
        self.base = KnowledgeBase()
        self.text_commands = {
            "fact": self.fact,
            "forget": self.forget,
            "rule": self.rule,
            "never": self.never,
            "ask": self.ask,
            "suppose": self.suppose,
            "count": self.count,
            "why": self.why,
        }
        self.field_commands = {
            "drop": (self.drop, (drop_kind_field, number_field)),
            "facts": (self.facts, (relation_field,)),
            "rules": (self.list_rules, ()),
            "check": (self.check, ()),
            "relations": (self.list_relations, ()),
        }

    def execute(self, line):
        fields = line.split()
        word, arguments = fields[0], fields[1:]
        if word in self.text_commands:
            if not arguments:
                raise CommandError("wrong number of fields")
            parser = Parser(tokenize(line, line.index(word) + len(word)))
            return self.text_commands[word](parser)
        if word in self.field_commands:
            command, readers = self.field_commands[word]
            if len(arguments) != len(readers):
                raise CommandError("wrong number of fields")
            return command(*[read(field) for read, field in zip(readers, arguments)])
        raise CommandError(f"unknown command {word}")

    # Commands followed by a text

    def fact(self, parser):
        atoms = parser.atoms()
        parser.expect("end")
        new_relations = self.base.check_relations(atoms, may_be_new=True)
        require_known(atoms, ())
        count = self.base.add_facts([fact_from(atom, {}) for atom in atoms], new_relations)
        return [f"{count} new facts"]

    def forget(self, parser):
        atoms = parser.atoms()
        parser.expect("end")
        self.base.check_relations(atoms)
        return [f"{self.base.forget(atoms)} facts gone"]

    def rule(self, parser):
        head = parser.atom()
        parser.expect("if")
        conditions = parser.conditions()
        parser.expect("end")
        atoms = [head, *atoms_in(conditions)]
        new_relations = self.base.check_relations(atoms, may_be_new=True)
        require_known([head], check_conditions(conditions))
        return [f"rule {self.base.add_rule(head, conditions, new_relations)}"]

    def never(self, parser):
        conditions = parser.conditions()
        parser.expect("end")
        new_relations = self.base.check_relations(atoms_in(conditions), may_be_new=True)
        check_conditions(conditions)
        return [f"never {self.base.add_never(conditions, new_relations)}"]

    def ask(self, parser):
        conditions = parser.conditions()
        parser.expect("end")
        self.base.check_relations(atoms_in(conditions))
        check_conditions(conditions)
        return self.answer_lines(self.base.model(), conditions)

    def suppose(self, parser):
        atoms = parser.atoms()
        parser.expect("then")
        conditions = parser.conditions()
        parser.expect("end")
        self.base.check_relations([*atoms, *atoms_in(conditions)])
        require_known(atoms, ())
        check_conditions(conditions)
        model = self.base.model_with([fact_from(atom, {}) for atom in atoms])
        return self.answer_lines(model, conditions)

    @staticmethod
    def answer_lines(model, conditions):
        names, answers = model.answers(conditions)
        if not answers:
            return ["no"]
        if not names:
            return ["yes"]
        lines = [format_answer(names, answer) for answer in answers]
        return lines + [f"{len(answers)} answers"]

    def count(self, parser):
        conditions = parser.conditions()
        parser.expect("by")
        group_names = [variable.name for variable in parser.variables()]
        parser.expect("end")
        self.base.check_relations(atoms_in(conditions))
        require_known(map(Variable, group_names), check_conditions(conditions))
        names, answers = self.base.model().answers(conditions)
        positions = [names.index(name) for name in group_names]
        groups = {}
        for answer in answers:
            group = tuple(answer[position] for position in positions)
            groups[group] = groups.get(group, 0) + 1
        lines = [
            f"{format_answer(group_names, group)}: {groups[group]}"
            for group in sorted(groups, key=values_key)
        ]
        return lines + [f"{len(groups)} groups"]

    def why(self, parser):
        atom = parser.atom()
        parser.expect("end")
        self.base.check_relations([atom])
        require_known([atom], ())
        model = self.base.model()
        fact = fact_from(atom, {})
        return model.proof(fact) if fact in model.facts else ["no"]

    # Commands with fields

    def drop(self, kind, number):
        self.base.drop(kind, number)
        return []

    def facts(self, relation):
        if relation not in self.base.relations:
            raise CommandError(f"no relation {relation}")
        rows = sorted(self.base.model().facts.relation(relation), key=values_key)
        lines = []
        for terms in rows:
            fact = (relation, terms)
            lines.append(format_fact(fact) + (", given" if fact in self.base.given else ""))
        return lines + [f"{len(rows)} facts"]

    def list_rules(self):
        lines = [
            f"rule {rule.number}: {format_atom(rule.head, {})}"
            f" if {format_conditions(rule.conditions)}"
            for rule in self.base.rules.values()
        ]
        for number, conditions in self.base.nevers.items():
            lines.append(f"never {number}: {format_conditions(conditions)}")
        return lines or ["no rules"]

    def check(self):
        model = self.base.model()
        lines = []
        for number, conditions in self.base.nevers.items():
            names, answers = model.answers(conditions)
            if not answers:
                lines.append(f"never {number}: holds")
            elif not names:
                lines.append(f"never {number}: broken")
            else:
                for answer in answers:
                    lines.append(f"never {number}: {format_answer(names, answer)}")
        return lines or ["nothing to check"]

    def list_relations(self):
        model = self.base.model()
        given = dict.fromkeys(self.base.relations, 0)
        for relation, _ in self.base.given:
            given[relation] += 1
        lines = []
        for relation, count in sorted(self.base.relations.items()):
            derived = len(model.facts.relation(relation)) - given[relation]
            lines.append(
                f"{relation}/{count}: {given[relation]} given, {derived} derived,"
                f" layer {model.layers[relation]}"
            )
        return lines or ["no relations"]


def main():
    sys.setrecursionlimit(20000)  # nested parentheses and long lists of conditions
    interpreter = Interpreter()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            output = interpreter.execute(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
