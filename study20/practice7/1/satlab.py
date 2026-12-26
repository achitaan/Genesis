"""A propositional logic workbench.

    let NAME = formula      name a formula (used by writing its name)
    table formula           truth table
    simplify formula        negation normal form with constants folded away
    cnf formula             clauses after distribution
    assume formula          add an assumption
    prove formula           does it follow from the assumptions?
    sat formula             find a model of the formula alone
    forget                  drop all assumptions

Operators, loosest first: <-> -> | ^ & ~, with constants 0 and 1.
`prove` and `sat` use a Tseitin encoding and a DPLL solver with unit clauses.
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from itertools import product
from typing import TypeAlias

# A formula is a bool, a variable name, or a tuple (operator, operand, ...).
Formula: TypeAlias = "bool | str | tuple"
Clause: TypeAlias = "frozenset[int]"

BINARY: dict[str, tuple[int, bool, Callable[[bool, bool], bool]]] = {
    # operator: (precedence, right associative, meaning)
    "<->": (1, False, lambda a, b: a == b),
    "->": (2, True, lambda a, b: not a or b),
    "|": (3, False, lambda a, b: a or b),
    "^": (4, False, lambda a, b: a != b),
    "&": (5, False, lambda a, b: a and b),
}
TOKENS = re.compile(r"\s*(<->|->|[|^&~()01]|[A-Za-z_]\w*|\S)")
CLAUSE_LIMIT = 200


class LogicError(Exception):
    pass


def parse(text: str, names: Mapping[str, Formula]) -> Formula:
    tokens = TOKENS.findall(text)[::-1]

    def primary() -> Formula:
        if not tokens:
            raise LogicError("formula ends too early")
        token = tokens.pop()
        if token == "~":
            return ("~", primary())
        if token == "(":
            inner = binary(1)
            if not tokens or tokens.pop() != ")":
                raise LogicError("missing )")
            return inner
        if token in ("0", "1"):
            return token == "1"
        if token[0].isalpha() or token[0] == "_":
            return names.get(token, token)
        raise LogicError(f"unexpected {token!r}")

    def binary(floor: int) -> Formula:
        left = primary()
        while tokens and tokens[-1] in BINARY and BINARY[tokens[-1]][0] >= floor:
            op = tokens.pop()
            level, right_associative, _ = BINARY[op]
            left = (op, left, binary(level if right_associative else level + 1))
        return left

    formula = binary(1)
    if tokens:
        raise LogicError(f"unexpected {tokens[-1]!r}")
    return formula


def show(formula: Formula, outer: int = 0) -> str:
    match formula:
        case bool():
            return "01"[formula]
        case str():
            return formula
        case ("~", inner):
            return "~" + show(inner, 9)
        case (op, left, right):
            level, right_associative, _ = BINARY[op]
            text = (f"{show(left, level + right_associative)} {op} "
                    f"{show(right, level + (not right_associative))}")
            return f"({text})" if level < outer else text
    raise TypeError(formula)


def variables(formula: Formula) -> set[str]:
    if isinstance(formula, tuple):
        return set().union(*map(variables, formula[1:]))
    return {formula} if isinstance(formula, str) else set()


def evaluate(formula: Formula, model: Mapping[str, bool]) -> bool:
    match formula:
        case bool():
            return formula
        case str():
            return model[formula]
        case ("~", inner):
            return not evaluate(inner, model)
        case (op, left, right):
            return BINARY[op][2](evaluate(left, model), evaluate(right, model))
    raise TypeError(formula)


# ---------------------------------------------------------- normal forms

def fold(op: str, left: Formula, right: Formula) -> Formula:
    """Build a conjunction or disjunction, removing constants and repeats."""
    absorbing = op == "|"           # 1 absorbs a disjunction, 0 a conjunction
    if left is absorbing or right is absorbing:
        return absorbing
    if isinstance(left, bool) or left == right:
        return right
    if isinstance(right, bool):
        return left
    if left == ("~", right) or right == ("~", left):
        return absorbing
    return (op, left, right)


def normal(formula: Formula, positive: bool = True) -> Formula:
    """Negation normal form of the formula, or of its negation."""
    match formula:
        case bool():
            return formula is positive
        case str():
            return formula if positive else ("~", formula)
        case ("~", inner):
            return normal(inner, not positive)
        case ("&" | "|" as op, left, right):
            if not positive:
                op = "|" if op == "&" else "&"
            return fold(op, normal(left, positive), normal(right, positive))
        case ("->", left, right):
            return normal(("|", ("~", left), right), positive)
        case ("<->" | "^" as op, left, right):
            same = (op == "<->") == positive
            return fold("|",
                        fold("&", normal(left), normal(right, same)),
                        fold("&", normal(left, False), normal(right, not same)))
    raise TypeError(formula)


def distribute(formula: Formula) -> set[frozenset[str]]:
    """Clauses of a formula in negation normal form; tautologies are dropped."""
    match formula:
        case bool():
            return set() if formula else {frozenset()}
        case ("&", left, right):
            clauses = distribute(left) | distribute(right)
        case ("|", left, right):
            pairs = product(distribute(left), distribute(right))
            clauses = {a | b for a, b in pairs}
        case _:
            return {frozenset([show(formula)])}
    if len(clauses) > CLAUSE_LIMIT:
        raise LogicError(f"more than {CLAUSE_LIMIT} clauses")
    clauses = {c for c in clauses if not any("~" + literal in c for literal in c)}
    return {c for c in clauses if not any(other < c for other in clauses)}


# ---------------------------------------------------------------- solving

class Encoder:
    """Tseitin's translation: one fresh variable per compound subformula."""

    def __init__(self) -> None:
        self.numbers: dict[Formula, int] = {}
        self.clauses: list[Clause] = []

    def add(self, *literals: int) -> None:
        clause = frozenset(literals)
        if not any(-literal in clause for literal in clause):
            self.clauses.append(clause)

    def literal(self, formula: Formula) -> int:
        if isinstance(formula, tuple) and formula[0] == "~":
            return -self.literal(formula[1])
        # True == 1 in Python, but no variable is called by a number, so keys are distinct.
        if formula in self.numbers:
            return self.numbers[formula]
        if isinstance(formula, tuple):
            op, left, right = formula
            a, b = self.literal(left), self.literal(right)
            gate = self.numbers[formula] = len(self.numbers) + 1
            for x, y in product((True, False), repeat=2):
                value = BINARY[op][2](x, y)
                self.add(-a if x else a, -b if y else b, gate if value else -gate)
            return gate
        gate = self.numbers[formula] = len(self.numbers) + 1
        if isinstance(formula, bool):
            self.add(gate if formula else -gate)
        return gate

    def require(self, formula: Formula) -> None:
        self.add(self.literal(formula))


