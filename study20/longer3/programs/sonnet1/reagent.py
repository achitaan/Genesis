#!/usr/bin/env python3
"""reagent: balance reactions and plan syntheses in exact fractions."""
import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from math import gcd

SYMBOL_RE = re.compile(r"[A-Z][a-z]?")
COUNT_RE = re.compile(r"[1-9][0-9]*")
QUANTITY_RE = re.compile(r"[0-9]+(?:\.[0-9]+|/[0-9]+)?")
NAME_RE = re.compile(r"[a-z][a-z0-9]*")


class ReagentError(Exception):
    """The message is the E of 'error E'."""


def syntax_error():
    return ReagentError("syntax")


# ---------------------------------------------------------------- parsing

@dataclass(frozen=True)
class Formula:
    text: str
    atoms: dict      # element -> count
    symbols: tuple   # elements in order of appearance, for error reporting


def parse_formula(text):
    """Parse without recursion, so nesting depth is unlimited."""
    stack = [{}]  # one composition per open parenthesis
    symbols = []
    pos = 0

    def read_count():
        nonlocal pos
        match = COUNT_RE.match(text, pos)
        if not match:
            return 1
        pos = match.end()
        return int(match.group())

    def merge(unit, count):
        for element, amount in unit.items():
            stack[-1][element] = stack[-1].get(element, 0) + amount * count

    while pos < len(text):
        symbol = SYMBOL_RE.match(text, pos)
        if symbol:
            pos = symbol.end()
            symbols.append(symbol.group())
            merge({symbol.group(): 1}, read_count())
        elif text[pos] == "(":
            pos += 1
            stack.append({})
        elif text[pos] == ")" and len(stack) > 1 and stack[-1]:
            pos += 1
            unit = stack.pop()
            merge(unit, read_count())
        else:
            raise syntax_error()
    if len(stack) != 1 or not stack[0]:
        raise syntax_error()
    return Formula(text, stack[0], tuple(symbols))


def parse_quantity(text):
    if not QUANTITY_RE.fullmatch(text):
        raise syntax_error()
    try:
        value = Fraction(text)
    except ZeroDivisionError:
        raise syntax_error() from None
    if value <= 0:
        raise syntax_error()
    return value


def parse_name(text):
    if not NAME_RE.fullmatch(text):
        raise syntax_error()
    return text


def parse_side(words):
    """Parse 'F + F + ...' into formulas."""
    if len(words) % 2 == 0 or any(w != "+" for w in words[1::2]):
        raise syntax_error()
    return [parse_formula(w) for w in words[::2]]


# ---------------------------------------------------------------- balancing

def null_space(matrix, width):
    """Return a basis of the solutions of matrix * x = 0."""
    rows = [[Fraction(v) for v in row] for row in matrix]
    pivots = []
    for column in range(width):
        rank = len(pivots)
        pivot = next((r for r in range(rank, len(rows)) if rows[r][column]), None)
        if pivot is None:
            continue
        rows[rank], rows[pivot] = rows[pivot], rows[rank]
        rows[rank] = [v / rows[rank][column] for v in rows[rank]]
        for r, row in enumerate(rows):
            if r != rank and row[column]:
                factor = row[column]
                rows[r] = [a - factor * b for a, b in zip(row, rows[rank])]
        pivots.append(column)

    basis = []
    for free in (c for c in range(width) if c not in pivots):
        vector = [Fraction(0)] * width
        vector[free] = Fraction(1)
        for row, column in zip(rows, pivots):
            vector[column] = -row[free]
        basis.append(vector)
    return basis


