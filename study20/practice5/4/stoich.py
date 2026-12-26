#!/usr/bin/env python3
"""Chemical formulas: molar mass, composition, equation balancing and yields.

    mass FORMULA
    composition FORMULA
    balance A + B -> C + D
    yield GRAMS SPECIES of A + B -> C          mass of every other species
    limiting A=GRAMS B=GRAMS : A + B -> C
    define SYMBOL MASS                         add a pseudo element such as Ph
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from math import gcd, lcm

ATOMIC_MASS = {
    "H": 1.008, "He": 4.0026, "Li": 6.94, "B": 10.81, "C": 12.011,
    "N": 14.007, "O": 15.999, "F": 18.998, "Na": 22.990, "Mg": 24.305,
    "Al": 26.982, "Si": 28.085, "P": 30.974, "S": 32.06, "Cl": 35.45,
    "K": 39.098, "Ca": 40.078, "Cr": 51.996, "Mn": 54.938, "Fe": 55.845,
    "Cu": 63.546, "Zn": 65.38, "Br": 79.904, "Ag": 107.87, "I": 126.90,
    "Ba": 137.33, "Pb": 207.2,
}

PIECE = re.compile(r"([A-Z][a-z]?)|(\d+)|([(\[])|([)\]])")


class ChemistryError(Exception):
    pass


class FormulaParser:
    """Recursive descent over element symbols, counts, brackets and hydrates."""

    def __init__(self, table: dict[str, float]):
        self.table = table

    def parse(self, formula: str) -> Counter:
        total = Counter()
        for part in formula.split("."):
            number = re.match(r"\d*", part)[0]
            body = part[len(number):]
            if not body:
                raise ChemistryError(f"empty formula part in {formula!r}")
            atoms = self._group(self._lex(body), formula)
            if not atoms:
                raise ChemistryError(f"no atoms in {formula!r}")
            for symbol, n in atoms.items():
                total[symbol] += n * int(number or 1)
        return total

    def _lex(self, text: str) -> list[re.Match]:
        tokens, pos = [], 0
        while pos < len(text):
            match = PIECE.match(text, pos)
            if not match:
                raise ChemistryError(f"unexpected {text[pos]!r} in {text}")
            tokens.append(match)
            pos = match.end()
        tokens.reverse()
        return tokens

    def _group(self, tokens: list[re.Match], formula: str, closer: str = "") -> Counter:
        atoms = Counter()
        while tokens:
            token = tokens.pop()
            symbol, number, opening, closing = token.groups()
            if symbol:
                if symbol not in self.table:
                    raise ChemistryError(f"unknown element {symbol}")
                atoms[symbol] += self._count(tokens)
            elif opening:
                inner = self._group(tokens, formula, ")" if opening == "(" else "]")
                times = self._count(tokens)
                for element, n in inner.items():
                    atoms[element] += n * times
            elif closing:
                if closing != closer:
                    raise ChemistryError(f"mismatched bracket in {formula}")
                return atoms
            else:
                raise ChemistryError(f"stray number {number} in {formula}")
        if closer:
            raise ChemistryError(f"unclosed bracket in {formula}")
        return atoms

    def _count(self, tokens: list[re.Match]) -> int:
        if tokens and tokens[-1][2]:
            value = int(tokens.pop()[2])
            if value == 0:
                raise ChemistryError("a subscript of zero makes no sense")
            return value
        return 1


@dataclass(frozen=True)
class Reaction:
    reactants: tuple[str, ...]
    products: tuple[str, ...]
    coefficients: tuple[int, ...]

    @property
    def species(self) -> tuple[str, ...]:
        return self.reactants + self.products

    def amount(self, name: str) -> int:
        if name not in self.species:
            raise ChemistryError(f"{name} does not appear in the equation")
        return self.coefficients[self.species.index(name)]

    def __str__(self) -> str:
        terms = [
            f"{c} {s}" if c != 1 else s
            for c, s in zip(self.coefficients, self.species)
        ]
        split = len(self.reactants)
        return f"{' + '.join(terms[:split])} -> {' + '.join(terms[split:])}"


def reduced_rows(matrix: list[list[Fraction]]) -> tuple[list[list[Fraction]], list[int]]:
    """Gauss-Jordan elimination; returns the rows and the pivot columns."""
    rows = [row[:] for row in matrix]
    pivots: list[int] = []
    for column in range(len(rows[0])):
        top = len(pivots)
        found = next((r for r in range(top, len(rows)) if rows[r][column]), None)
        if found is None:
            continue
        rows[top], rows[found] = rows[found], rows[top]
        lead = rows[top][column]
        rows[top] = [value / lead for value in rows[top]]
        for r, row in enumerate(rows):
            if r != top and row[column]:
                factor = row[column]
                rows[r] = [a - factor * b for a, b in zip(row, rows[top])]
        pivots.append(column)
    return rows, pivots


class Lab:
    def __init__(self):
        self.masses = dict(ATOMIC_MASS)
        self.parser = FormulaParser(self.masses)

    def molar_mass(self, formula: str) -> float:
        return sum(self.masses[s] * n for s, n in self.parser.parse(formula).items())

    def balance(self, equation: str) -> Reaction:
        left, arrow, right = equation.partition("->")
        if not arrow:
            raise ChemistryError("an equation needs '->'")
        reactants = tuple(t.strip() for t in left.split("+"))
        products = tuple(t.strip() for t in right.split("+"))
        species = reactants + products
        if not all(species):
            raise ChemistryError("missing species next to '+' or '->'")
        atoms = [self.parser.parse(s) for s in species]
        elements = sorted(set().union(*atoms))
        matrix = [
            [Fraction(a[e] if i < len(reactants) else -a[e]) for i, a in enumerate(atoms)]
            for e in elements
        ]
        rows, pivots = reduced_rows(matrix)
        free = [c for c in range(len(species)) if c not in pivots]
        if not free:
            raise ChemistryError("equation cannot be balanced")
        if len(free) > 1:
            raise ChemistryError("equation has several independent balancings")
        solution = [Fraction(0)] * len(species)
        solution[free[0]] = Fraction(1)
        for row, column in zip(rows, pivots):
            solution[column] = -row[free[0]]
        if any(value <= 0 for value in solution):
            raise ChemistryError("balancing needs a zero or negative coefficient")
        scale = lcm(*(v.denominator for v in solution))
        whole = [int(v * scale) for v in solution]
        divisor = gcd(*whole)
        return Reaction(reactants, products, tuple(n // divisor for n in whole))

    def cmd_mass(self, text: str):
        formula = text.strip()
        print(f"M({formula}) = {self.molar_mass(formula):.3f} g/mol")

    def cmd_composition(self, text: str):
        formula = text.strip()
        total = self.molar_mass(formula)
        atoms = self.parser.parse(formula)
        parts = [
            f"{s} {100 * self.masses[s] * n / total:.2f}%" for s, n in sorted(atoms.items())
        ]
        print(f"{formula}: {', '.join(parts)}")

    def cmd_balance(self, text: str):
        print(self.balance(text))

    def cmd_yield(self, text: str):
        match = re.fullmatch(r"(\S+)\s+(\S+)\s+of\s+(.+)", text.strip())
        if not match:
            raise ChemistryError("usage: yield GRAMS SPECIES of EQUATION")
        grams = positive(match[1])
        given = match[2]
        reaction = self.balance(match[3])
        moles = grams / self.molar_mass(given) / reaction.amount(given)
        print(f"from {grams:g} g of {given}: {reaction}")
        for name, coefficient in zip(reaction.species, reaction.coefficients):
            if name != given:
                role = "needs" if name in reaction.reactants else "gives"
                print(f"  {role} {moles * coefficient * self.molar_mass(name):.3f} g {name}")

    def cmd_limiting(self, text: str):
        stock_text, colon, equation = text.partition(":")
        if not colon:
            raise ChemistryError("usage: limiting A=G B=G : EQUATION")
        reaction = self.balance(equation)
        stock = {}
        for item in stock_text.split():
            name, eq, grams = item.partition("=")
            if not eq or name not in reaction.reactants:
                raise ChemistryError(f"expected REACTANT=GRAMS, got {item!r}")
            stock[name] = positive(grams)
        if missing := [r for r in reaction.reactants if r not in stock]:
            raise ChemistryError(f"no quantity for {', '.join(missing)}")
        extents = {
            name: grams / self.molar_mass(name) / reaction.amount(name)
            for name, grams in stock.items()
        }
        limit = min(extents, key=extents.get)
        print(f"limiting reagent: {limit}")
        for name in reaction.reactants:
            used = extents[limit] * reaction.amount(name) * self.molar_mass(name)
            if name != limit:
                print(f"  {name} left over: {stock[name] - used:.3f} g")
        for name in reaction.products:
            made = extents[limit] * reaction.amount(name) * self.molar_mass(name)
            print(f"  {name} formed: {made:.3f} g")

    def cmd_define(self, text: str):
        match text.split():
            case [symbol, mass] if re.fullmatch(r"[A-Z][a-z]?", symbol):
                if symbol in self.masses:
                    raise ChemistryError(f"{symbol} is already defined")
                self.masses[symbol] = positive(mass)
                print(f"defined {symbol} = {self.masses[symbol]:g}")
            case _:
                raise ChemistryError("usage: define SYMBOL MASS")


def positive(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise ChemistryError(f"not a number: {text!r}") from None
    if not 0 < value < float("inf"):
        raise ChemistryError(f"expected a positive quantity, got {text}")
    return value


def main():
    lab = Lab()
    for number, line in enumerate(sys.stdin, 1):
        command, _, rest = line.strip().partition(" ")
        if not command or command.startswith("#"):
            continue
        action = getattr(lab, "cmd_" + command, None)
        try:
            if action is None:
                raise ChemistryError(f"unknown command {command!r}")
            action(rest)
        except ChemistryError as err:
            print(f"line {number}: {err}")


if __name__ == "__main__":
    main()
