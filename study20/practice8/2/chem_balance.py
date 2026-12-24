"""Balance chemical equations and answer simple stoichiometry questions.

Input commands, one per line ('#' starts a comment):

    mass FORMULA                     molar mass and composition by mass
    balance LHS -> RHS               smallest whole number coefficients
    yield LHS -> RHS | F=GRAMS ...   limiting reagent and product masses
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from fractions import Fraction
from functools import cached_property, lru_cache, reduce
from math import gcd, lcm
from typing import NamedTuple

ATOMIC_MASS: Mapping[str, Decimal] = {
    symbol: Decimal(mass)
    for symbol, mass in (
        pair.split(":")
        for pair in (
            "H:1.008 He:4.003 Li:6.94 C:12.011 N:14.007 O:15.999 F:18.998 "
            "Na:22.990 Mg:24.305 Al:26.982 Si:28.085 P:30.974 S:32.06 "
            "Cl:35.45 K:39.098 Ca:40.078 Cr:51.996 Mn:54.938 Fe:55.845 "
            "Cu:63.546 Zn:65.38 Ag:107.87 I:126.90 Ba:137.33 Pb:207.2"
        ).split()
    )
}

CENT = Decimal("0.01")


class ChemistryError(Exception):
    """Base class for everything the user can get wrong."""


class FormulaError(ChemistryError):
    def __init__(self, formula: str, position: int, reason: str) -> None:
        super().__init__(f"{reason} at position {position + 1} of {formula!r}")
        self.formula = formula
        self.position = position
        self.reason = reason


class BalanceError(ChemistryError):
    def __init__(self, equation: str, freedom: int) -> None:
        detail = (
            "no solution" if freedom == 0 else f"{freedom} independent solutions"
        )
        super().__init__(f"cannot balance {equation}: {detail}")
        self.freedom = freedom


class Token(NamedTuple):
    kind: str
    text: str
    position: int

    @property
    def count(self) -> int:
        return int(self.text)


TOKEN_RE = re.compile(
    r"(?P<element>[A-Z][a-z]?)|(?P<number>[1-9]\d*)|(?P<open>[(\[])|(?P<close>[)\]])"
)


def tokenize(formula: str) -> Iterator[Token]:
    position = 0
    while position < len(formula):
        if (match := TOKEN_RE.match(formula, position)) is None:
            raise FormulaError(
                formula, position, f"unexpected {formula[position]!r}"
            )
        assert match.lastgroup is not None
        yield Token(match.lastgroup, match.group(), position)
        position = match.end()


@lru_cache(maxsize=None)
def parse_formula(formula: str) -> tuple[tuple[str, int], ...]:
    """Return (element, count) pairs in order of first appearance."""
    if not formula:
        raise FormulaError(formula, 0, "empty formula")
    stack: list[Counter[str]] = [Counter()]
    brackets: list[Token] = []
    group: Counter[str] | None = None

    for token in tokenize(formula):
        if token.kind == "number":
            if group is None:
                raise FormulaError(formula, token.position, "misplaced number")
            # The group was already added once when it was closed.
            for element, count in group.items():
                stack[-1][element] += count * (token.count - 1)
            group = None
            continue
        match token:
            case Token("element", symbol, position):
                if symbol not in ATOMIC_MASS:
                    raise FormulaError(
                        formula, position, f"unknown element {symbol}"
                    )
                group = Counter({symbol: 1})
            case Token("open"):
                brackets.append(token)
                stack.append(Counter())
                group = None
                continue
            case Token("close", text, position):
                if not brackets or brackets.pop().text + text not in ("()", "[]"):
                    raise FormulaError(formula, position, "unmatched bracket")
                group = stack.pop()
                if not group:
                    raise FormulaError(formula, position, "empty group")
        stack[-1].update(group)

    if brackets:
        raise FormulaError(formula, brackets[-1].position, "unclosed bracket")
    return tuple(stack[0].items())


@dataclass(frozen=True)
class Compound:
    formula: str

    @cached_property
    def atoms(self) -> dict[str, int]:
        return dict(parse_formula(self.formula))

    @cached_property
    def molar_mass(self) -> Decimal:
        return sum(
            (ATOMIC_MASS[element] * n for element, n in self.atoms.items()),
            start=Decimal(0),
        )

    def composition(self) -> Iterator[tuple[str, int, Decimal]]:
        """Yield element, count and mass percentage, heaviest share first."""
        shares = (
            (element, n, 100 * ATOMIC_MASS[element] * n / self.molar_mass)
            for element, n in self.atoms.items()
        )
        yield from sorted(shares, key=lambda share: (-share[2], share[0]))

    def __str__(self) -> str:
        return self.formula


def null_space(matrix: Sequence[Sequence[int]], width: int) -> list[list[Fraction]]:
    """Basis of the null space, by reduction to row echelon form."""
    rows = [[Fraction(value) for value in row] for row in matrix]
    pivots: list[int] = []
    for column in range(width):
        rank = len(pivots)
        chosen = next((r for r in range(rank, len(rows)) if rows[r][column]), None)
        if chosen is None:
            continue
        rows[rank], rows[chosen] = rows[chosen], rows[rank]
        lead = rows[rank][column]
        rows[rank] = [value / lead for value in rows[rank]]
        for r, row in enumerate(rows):
            if r != rank and (factor := row[column]):
                rows[r] = [a - factor * b for a, b in zip(row, rows[rank])]
        pivots.append(column)

    basis = []
    for free in (c for c in range(width) if c not in pivots):
        vector = [Fraction(0)] * width
        vector[free] = Fraction(1)
        for row, pivot in zip(rows, pivots):
            vector[pivot] = -row[free]
        basis.append(vector)
    return basis


def smallest_integers(vector: Iterable[Fraction]) -> list[int]:
    values = list(vector)
    scale = lcm(*(value.denominator for value in values))
    whole = [int(value * scale) for value in values]
    divisor = reduce(gcd, whole)
    return [value // divisor for value in whole]


@dataclass(frozen=True)
class Equation:
    reactants: tuple[Compound, ...]
    products: tuple[Compound, ...]

    @classmethod
    def parse(cls, text: str) -> Equation:
        left, arrow, right = text.partition("->")
        if not arrow:
            raise ChemistryError(f"missing '->' in {text!r}")

        def side(part: str) -> tuple[Compound, ...]:
            return tuple(Compound(term.strip()) for term in part.split("+"))

        return cls(side(left), side(right))

    @cached_property
    def coefficients(self) -> tuple[int, ...]:
        compounds = self.reactants + self.products
        signs = [1] * len(self.reactants) + [-1] * len(self.products)
        elements = dict.fromkeys(e for c in compounds for e in c.atoms)
        matrix = [
            [sign * c.atoms.get(element, 0) for sign, c in zip(signs, compounds)]
            for element in elements
        ]
        basis = null_space(matrix, len(compounds))
        if len(basis) != 1:
            raise BalanceError(str(self), len(basis))
        numbers = smallest_integers(basis[0])
        if any(n <= 0 for n in numbers):
            raise BalanceError(str(self), 0)
        return tuple(numbers)

    def terms(self) -> Iterator[tuple[Compound, int]]:
        yield from zip(self.reactants + self.products, self.coefficients)

    def balanced(self) -> str:
        written = [f"{n} {c}" if n > 1 else str(c) for c, n in self.terms()]
        split = len(self.reactants)
        return f"{' + '.join(written[:split])} -> {' + '.join(written[split:])}"

    def __str__(self) -> str:
        return " -> ".join(
            " + ".join(map(str, side)) for side in (self.reactants, self.products)
        )


Handler = Callable[[str], Iterator[str]]
HANDLERS: dict[str, Handler] = {}


def command(name: str) -> Callable[[Handler], Handler]:
    def register(handler: Handler) -> Handler:
        HANDLERS[name] = handler
        return handler

    return register


def rounded(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@command("mass")
def show_mass(argument: str) -> Iterator[str]:
    compound = Compound(argument)
    yield f"{compound}: {rounded(compound.molar_mass)} g/mol"
    for element, count, share in compound.composition():
        yield f"  {element:<2} x{count:<3} {rounded(share):>6}%"


@command("balance")
def show_balance(argument: str) -> Iterator[str]:
    yield Equation.parse(argument).balanced()


def parse_supplies(text: str, equation: Equation) -> dict[Compound, Decimal]:
    supplies: dict[Compound, Decimal] = {}
    for item in text.split():
        formula, _, amount = item.partition("=")
        if (compound := Compound(formula)) not in equation.reactants:
            raise ChemistryError(f"{formula} is not a reactant")
        try:
            grams = Decimal(amount)
        except InvalidOperation:
            raise ChemistryError(f"bad amount {amount!r} for {formula}") from None
        if not grams.is_finite() or grams <= 0:
            raise ChemistryError(f"amount for {formula} must be positive")
        supplies[compound] = grams
    if not supplies:
        raise ChemistryError("no reactant amounts given")
    return supplies


@command("yield")
def show_yield(argument: str) -> Iterator[str]:
    text, _, amounts = argument.partition("|")
    equation = Equation.parse(text)
    supplies = parse_supplies(amounts, equation)
    needed = dict(equation.terms())

    def extent(compound: Compound) -> Decimal:
        return supplies[compound] / compound.molar_mass / needed[compound]

    limiting = min(supplies, key=extent)
    moles = extent(limiting)
    yield equation.balanced()
    yield f"  limiting reagent: {limiting}"
    for compound, grams in supplies.items():
        used = moles * needed[compound] * compound.molar_mass
        yield f"  {compound!s:<10} used {rounded(used):>9} g, left {rounded(grams - used):>9} g"
    for compound in equation.products:
        made = moles * needed[compound] * compound.molar_mass
        yield f"  {compound!s:<10} made {rounded(made):>9} g"


def main() -> None:
    failures = 0
    for number, raw in enumerate(sys.stdin, start=1):
        if not (line := raw.partition("#")[0].strip()):
            continue
        name, _, argument = line.partition(" ")
        try:
            if (handler := HANDLERS.get(name)) is None:
                known = ", ".join(sorted(HANDLERS))
                raise ChemistryError(f"unknown command {name!r} (known: {known})")
            print("\n".join(handler(argument.strip())))
        except ChemistryError as error:
            failures += 1
            print(f"line {number}: {type(error).__name__}: {error}")
    print(f"-- {failures} problem(s), {parse_formula.cache_info().currsize} formulas")


if __name__ == "__main__":
    main()