def balance(reactants, products):
    """Return the smallest positive integer coefficients, in written order."""
    substances = reactants + products
    elements = sorted({e for f in substances for e in f.atoms})
    matrix = [
        [f.atoms.get(e, 0) * (1 if i < len(reactants) else -1)
         for i, f in enumerate(substances)]
        for e in elements
    ]
    basis = null_space(matrix, len(substances))
    if len(basis) >= 2:
        raise ReagentError("ambiguous")
    if not basis:
        raise ReagentError("impossible")
    vector = basis[0]
    if all(v < 0 for v in vector):
        vector = [-v for v in vector]
    if not all(v > 0 for v in vector):
        raise ReagentError("impossible")
    scale = 1
    for value in vector:
        scale = scale * value.denominator // gcd(scale, value.denominator)
    integers = [int(v * scale) for v in vector]
    divisor = gcd(*integers)
    return [v // divisor for v in integers]


@dataclass
class Reaction:
    name: str
    reactants: list  # (substance text, coefficient), in written order
    products: list

    def coefficient_of_product(self, substance):
        return dict(self.products).get(substance)

    def equation(self):
        def side(terms):
            return " + ".join(f if c == 1 else f"{c} {f}" for f, c in terms)

        return f"{side(self.reactants)} -> {side(self.products)}"


# ---------------------------------------------------------------- planning

class Stock(dict):
    """Moles by substance; only nonzero amounts are stored."""

    def amount(self, substance):
        return self.get(substance, Fraction(0))

    def change(self, substance, delta):
        total = self.amount(substance) + delta
        if total:
            self[substance] = total
        else:
            self.pop(substance, None)


class Planner:
    """One 'make' attempt, working on its own copy of the stock."""

    def __init__(self, reactions, stock):
        self.reactions = reactions
        self.stock = Stock(stock)
        self.steps = []          # (reaction name, extent), completion order
        self.producing = set()   # substances being produced up the chain

    def obtain(self, substance, quantity):
        """Withdraw `quantity` of a substance, synthesising any shortfall."""
        taken = min(self.stock.amount(substance), quantity)
        self.stock.change(substance, -taken)
        missing = quantity - taken
        if not missing:
            return
        if substance in self.producing:
            raise ReagentError(f"cycle {substance}")

        first_error = None
        self.producing.add(substance)
        try:
            for reaction in self.reactions:
                coefficient = reaction.coefficient_of_product(substance)
                if coefficient is None:
                    continue
                saved_stock, saved_steps = Stock(self.stock), len(self.steps)
                try:
                    self.perform(reaction, substance, missing / coefficient)
                    return
                except ReagentError as error:
                    self.stock = saved_stock
                    del self.steps[saved_steps:]
                    first_error = first_error or error
        finally:
            self.producing.discard(substance)
        raise first_error or ReagentError(f"short {substance}")

    def perform(self, reaction, wanted, extent):
        for reactant, coefficient in reaction.reactants:
            self.obtain(reactant, coefficient * extent)
        for product, coefficient in reaction.products:
            if product != wanted:
                self.stock.change(product, coefficient * extent)
        self.steps.append((reaction.name, extent))


# ---------------------------------------------------------------- workbench

class Workbench:
    def __init__(self):
        self.atomic_masses = {}
        self.reactions = {}   # name -> Reaction, in definition order
        self.stock = Stock()
        self.masses = {}      # substance text -> molar mass, for stocked items

    def molar_mass(self, formula):
        self.require_elements([formula])
        return sum(self.atomic_masses[e] * n for e, n in formula.atoms.items())

    def require_elements(self, formulas):
        for formula in formulas:
            for symbol in formula.symbols:
                if symbol not in self.atomic_masses:
                    raise ReagentError(f"unknown {symbol}")

    def register(self, formula):
        self.masses[formula.text] = self.molar_mass(formula)

    # Each command checks its syntax first, then returns its output lines.

    def cmd_atom(self, args):
        if len(args) != 2 or not SYMBOL_RE.fullmatch(args[0]):
            raise syntax_error()
        symbol, mass = args[0], parse_quantity(args[1])
        if symbol in self.atomic_masses:
            raise ReagentError(f"duplicate {symbol}")
        self.atomic_masses[symbol] = mass
        return []

    def cmd_mass(self, args):
        if len(args) != 1:
            raise syntax_error()
        formula = parse_formula(args[0])
        return [f"{formula.text} {self.molar_mass(formula)}"]

    def cmd_react(self, args):
        if len(args) < 4 or args.count("->") != 1:
            raise syntax_error()
        name = parse_name(args[0])
        arrow = args.index("->")
        left = parse_side(args[1:arrow])
        right = parse_side(args[arrow + 1:])
        if name in self.reactions:
            raise ReagentError(f"duplicate {name}")
        self.require_elements(left + right)
        seen = set()
        for formula in left + right:
            if formula.text in seen:
                raise ReagentError(f"duplicate {formula.text}")
            seen.add(formula.text)
        coefficients = balance(left, right)
        for formula in left + right:
            self.register(formula)
        terms = [(f.text, c) for f, c in zip(left + right, coefficients)]
        reaction = Reaction(name, terms[:len(left)], terms[len(left):])
        self.reactions[name] = reaction
        return [f"{name}: {reaction.equation()}"]

    def cmd_add(self, args):
        if len(args) != 3 or args[2] not in ("mol", "g"):
            raise syntax_error()
        formula = parse_formula(args[0])
        quantity = parse_quantity(args[1])
        mass = self.molar_mass(formula)
        self.masses[formula.text] = mass
        self.stock.change(formula.text,
                          quantity if args[2] == "mol" else quantity / mass)
        return []

    def cmd_run(self, args):
        if len(args) not in (1, 2):
            raise syntax_error()
        name = parse_name(args[0])
        requested = parse_quantity(args[1]) if len(args) == 2 else None
        if name not in self.reactions:
            raise ReagentError(f"unknown {name}")
        reaction = self.reactions[name]
        # min() keeps the earliest written reactant on ties.
        limit, coefficient = min(
            reaction.reactants,
            key=lambda term: self.stock.amount(term[0]) / term[1])
        possible = self.stock.amount(limit) / coefficient
        extent = possible if requested is None else requested
        if not possible or possible < extent:
            raise ReagentError(f"short {limit}")
        for substance, coefficient in reaction.reactants:
            self.stock.change(substance, -coefficient * extent)
        for substance, coefficient in reaction.products:
            self.stock.change(substance, coefficient * extent)
        return [f"ran {name} {extent} limit {limit}"]

    def cmd_make(self, args):
        if len(args) != 2:
            raise syntax_error()
        formula = parse_formula(args[0])
        quantity = parse_quantity(args[1])
        self.register(formula)
        planner = Planner(list(self.reactions.values()), self.stock)
        planner.obtain(formula.text, quantity)
        planner.stock.change(formula.text, quantity)
        self.stock = planner.stock
        output = [f"step {i}: {name} {extent}"
                  for i, (name, extent) in enumerate(planner.steps, 1)]
        return output + [f"made {formula.text} {quantity}"]

    def cmd_stock(self, args):
        if args:
            raise syntax_error()
        output, total = [], Fraction(0)
        for substance in sorted(self.stock):
            moles = self.stock[substance]
            grams = moles * self.masses[substance]
            total += grams
            output.append(f"{substance} {moles} mol {grams} g")
        return output + [f"total {total} g"]

    def execute(self, words):
        handler = getattr(self, f"cmd_{words[0]}", None)
        if handler is None:
            raise syntax_error()
        return handler(words[1:])


def main():
    sys.setrecursionlimit(20000)
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    bench = Workbench()
    for line in sys.stdin.read().split("\n"):
        words = [w for w in line.rstrip("\r").split(" ") if w]
        if not words:
            continue
        try:
            output = bench.execute(words)
        except ReagentError as error:
            output = [f"error {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
