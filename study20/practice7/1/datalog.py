"""Datalog with negation, comparisons and aggregates.

    edge(a, b).                               a fact
    path(X, Z) :- path(X, Y), edge(Y, Z).     a rule
    alone(X) :- node(X), not edge(X, _).      stratified negation
    big(X) :- size(X, N), N >= 10.            comparisons
    degree(X, count(Y)) :- edge(X, Y).        distinct count, sum, min or max per group
    ?- path(a, X), X != b.                    a query

The whole program is checked and evaluated bottom-up, stratum by stratum, with
semi-naive iteration; then the queries are answered in order.
"""

import operator
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, replace
from typing import Any, Iterable, Iterator

COMPARE = {"=": operator.eq, "!=": operator.ne, "<": operator.lt,
           "<=": operator.le, ">": operator.gt, ">=": operator.ge}
AGGREGATES = {"count": lambda values: len(set(values)), "sum": sum, "min": min, "max": max}

Constant = int | str
Bindings = dict[str, Constant]
Row = tuple[Constant, ...]


class DatalogError(Exception):
    pass


@dataclass(frozen=True)
class Variable:
    name: str


@dataclass(frozen=True)
class Aggregate:
    function: str
    variable: Variable


Term = Constant | Variable | Aggregate


@dataclass(frozen=True)
class Literal:
    predicate: str          # a comparison operator for built-in tests
    terms: tuple[Term, ...]
    negated: bool = False

    @property
    def is_test(self) -> bool:
        return self.predicate in COMPARE

    def variables(self) -> set[str]:
        return {t.name for t in self.terms if isinstance(t, Variable)}


@dataclass(frozen=True)
class Rule:
    head: Literal
    body: tuple[Literal, ...]
    line: int

    @property
    def aggregate(self) -> bool:
        return any(isinstance(t, Aggregate) for t in self.head.terms)


# ---------------------------------------------------------------- parsing

TOKEN = re.compile(r"""\s+|%[^\n]*|(?P<int>-?\d+)|(?P<var>[A-Z_]\w*)|(?P<name>[a-z]\w*)
                       |"(?P<string>[^"\n]*)"|(?P<op>:-|\?-|!=|<=|>=|[=<>(),.])""", re.X)


class Parser:
    def __init__(self, text: str) -> None:
        self.tokens: list[tuple[str, str, int]] = []
        position, line = 0, 1
        while position < len(text):
            match = TOKEN.match(text, position)
            if match is None:
                self.tokens.append(("bad", text[position], line))
                position += 1
                continue
            if match.lastgroup:
                self.tokens.append((match.lastgroup, match[match.lastgroup], line))
            line += match[0].count("\n")
            position = match.end()
        self.tokens.append(("end", "end of input", line))
        self.index = 0
        self.anonymous = 0

    def next(self) -> tuple[str, str, int]:
        token = self.tokens[self.index]
        self.index += token[0] != "end"
        return token

    def accept(self, value: str) -> bool:
        kind, text, _ = self.tokens[self.index]
        found = text == value and kind in ("op", "name")
        self.index += found
        return found

    def expect(self, value: str) -> None:
        if not self.accept(value):
            _, text, line = self.tokens[self.index]
            raise DatalogError(f"line {line}: expected {value!r}, found {text!r}")

    def statements(self) -> Iterator[Rule | list[Literal] | DatalogError]:
        """Yield rules, queries (lists of literals) and syntax errors."""
        while self.tokens[self.index][0] != "end":
            line = self.tokens[self.index][2]
            try:
                if self.accept("?-"):
                    statement = self.body()
                else:
                    head = self.atom(in_head=True)
                    statement = Rule(head, tuple(self.body()) if self.accept(":-") else (), line)
                self.expect(".")
                yield statement
            except DatalogError as exc:
                # Skip to the end of the statement, unless its full stop was the offender.
                while self.tokens[self.index - 1][:2] != ("op", ".") and self.next()[0] != "end":
                    pass
                yield exc

    def body(self) -> list[Literal]:
        literals = [self.literal()]
        while self.accept(","):
            literals.append(self.literal())
        return literals

    def literal(self) -> Literal:
        if self.accept("not"):
            return replace(self.atom(), negated=True)
        following = self.tokens[min(self.index + 1, len(self.tokens) - 1)][1]
        if following not in COMPARE:
            return self.atom()
        left, (_, op, _), right = self.term(), self.next(), self.term()
        return Literal(op, (left, right))

    def atom(self, in_head: bool = False) -> Literal:
        kind, name, line = self.next()
        if kind != "name":
            raise DatalogError(f"line {line}: expected a predicate, found {name!r}")
        terms: list[Term] = []
        if self.accept("("):
            terms.append(self.term(in_head))
            while self.accept(","):
                terms.append(self.term(in_head))
            self.expect(")")
        return Literal(name, tuple(terms))

    def term(self, in_head: bool = False) -> Term:
        kind, text, line = self.next()
        if kind == "int":
            return int(text)
        if kind == "var":
            if text == "_":
                self.anonymous += 1
                text = f"_{self.anonymous}"
            return Variable(text)
        if in_head and text in AGGREGATES and self.accept("("):
            inner = self.term()
            self.expect(")")
            if not isinstance(inner, Variable):
                raise DatalogError(f"line {line}: {text} needs a variable")
            return Aggregate(text, inner)
        if kind in ("name", "string"):
            return text
        raise DatalogError(f"line {line}: expected a term, found {text!r}")


