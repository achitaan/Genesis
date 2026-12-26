"""Reagent: balances chemical reactions and plans syntheses in exact fractions.

Substances are identified by their formula text everywhere. All quantities are
Fractions, which print as p or p/q in lowest terms.
"""

import math
import re
import sys
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

SYMBOL_PATTERN = re.compile(r"[A-Z][a-z]?")
NAME_PATTERN = re.compile(r"[a-z][a-z0-9]*")
QUANTITY_PATTERN = re.compile(r"[0-9]+(\.[0-9]+|/0*[1-9][0-9]*)?")
FORMULA_TOKEN = re.compile(
    r"(?P<symbol>[A-Z][a-z]?)(?P<count>[1-9][0-9]*)?"
    r"|(?P<open>\()"
    r"|\)(?P<group_count>[1-9][0-9]*)?"
)


class CommandError(Exception):
    """A problem that rejects the current command."""


def require(condition, problem="syntax"):
    if not condition:
        raise CommandError(problem)


# ------------------------------------------------------------------ parsing


def parse_formula(text):
    """Return the number of atoms of each element, in order of appearance."""
    levels = [Counter()]  # the innermost open parenthesis is last
    at = 0
    while at < len(text):
        match = FORMULA_TOKEN.match(text, at)
        require(match)
        at = match.end()
        if match["symbol"]:
            levels[-1][match["symbol"]] += int(match["count"] or 1)
        elif match["open"]:
            levels.append(Counter())
        else:
            require(len(levels) > 1 and levels[-1])
            count = int(match["group_count"] or 1)
            for symbol, atoms in levels.pop().items():
                levels[-1][symbol] += atoms * count
    require(len(levels) == 1 and levels[0])
    return levels[0]


def parse_quantity(text):
    require(QUANTITY_PATTERN.fullmatch(text))
    quantity = Fraction(text)
    require(quantity > 0)
    return quantity


def parse_name(text):
    require(NAME_PATTERN.fullmatch(text))
    return text


def parse_side(words):
    """Parse "F + F ..." into a list of formula texts."""
    require(len(words) % 2 == 1 and all(word == "+" for word in words[1::2]))
    formulas = words[::2]
    for formula in formulas:
        parse_formula(formula)
    return formulas


# ---------------------------------------------------------------- reactions


@dataclass
class Reaction:
    name: str
    reactants: dict  # formula -> coefficient, in written order
    products: dict

    def __str__(self):
        def side(terms):
            return " + ".join(f if n == 1 else f"{n} {f}" for f, n in terms.items())

        return f"{self.name}: {side(self.reactants)} -> {side(self.products)}"


def reduce_rows(rows, width):
    """Bring a matrix to reduced row echelon form; return its pivot columns."""
    pivots = []
    for column in range(width):
        top = len(pivots)
        chosen = next((r for r in range(top, len(rows)) if rows[r][column]), None)
        if chosen is None:
            continue
        rows[top], rows[chosen] = rows[chosen], rows[top]
        pivot = rows[top][column]
        rows[top] = [value / pivot for value in rows[top]]
        for r, row in enumerate(rows):
            if r != top and row[column]:
                factor = row[column]
                rows[r] = [a - factor * b for a, b in zip(row, rows[top])]
        pivots.append(column)
    return pivots