class Solver:
    def __init__(self, clauses: Iterable[Clause]) -> None:
        self.clauses = list(clauses)
        self.decisions = 0

    def solve(self) -> set[int] | None:
        return self.search(self.clauses, set())

    @staticmethod
    def assign(clauses: list[Clause], literal: int) -> list[Clause]:
        return [c - {-literal} for c in clauses if literal not in c]

    def search(self, clauses: list[Clause], chosen: set[int]) -> set[int] | None:
        # An empty clause is falsy, so it ends the loop too and is caught below.
        while unit := next((c for c in clauses if len(c) <= 1), None):
            (literal,) = unit
            chosen = chosen | {literal}
            clauses = self.assign(clauses, literal)
        if any(not c for c in clauses):
            return None
        if not clauses:
            return chosen
        counts = Counter(literal for clause in clauses for literal in clause)
        # Most frequent literal; ties go to the lowest variable, positive first.
        best = min(counts, key=lambda lit: (-counts[lit], abs(lit), lit < 0))
        self.decisions += 1
        for literal in (best, -best):
            result = self.search(self.assign(clauses, literal), chosen | {literal})
            if result is not None:
                return result
        return None


def find_model(formulas: list[Formula]) -> tuple[dict[str, bool] | None, str]:
    encoder = Encoder()
    for formula in formulas:
        encoder.require(formula)
    solver = Solver(encoder.clauses)
    literals = solver.solve()
    work = f"{len(encoder.clauses)} clauses, {solver.decisions} decisions"
    if literals is None:
        return None, work
    names = sorted(set().union(*map(variables, formulas)))
    model = {name: encoder.numbers[name] in literals for name in names}
    assert all(evaluate(formula, model) for formula in formulas)
    return model, work