# --------------------------------------------------------------- analysis

def arrange(body: Iterable[Literal]) -> list[Literal]:
    """Order a body so that tests and negations run once their variables are bound."""
    waiting, bound, ordered = list(body), set(), []
    while waiting:
        for literal in waiting:
            free = literal.variables() - bound
            if literal.is_test and literal.predicate == "=" and len(free) == 1 and len(set(literal.terms)) == 2:
                break                       # X = value binds X
            if literal.negated:
                free = {name for name in free if not name.startswith("_")}
            if not free:
                break
        else:
            literal = next((w for w in waiting if not w.negated and not w.is_test), None)
            if literal is None:
                names = sorted(set().union(*(w.variables() for w in waiting)) - bound)
                raise DatalogError(f"{', '.join(names)} is not bound by a positive literal")
        waiting.remove(literal)
        ordered.append(literal)
        if not literal.negated:
            bound |= literal.variables()
    return ordered


def check(rule: Rule) -> Rule:
    try:
        body = arrange(rule.body)
        bound = set().union(*(b.variables() for b in body if not b.negated))
        wanted = {t.variable.name for t in rule.head.terms if isinstance(t, Aggregate)}
        if missing := sorted((wanted | rule.head.variables()) - bound):
            raise DatalogError(f"{', '.join(missing)} appears only in the head")
    except DatalogError as exc:
        raise DatalogError(f"line {rule.line}: {exc}") from None
    return Rule(rule.head, tuple(body), rule.line)


def stratify(rules: list[Rule]) -> dict[str, int]:
    """Give each derived predicate a stratum above everything it negates."""
    stratum = {rule.head.predicate: 0 for rule in rules}
    changed = True
    while changed:
        changed = False
        for rule in rules:
            head = rule.head.predicate
            for literal in rule.body:
                if literal.predicate in stratum:
                    lowest = stratum[literal.predicate] + (literal.negated or rule.aggregate)
                    if lowest > stratum[head]:
                        stratum[head] = lowest
                        changed = True
            if stratum[head] > len(stratum):
                raise DatalogError(f"{head} depends on its own negation or aggregate")
    return stratum


# ------------------------------------------------------------- evaluation

class Database:
    def __init__(self) -> None:
        self.relations: dict[str, dict[Row, None]] = defaultdict(dict)    # insertion-ordered sets
        self.indexes: dict[tuple[str, tuple[int, ...]], dict[Row, list[Row]]] = {}

    def add(self, predicate: str, row: Row) -> bool:
        if row in self.relations[predicate]:
            return False
        self.relations[predicate][row] = None
        for (name, columns), index in self.indexes.items():
            if name == predicate and len(row) > max(columns):
                index[tuple(row[c] for c in columns)].append(row)
        return True

    def lookup(self, predicate: str, columns: tuple[int, ...], key: Row) -> Iterable[Row]:
        """Rows with the given values in the given columns."""
        if not columns:
            return list(self.relations[predicate])
        if (predicate, columns) not in self.indexes:
            index = self.indexes[predicate, columns] = defaultdict(list)
            for row in self.relations[predicate]:
                index[tuple(row[c] for c in columns)].append(row)
        return list(self.indexes[predicate, columns].get(key, ()))

    def matches(self, literal: Literal, env: Bindings, rows: Iterable[Row] | None = None) -> Iterator[Bindings]:
        """Extend `env` in every way that makes `literal` true."""
        values = [env.get(t.name) if isinstance(t, Variable) else t for t in literal.terms]
        if rows is None:
            columns = tuple(i for i, value in enumerate(values) if value is not None)
            rows = self.lookup(literal.predicate, columns, tuple(values[i] for i in columns))
        for row in rows:
            extended = dict(env)
            for term, value, actual in zip(literal.terms, values, row):
                if value is None:
                    value = extended.setdefault(term.name, actual)
                if value != actual:
                    break
            else:
                yield extended

    def join(self, body: tuple[Literal, ...], env: Bindings, focus: int = -1,
             delta: Iterable[Row] = (), at: int = 0) -> Iterator[Bindings]:
        """Solve a body; the literal at `focus` ranges over `delta` only."""
        if at == len(body):
            yield env
            return
        literal = body[at]
        if literal.is_test:
            found = self.test(literal, env)
        elif literal.negated:
            found = [env] if next(self.matches(literal, env), None) is None else []
        else:
            found = self.matches(literal, env, delta if at == focus else None)
        for extended in found:
            yield from self.join(body, extended, focus, delta, at + 1)

    @staticmethod
    def test(literal: Literal, env: Bindings) -> list[Bindings]:
        left, right = (env.get(t.name) if isinstance(t, Variable) else t for t in literal.terms)
        if left is None or right is None:
            free = next(t for t in literal.terms if isinstance(t, Variable) and t.name not in env)
            return [{**env, free.name: left if right is None else right}]
        if type(left) is not type(right):
            return [env] if literal.predicate == "!=" else []     # numbers never compare with names
        return [env] if COMPARE[literal.predicate](left, right) else []

    def run(self, rules: list[Rule]) -> int:
        """Bring one stratum to its fixpoint and return the number of rounds."""
        for rule in rules:
            if rule.aggregate:
                self.aggregate(rule)
        plain = [rule for rule in rules if not rule.aggregate]
        own = {rule.head.predicate for rule in plain}
        delta: dict[str, list[Row]] = defaultdict(list)
        for rule in plain:
            self.derive(rule, self.join(rule.body, {}), delta)
        rounds = 1
        while delta:
            previous, delta = delta, defaultdict(list)
            rounds += 1
            for rule in plain:
                for focus, literal in enumerate(rule.body):
                    if literal.predicate in own and not literal.negated:
                        rows = previous.get(literal.predicate, [])
                        self.derive(rule, self.join(rule.body, {}, focus, rows), delta)
        return rounds

    def derive(self, rule: Rule, solutions: Iterator[Bindings], delta: dict[str, list[Row]]) -> None:
        for env in list(solutions):
            row = tuple(env[t.name] if isinstance(t, Variable) else t for t in rule.head.terms)
            if self.add(rule.head.predicate, row):
                delta[rule.head.predicate].append(row)

    def aggregate(self, rule: Rule) -> None:
        groups: dict[Row, list[Bindings]] = defaultdict(list)
        for env in self.join(rule.body, {}):
            key = tuple(env[t.name] if isinstance(t, Variable) else t
                        for t in rule.head.terms if not isinstance(t, Aggregate))
            groups[key].append(env)
        for key, members in groups.items():
            plain, row = iter(key), []
            for term in rule.head.terms:
                if isinstance(term, Aggregate):
                    column = [env[term.variable.name] for env in members]
                    if term.function != "count" and not all(isinstance(v, int) for v in column):
                        raise DatalogError(f"line {rule.line}: {term.function} needs numbers")
                    row.append(AGGREGATES[term.function](column))
                else:
                    row.append(next(plain))
            self.add(rule.head.predicate, tuple(row))