def balance(reactants, products):
    """Return the smallest positive integer coefficients, reactants first."""
    signed = [(1, parse_formula(f)) for f in reactants]
    signed += [(-1, parse_formula(f)) for f in products]
    elements = dict.fromkeys(symbol for _, atoms in signed for symbol in atoms)
    rows = [
        [Fraction(sign * atoms[element]) for sign, atoms in signed]
        for element in elements
    ]
    pivots = reduce_rows(rows, len(signed))
    free = [column for column in range(len(signed)) if column not in pivots]
    require(len(free) <= 1, "ambiguous")
    require(free, "impossible")

    # Every solution is a multiple of the one whose free coefficient is 1.
    solution = [Fraction(1)] * len(signed)
    for row, column in zip(rows, pivots):
        solution[column] = -row[free[0]]
    require(all(value > 0 for value in solution), "impossible")
    scale = math.lcm(*(value.denominator for value in solution))
    integers = [int(value * scale) for value in solution]
    divisor = math.gcd(*integers)
    return [value // divisor for value in integers]


# ---------------------------------------------------------------- synthesis


class Planner:
    """Works out a "make" on its own copy of the stock."""

    def __init__(self, reactions, stock):
        self.stock = Counter(stock)
        self.steps = []  # (reaction name, extent) in completion order
        self.producing = set()  # substances being produced up the chain
        self.producers = {}  # substance -> reactions that yield it
        for reaction in reactions:
            for formula in reaction.products:
                self.producers.setdefault(formula, []).append(reaction)

    def obtain(self, formula, quantity):
        """Take a quantity out of stock, producing whatever is missing.

        On failure the stock and steps are left for the caller to restore.
        """
        withdrawn = min(self.stock[formula], quantity)
        self.stock[formula] -= withdrawn
        missing = quantity - withdrawn
        if not missing:
            return
        require(formula not in self.producing, f"cycle {formula}")
        require(formula in self.producers, f"short {formula}")

        self.producing.add(formula)
        try:
            self._produce(formula, missing)
        finally:
            self.producing.remove(formula)

    def _produce(self, formula, missing):
        """Use the first reaction that works; if none does, raise the first error."""
        first_error = None
        for reaction in self.producers[formula]:
            stock, step_count = self.stock.copy(), len(self.steps)
            try:
                self._react(reaction, formula, missing)
                return
            except CommandError as error:
                first_error = first_error or error
                self.stock = stock
                del self.steps[step_count:]
        raise first_error

    def _react(self, reaction, formula, missing):
        extent = missing / reaction.products[formula]
        for reactant, coefficient in reaction.reactants.items():
            self.obtain(reactant, coefficient * extent)
        for product, coefficient in reaction.products.items():
            if product != formula:
                self.stock[product] += coefficient * extent
        self.steps.append((reaction.name, extent))


# ---------------------------------------------------------------- workbench


class Workbench:
    """The state, with one method per command. Each returns the lines to print."""

    def __init__(self):
        self.masses = {}  # element -> atomic mass
        self.reactions = {}  # name -> Reaction, in definition order
        self.stock = Counter()  # formula -> moles
        self.commands = {
            "atom": self.atom,
            "mass": self.mass,
            "react": self.react,
            "add": self.add,
            "run": self.run,
            "make": self.make,
            "stock": self.show_stock,
        }

    def execute(self, line):
        keyword, *arguments = [word for word in line.split(" ") if word]
        require(keyword in self.commands)
        return self.commands[keyword](arguments)

    def check_elements(self, formulas):
        for formula in formulas:
            for symbol in SYMBOL_PATTERN.findall(formula):
                require(symbol in self.masses, f"unknown {symbol}")

    def molar_mass(self, formula):
        atoms = parse_formula(formula)
        return sum(self.masses[symbol] * count for symbol, count in atoms.items())

    def atom(self, arguments):
        require(len(arguments) == 2)
        symbol, mass = arguments
        require(SYMBOL_PATTERN.fullmatch(symbol))
        mass = parse_quantity(mass)
        require(symbol not in self.masses, f"duplicate {symbol}")
        self.masses[symbol] = mass
        return []

    def mass(self, arguments):
        require(len(arguments) == 1)
        formula = arguments[0]
        parse_formula(formula)
        self.check_elements([formula])
        return [f"{formula} {self.molar_mass(formula)}"]

    def react(self, arguments):
        require(len(arguments) >= 4 and arguments.count("->") == 1)
        name = parse_name(arguments[0])
        arrow = arguments.index("->")
        reactants = parse_side(arguments[1:arrow])
        products = parse_side(arguments[arrow + 1 :])

        require(name not in self.reactions, f"duplicate {name}")
        formulas = reactants + products
        self.check_elements(formulas)
        seen = set()
        for formula in formulas:
            require(formula not in seen, f"duplicate {formula}")
            seen.add(formula)
        coefficients = balance(reactants, products)
        reaction = Reaction(
            name,
            dict(zip(reactants, coefficients)),
            dict(zip(products, coefficients[len(reactants) :])),
        )
        self.reactions[name] = reaction
        return [str(reaction)]

    def add(self, arguments):
        require(len(arguments) == 3 and arguments[2] in ("mol", "g"))
        formula, quantity, unit = arguments
        parse_formula(formula)
        quantity = parse_quantity(quantity)
        self.check_elements([formula])
        if unit == "g":
            quantity /= self.molar_mass(formula)
        self.stock[formula] += quantity
        return []

    def run(self, arguments):
        require(len(arguments) in (1, 2))
        name = parse_name(arguments[0])
        extent = parse_quantity(arguments[1]) if len(arguments) == 2 else None
        require(name in self.reactions, f"unknown {name}")

        reaction = self.reactions[name]
        available = {
            formula: Fraction(self.stock[formula]) / coefficient
            for formula, coefficient in reaction.reactants.items()
        }
        limiting = min(available, key=available.get)  # the earliest on ties
        if extent is None:
            extent = available[limiting]
        require(0 < extent <= available[limiting], f"short {limiting}")
        for formula, coefficient in reaction.reactants.items():
            self.stock[formula] -= coefficient * extent
        for formula, coefficient in reaction.products.items():
            self.stock[formula] += coefficient * extent
        return [f"ran {name} {extent} limit {limiting}"]

    def make(self, arguments):
        require(len(arguments) == 2)
        formula = arguments[0]
        parse_formula(formula)
        quantity = parse_quantity(arguments[1])
        self.check_elements([formula])

        planner = Planner(self.reactions.values(), self.stock)
        planner.obtain(formula, quantity)
        planner.stock[formula] += quantity
        self.stock = planner.stock
        lines = [
            f"step {number}: {name} {extent}"
            for number, (name, extent) in enumerate(planner.steps, 1)
        ]
        return lines + [f"made {formula} {quantity}"]

    def show_stock(self, arguments):
        require(not arguments)
        lines = []
        total = Fraction(0)
        for formula, moles in sorted(self.stock.items()):
            if moles:
                grams = moles * self.molar_mass(formula)
                total += grams
                lines.append(f"{formula} {moles} mol {grams} g")
        return lines + [f"total {total} g"]


def main():
    sys.set_int_max_str_digits(0)  # quantities are unbounded
    sys.setrecursionlimit(1_000_000)  # synthesis chains may be long
    bench = Workbench()
    for line in sys.stdin.read().split("\n"):
        if not line.strip(" "):
            continue
        try:
            for output in bench.execute(line):
                print(output)
        except CommandError as error:
            print(f"error {error}")


if __name__ == "__main__":
    main()
