#!/usr/bin/env python3
"""reagent: a chemistry workbench in exact fractions.

Layers: parsing of formulas and quantities, balancing (linear algebra), and
the Workbench, which holds atoms, reactions and stock.
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from math import gcd

NAME_PATTERN = re.compile(r"[a-z][a-z0-9]*")
SYMBOL_PATTERN = re.compile(r"[A-Z][a-z]?")
QUANTITY_PATTERN = re.compile(r"[0-9]+(\.[0-9]+|/[0-9]+)?")
FORMULA_TOKEN = re.compile(r"([A-Z][a-z]?)|(\()|(\))|([1-9][0-9]*)")


class ReagentError(Exception):
    """A rejected command; the message is the E of "error E"."""


def require(condition):
    if not condition:
        raise ReagentError("syntax")


# ---------------------------------------------------------------- parsing

@dataclass(frozen=True)
class Formula:
    text: str
    atoms: dict      # symbol -> count, in order of first appearance

    @classmethod
    def parse(cls, text):
        stack = [[]]        # per open group: list of unit compositions
        countable = False   # whether a count may follow
        position = 0
        while position < len(text):
            match = FORMULA_TOKEN.match(text, position)
            require(match)
            position = match.end()
            symbol, opening, closing, count = match.groups()
            if symbol:
                stack[-1].append(Counter({symbol: 1}))
            elif opening:
                stack.append([])
            elif closing:
                require(len(stack) > 1 and stack[-1])
                group = cls._combine(stack.pop())
                stack[-1].append(group)
            else:
                require(countable)
                unit = stack[-1][-1]
                for key in unit:
                    unit[key] *= int(count)
            countable = bool(symbol or closing)
        require(len(stack) == 1 and stack[0])
        return cls(text, cls._combine(stack[0]))

    @staticmethod
    def _combine(units):
        total = Counter()
        for unit in units:
            total.update(unit)
        return total


def parse_name(word):
    require(NAME_PATTERN.fullmatch(word))
    return word


def parse_quantity(word):
    require(QUANTITY_PATTERN.fullmatch(word))
    numerator, slash, denominator = word.partition("/")
    require(not slash or int(denominator) != 0)
    value = Fraction(word)
    require(value > 0)
    return value


def parse_side(words):
    """Parse "F + F ..." into a list of formulas."""
    require(len(words) % 2 == 1 and all(w == "+" for w in words[1::2]))
    return [Formula.parse(word) for word in words[::2]]


# ---------------------------------------------------------------- balancing

def null_space(rows, width):
    """Basis of the solutions x of rows * x = 0."""
    matrix = [[Fraction(v) for v in row] for row in rows]
    pivots = []      # pivot column of each reduced row
    for column in range(width):
        top = len(pivots)
        found = next((r for r in range(top, len(matrix))
                      if matrix[r][column]), None)
        if found is None:
            continue
        matrix[top], matrix[found] = matrix[found], matrix[top]
        lead = matrix[top][column]
        matrix[top] = [v / lead for v in matrix[top]]
        for r, row in enumerate(matrix):
            factor = row[column]
            if r != top and factor:
                matrix[r] = [a - factor * b for a, b in zip(row, matrix[top])]
        pivots.append(column)

    basis = []
    for free in (c for c in range(width) if c not in pivots):
        vector = [Fraction(0)] * width
        vector[free] = Fraction(1)
        for row, column in zip(matrix, pivots):
            vector[column] = -row[free]
        basis.append(vector)
    return basis


def smallest_integers(vector):
    scale = 1
    for value in vector:
        scale = scale * value.denominator // gcd(scale, value.denominator)
    integers = [int(value * scale) for value in vector]
    divisor = gcd(*integers)
    return [value // divisor for value in integers]


def balance(reactants, products):
    """Return the coefficients of all substances, reactants first."""
    substances = reactants + products
    elements = {symbol for s in substances for symbol in s.atoms}
    rows = [[s.atoms.get(element, 0) * (1 if i < len(reactants) else -1)
             for i, s in enumerate(substances)]
            for element in elements]
    basis = null_space(rows, len(substances))
    if len(basis) >= 2:
        raise ReagentError("ambiguous")
    if basis:
        vector = basis[0]
        if all(v < 0 for v in vector):
            vector = [-v for v in vector]
        if all(v > 0 for v in vector):
            return smallest_integers(vector)
    raise ReagentError("impossible")


@dataclass
class Reaction:
    name: str
    reactants: list     # (formula text, coefficient), in written order
    products: list

    def __str__(self):
        def side(terms):
            return " + ".join(f if c == 1 else f"{c} {f}" for f, c in terms)
        return f"{self.name}: {side(self.reactants)} -> {side(self.products)}"


# ---------------------------------------------------------------- workbench

class Workbench:
    def __init__(self):
        self.masses = {}       # element symbol -> atomic mass
        self.reactions = {}    # name -> Reaction, in definition order
        self.stock = {}        # formula text -> moles
        self.formulas = {}     # formula text -> Formula, for those in stock

    def check_elements(self, formulas):
        for formula in formulas:
            for symbol in formula.atoms:
                if symbol not in self.masses:
                    raise ReagentError(f"unknown {symbol}")

    def molar_mass(self, formula):
        return sum(self.masses[s] * n for s, n in formula.atoms.items())

    def held(self, substance):
        return self.stock.get(substance, Fraction(0))

    def change(self, substance, moles):
        self.stock[substance] = self.held(substance) + moles

    # ------------------------------------------------------------ commands

    def atom(self, symbol, mass):
        if symbol in self.masses:
            raise ReagentError(f"duplicate {symbol}")
        self.masses[symbol] = mass

    def mass(self, formula):
        self.check_elements([formula])
        print(f"{formula.text} {self.molar_mass(formula)}")

    def react(self, name, reactants, products):
        if name in self.reactions:
            raise ReagentError(f"duplicate {name}")
        substances = reactants + products
        self.check_elements(substances)
        seen = set()
        for formula in substances:
            if formula.text in seen:
                raise ReagentError(f"duplicate {formula.text}")
            seen.add(formula.text)
        coefficients = balance(reactants, products)
        terms = [(f.text, c) for f, c in zip(substances, coefficients)]
        reaction = Reaction(name, terms[:len(reactants)],
                            terms[len(reactants):])
        for formula in substances:
            self.formulas[formula.text] = formula
        self.reactions[name] = reaction
        print(reaction)

    def add(self, formula, quantity, unit):
        self.check_elements([formula])
        if unit == "g":
            quantity /= self.molar_mass(formula)
        self.formulas[formula.text] = formula
        self.change(formula.text, quantity)

    def run(self, name, extent):
        if name not in self.reactions:
            raise ReagentError(f"unknown {name}")
        reaction = self.reactions[name]
        # min() keeps the earliest of equal quotients.
        quotient, limit = min(
            ((self.held(f) / c, f) for f, c in reaction.reactants),
            key=lambda pair: pair[0])
        if extent is None:
            extent = quotient
        if quotient == 0 or quotient < extent:
            raise ReagentError(f"short {limit}")
        for substance, coefficient in reaction.reactants:
            self.change(substance, -coefficient * extent)
        for substance, coefficient in reaction.products:
            self.change(substance, coefficient * extent)
        print(f"ran {name} {extent} limit {limit}")

    def make(self, formula, quantity):
        self.check_elements([formula])
        saved = dict(self.stock)
        steps = []
        try:
            self.obtain(formula.text, quantity, set(), steps)
        except ReagentError:
            self.stock = saved
            raise
        self.formulas[formula.text] = formula
        self.change(formula.text, quantity)
        for number, (name, extent) in enumerate(steps, start=1):
            print(f"step {number}: {name} {extent}")
        print(f"made {formula.text} {quantity}")

    def obtain(self, substance, quantity, producing, steps):
        """Remove quantity of substance from stock, producing any shortfall.

        producing holds the substances being made further up the chain. On
        failure the caller is responsible for restoring stock and steps.
        """
        taken = min(self.held(substance), quantity)
        if taken:
            self.change(substance, -taken)
        missing = quantity - taken
        if not missing:
            return
        if substance in producing:
            raise ReagentError(f"cycle {substance}")

        first_error = None
        producing.add(substance)
        try:
            for reaction in self.reactions.values():
                coefficient = dict(reaction.products).get(substance)
                if coefficient is None:
                    continue
                saved_stock, saved_steps = dict(self.stock), len(steps)
                try:
                    self.perform(reaction, substance, missing / coefficient,
                                 producing, steps)
                    return
                except ReagentError as error:
                    self.stock = saved_stock
                    del steps[saved_steps:]
                    first_error = first_error or error
        finally:
            producing.discard(substance)
        raise first_error or ReagentError(f"short {substance}")

    def perform(self, reaction, target, extent, producing, steps):
        """Run one reaction for make, handing its target product over."""
        for substance, coefficient in reaction.reactants:
            self.obtain(substance, coefficient * extent, producing, steps)
        for substance, coefficient in reaction.products:
            if substance != target:
                self.change(substance, coefficient * extent)
        steps.append((reaction.name, extent))

    def list_stock(self):
        total = Fraction(0)
        for substance in sorted(self.stock):
            moles = self.stock[substance]
            if moles:
                grams = moles * self.molar_mass(self.formulas[substance])
                total += grams
                print(f"{substance} {moles} mol {grams} g")
        print(f"total {total} g")


# ---------------------------------------------------------------- commands

def execute(bench, words):
    """Check a command's syntax, then run it on the workbench."""
    verb, args = words[0], words[1:]
    if verb == "atom":
        require(len(args) == 2 and SYMBOL_PATTERN.fullmatch(args[0]))
        bench.atom(args[0], parse_quantity(args[1]))
    elif verb == "mass":
        require(len(args) == 1)
        bench.mass(Formula.parse(args[0]))
    elif verb == "react":
        require(len(args) >= 1 and args.count("->") == 1)
        name = parse_name(args[0])
        arrow = args.index("->")
        bench.react(name, parse_side(args[1:arrow]),
                    parse_side(args[arrow + 1:]))
    elif verb == "add":
        require(len(args) == 3 and args[2] in ("mol", "g"))
        bench.add(Formula.parse(args[0]), parse_quantity(args[1]), args[2])
    elif verb == "run":
        require(len(args) in (1, 2))
        name = parse_name(args[0])
        bench.run(name, parse_quantity(args[1]) if len(args) == 2 else None)
    elif verb == "make":
        require(len(args) == 2)
        bench.make(Formula.parse(args[0]), parse_quantity(args[1]))
    elif verb == "stock":
        require(not args)
        bench.list_stock()
    else:
        require(False)


def main():
    sys.setrecursionlimit(20000)
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    bench = Workbench()
    for line in sys.stdin.read().split("\n"):
        words = [word for word in line.split(" ") if word]
        if not words:
            continue
        try:
            execute(bench, words)
        except ReagentError as error:
            print(f"error {error}")


if __name__ == "__main__":
    main()