def sort_key(row: Iterable[Any]) -> list[tuple[bool, Any]]:
    return [(isinstance(value, str), value) for value in row]


def answer(database: Database, query: list[Literal]) -> Iterator[str]:
    body = arrange(query)
    names = [t.name for literal in query for t in literal.terms
             if isinstance(t, Variable) and not t.name.startswith("_") and not literal.negated]
    names = list(dict.fromkeys(names))
    rows = {tuple(env[name] for name in names) for env in database.join(tuple(body), {})}
    if not names:
        yield "yes" if rows else "no"
        return
    for row in sorted(rows, key=sort_key):
        yield ", ".join(f"{name} = {value}" for name, value in zip(names, row))
    yield f"{len(rows)} answer(s)"


def check_arity(literals: Iterable[Literal], arity: dict[str, int], line: int) -> None:
    for literal in literals:
        if not literal.is_test and arity.setdefault(literal.predicate, len(literal.terms)) != len(literal.terms):
            raise DatalogError(f"line {line}: {literal.predicate} was used with "
                               f"{arity[literal.predicate]} argument(s) before")


def main() -> None:
    rules: list[Rule] = []
    queries: list[tuple[str, list[Literal]]] = []
    arity: dict[str, int] = {}
    parser = Parser(sys.stdin.read())
    start = 0
    for item in parser.statements():
        source = " ".join(text for _, text, _ in parser.tokens[start:parser.index])
        source = re.sub(r"(?<=\() | (?=[(),.])", "", source)
        start = parser.index
        try:
            if isinstance(item, DatalogError):
                raise item
            if isinstance(item, Rule):
                check_arity((item.head, *item.body), arity, item.line)
                rules.append(check(item))
            else:
                queries.append((source, item))
        except DatalogError as exc:
            print(f"error: {exc}")

    database = Database()
    try:
        strata = stratify(rules)
        for level in sorted(set(strata.values())):
            layer = [rule for rule in rules if strata[rule.head.predicate] == level]
            rounds = database.run(layer)
            names = sorted({rule.head.predicate for rule in layer})
            sizes = ", ".join(f"{name}={len(database.relations[name])}" for name in names)
            print(f"stratum {level}: {sizes} ({rounds} round(s))")
    except DatalogError as exc:
        print(f"cannot evaluate: {exc}")
        return

    for source, query in queries:
        print(source)
        try:
            for literal in query:
                if not literal.is_test and literal.predicate not in strata:
                    raise DatalogError(f"nothing defines {literal.predicate}")
                if arity.get(literal.predicate, len(literal.terms)) != len(literal.terms):
                    raise DatalogError(f"{literal.predicate} has {arity[literal.predicate]} argument(s)")
            for line in answer(database, query):
                print(f"  {line}")
        except DatalogError as exc:
            print(f"  error: {exc}")


if __name__ == "__main__":
    main()