# --------------------------------------------------------------- commands

class Workbench:
    def __init__(self) -> None:
        self.names: dict[str, Formula] = {}
        self.assumptions: list[Formula] = []

    def run(self, line: str) -> Iterator[str]:
        command, _, rest = line.partition(" ")
        handler = getattr(self, "do_" + command, None)
        if handler is None:
            raise LogicError(f"unknown command {command!r}")
        yield from handler(rest.strip())

    def read(self, text: str) -> Formula:
        return parse(text, self.names)

    def do_let(self, rest: str) -> Iterator[str]:
        name, equals, body = map(str.strip, rest.partition("="))
        if not equals or not re.fullmatch(r"[A-Za-z_]\w*", name):
            raise LogicError("write: let NAME = formula")
        formula = self.read(body)
        self.names[name] = formula
        yield f"{name} = {show(formula)}"

    def do_table(self, rest: str) -> Iterator[str]:
        formula = self.read(rest)
        names = sorted(variables(formula))
        if len(names) > 5:
            raise LogicError(f"{len(names)} variables are too many for a table")
        yield " ".join([*names, "|", show(formula)])
        trues = 0
        for row in product((False, True), repeat=len(names)):
            value = evaluate(formula, dict(zip(names, row)))
            trues += value
            cells = [f"{int(cell):<{len(name)}}" for name, cell in zip(names, row)]
            yield " ".join([*cells, "|", str(int(value))])
        total = 2 ** len(names)
        yield {total: "tautology", 0: "contradiction"}.get(trues, f"true in {trues} of {total} rows")

    def do_simplify(self, rest: str) -> Iterator[str]:
        yield show(normal(self.read(rest)))

    def do_cnf(self, rest: str) -> Iterator[str]:
        clauses = distribute(normal(self.read(rest)))
        def order(literal: str) -> tuple[str, bool]:
            return literal.lstrip("~"), literal.startswith("~")
        rows = [sorted(clause, key=order) for clause in clauses]
        for row in sorted(rows, key=lambda row: (len(row), [order(x) for x in row])):
            yield "(" + " | ".join(row) + ")"
        if not clauses:
            yield "no clauses: always true"

    def do_assume(self, rest: str) -> Iterator[str]:
        self.assumptions.append(self.read(rest))
        model, _ = find_model(self.assumptions)
        yield f"{len(self.assumptions)} assumption(s)" + ("" if model is not None else ", now contradictory")

    def do_forget(self, rest: str) -> Iterator[str]:
        yield f"forgot {len(self.assumptions)} assumption(s)"
        self.assumptions.clear()

    def do_prove(self, rest: str) -> Iterator[str]:
        model, work = find_model([*self.assumptions, ("~", self.read(rest))])
        if model is None:
            yield f"proved ({work})"
        else:
            yield f"does not follow ({work})"
            yield f"counterexample: {show_model(model)}"

    def do_sat(self, rest: str) -> Iterator[str]:
        model, work = find_model([self.read(rest)])
        yield f"satisfiable: {show_model(model)}" if model is not None else "unsatisfiable"
        yield f"({work})"


def show_model(model: dict[str, bool]) -> str:
    return " ".join(f"{name}={int(value)}" for name, value in model.items()) or "any"


def main() -> None:
    bench = Workbench()
    for raw in sys.stdin:
        line = raw.split("#")[0].strip()
        if not line:
            continue
        print(f"> {line}")
        try:
            for answer in bench.run(line):
                print(f"  {answer}")
        except LogicError as exc:
            print(f"  error: {exc}")


if __name__ == "__main__":
    main()
