"""reagent: a chemistry workbench working in exact fractions.

Layers, bottom up: formula and quantity parsing, reaction balancing, the
Stock of substances, the Planner that carries out "make", and the Workbench
that interprets commands.
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from math import gcd, lcm

NAME = re.compile(r"[a-z][a-z0-9]*")
SYMBOL = re.compile(r"[A-Z][a-z]?")
QUANTITY = re.compile(r"[0-9]+(\.[0-9]+|/[0-9]+)?")
FORMULA_TOKEN = re.compile(
    r"(?P<symbol>[A-Z][a-z]?)(?P<count>[1-9][0-9]*)?"
    r"|(?P<open>\()"
    r"|(?P<close>\))(?P<group_count>[1-9][0-9]*)?"
)


class CommandError(Exception):
    """A problem with a command; its text is the E of "error E"."""


def require(condition, error="syntax"):
    if not condition:
        raise CommandError(error)


# --- Parsing ----------------------------------------------------------------


@dataclass(frozen=True)
class Substance:
    """A formula; two substances are equal only if their text is."""

    formula: str
    atoms: Counter  # element -> count, in order of first appearance

    def __eq__(self, other):
        return self.formula == other.formula

    def __hash__(self):
        return hash(self.formula)


def parse_substance(text):
    open_groups = []  # the counters of the groups around the current one
    atoms = Counter()
    position = 0
    while position < len(text):
        token = FORMULA_TOKEN.match(text, position)
        require(token)
        position = token.end()
        if token["symbol"]:
            atoms[token["symbol"]] += int(token["count"] or 1)
        elif token["open"]:
            open_groups.append(atoms)
            atoms = Counter()
        else:
            require(open_groups and atoms)
            group, atoms = atoms, open_groups.pop()
            for symbol, count in group.items():
                atoms[symbol] += count * int(token["group_count"] or 1)
    require(atoms and not open_groups)
    return Substance(text, atoms)


def parse_quantity(text):
    require(QUANTITY.fullmatch(text))
    try:
        quantity = Fraction(text)
    except ZeroDivisionError:
        raise CommandError("syntax") from None
    require(quantity > 0)
    return quantity


def parse_name(text):
    require(NAME.fullmatch(text))
    return text


def parse_side(words):
    """Parse the words of "F + F ..."."""
    require(len(words) % 2 == 1 and all(word == "+" for word in words[1::2]))
    return [parse_substance(word) for word in words[::2]]


# --- Reactions --------------------------------------------------------------


@dataclass(frozen=True)
class Reaction:
    name: str
    reactants: dict[Substance, int]  # substance -> coefficient, as written
    products: dict[Substance, int]

    def __str__(self):
        sides = (
            " + ".join(s.formula if n == 1 else f"{n} {s.formula}"
                       for s, n in side.items())
            for side in (self.reactants, self.products)
        )
        return f"{self.name}: {' -> '.join(sides)}"


def balance(name, reactants, products):
    """Find the smallest positive coefficients conserving every element."""
    substances = reactants + products
    signs = [1] * len(reactants) + [-1] * len(products)
    elements = dict.fromkeys(symbol for s in substances for symbol in s.atoms)
    equations = [
        [Fraction(sign * s.atoms[symbol]) for sign, s in zip(signs, substances)]
        for symbol in elements
    ]
    pivots = reduce_rows(equations)
    free = [column for column in range(len(substances)) if column not in pivots]
    require(len(free) < 2, "ambiguous")
    require(free, "impossible")
    # The solutions are the multiples of the one with the free variable at 1.
    solution = [Fraction(1)] * len(substances)
    for row, column in enumerate(pivots):
        solution[column] = -equations[row][free[0]]
    require(all(value > 0 for value in solution), "impossible")
    scale = lcm(*(value.denominator for value in solution))
    integers = [int(value * scale) for value in solution]
    divisor = gcd(*integers)
    coefficients = [value // divisor for value in integers]
    split = len(reactants)
    return Reaction(name, dict(zip(reactants, coefficients[:split])),
                    dict(zip(products, coefficients[split:])))


def reduce_rows(matrix):
    """Bring matrix to reduced row echelon form; return its pivot columns."""
    pivots = []
    for column in range(len(matrix[0])):
        top = len(pivots)
        source = next((r for r in range(top, len(matrix)) if matrix[r][column]), None)
        if source is None:
            continue
        matrix[top], matrix[source] = matrix[source], matrix[top]
        pivot = matrix[top][column]
        matrix[top] = [value / pivot for value in matrix[top]]
        for r, row in enumerate(matrix):
            if r != top and row[column]:
                factor = row[column]
                matrix[r] = [a - factor * b for a, b in zip(row, matrix[top])]
        pivots.append(column)
    return pivots


# --- Stock and planning -----------------------------------------------------


class Stock:
    """The moles in store of each substance; only nonzero amounts are kept."""

    def __init__(self, amounts=()):
        self._amounts = dict(amounts)

    def __getitem__(self, substance):
        return self._amounts.get(substance, Fraction(0))

    def copy(self):
        return Stock(self._amounts)

    def add(self, substance, moles):
        self._amounts[substance] = self[substance] + moles

    def withdraw(self, substance, limit):
        """Remove up to limit moles; return the amount removed."""
        taken = min(self[substance], limit)
        if taken:
            self._amounts[substance] -= taken
            if not self._amounts[substance]:
                del self._amounts[substance]
        return taken

    def sorted_items(self):
        return sorted(self._amounts.items(), key=lambda item: item[0].formula)


class Planner:
    """Obtains substances from a stock, running reactions where it is short.

    It works on its own copy of the stock, available as .stock afterwards;
    .steps lists the completed reactions with their extents.
    """

    def __init__(self, stock, reactions):
        self.stock = stock.copy()
        self.steps = []
        self._producers = {}  # product -> reactions, in definition order
        for reaction in reactions:
            for product in reaction.products:
                self._producers.setdefault(product, []).append(reaction)
        self._in_production = set()

    def obtain(self, substance, quantity):
        """Take quantity out of the stock, producing whatever is missing."""
        missing = quantity - self.stock.withdraw(substance, quantity)
        if not missing:
            return
        require(substance not in self._in_production, f"cycle {substance.formula}")
        producers = self._producers.get(substance)
        require(producers, f"short {substance.formula}")
        self._in_production.add(substance)
        try:
            self._produce(substance, missing, producers)
        finally:
            self._in_production.remove(substance)

    def _produce(self, substance, missing, producers):
        """Use the first reaction that succeeds, else raise the first error."""
        first_error = None
        for reaction in producers:
            saved_stock, saved_step_count = self.stock.copy(), len(self.steps)
            try:
                self._perform(reaction, substance, missing)
                return
            except CommandError as error:
                first_error = first_error or error
                self.stock = saved_stock
                del self.steps[saved_step_count:]
        raise first_error

    def _perform(self, reaction, target, quantity):
        """Run reaction for quantity of target, which bypasses the stock."""
        extent = quantity / reaction.products[target]
        for reactant, coefficient in reaction.reactants.items():
            self.obtain(reactant, coefficient * extent)
        for product, coefficient in reaction.products.items():
            if product != target:
                self.stock.add(product, coefficient * extent)
        self.steps.append((reaction, extent))


# --- Commands ---------------------------------------------------------------


class Workbench:
    """Interprets commands; each method returns the lines to print."""

    def __init__(self):
        self._masses = {}
        self._reactions = {}
        self._stock = Stock()
        self._commands = {
            "atom": self._atom,
            "mass": self._mass,
            "react": self._react,
            "add": self._add,
            "run": self._run,
            "make": self._make,
            "stock": self._list_stock,
        }

    def execute(self, words):
        command, *arguments = words
        require(command in self._commands)
        return self._commands[command](arguments)

    def _require_known_elements(self, *substances):
        for substance in substances:
            for symbol in substance.atoms:
                require(symbol in self._masses, f"unknown {symbol}")

    def _molar_mass(self, substance):
        return sum(self._masses[symbol] * count
                   for symbol, count in substance.atoms.items())

    def _atom(self, arguments):
        require(len(arguments) == 2 and SYMBOL.fullmatch(arguments[0]))
        symbol, mass = arguments[0], parse_quantity(arguments[1])
        require(symbol not in self._masses, f"duplicate {symbol}")
        self._masses[symbol] = mass
        return []

    def _mass(self, arguments):
        require(len(arguments) == 1)
        substance = parse_substance(arguments[0])
        self._require_known_elements(substance)
        return [f"{substance.formula} {self._molar_mass(substance)}"]

    def _react(self, arguments):
        require(arguments and arguments.count("->") == 1)
        name = parse_name(arguments[0])
        arrow = arguments.index("->")
        reactants = parse_side(arguments[1:arrow])
        products = parse_side(arguments[arrow + 1:])
        require(name not in self._reactions, f"duplicate {name}")
        substances = reactants + products
        self._require_known_elements(*substances)
        seen = set()
        for substance in substances:
            require(substance not in seen, f"duplicate {substance.formula}")
            seen.add(substance)
        reaction = balance(name, reactants, products)
        self._reactions[name] = reaction
        return [str(reaction)]

    def _add(self, arguments):
        require(len(arguments) == 3 and arguments[2] in ("mol", "g"))
        substance = parse_substance(arguments[0])
        quantity = parse_quantity(arguments[1])
        self._require_known_elements(substance)
        if arguments[2] == "g":
            quantity /= self._molar_mass(substance)
        self._stock.add(substance, quantity)
        return []

    def _run(self, arguments):
        require(len(arguments) in (1, 2))
        name = parse_name(arguments[0])
        requested = parse_quantity(arguments[1]) if len(arguments) == 2 else None
        require(name in self._reactions, f"unknown {name}")
        reaction = self._reactions[name]
        # min keeps the earliest written reactant on ties.
        possible, limiting = min(
            ((self._stock[s] / n, s) for s, n in reaction.reactants.items()),
            key=lambda pair: pair[0],
        )
        extent = possible if requested is None else requested
        require(possible and possible >= extent, f"short {limiting.formula}")
        for substance, coefficient in reaction.reactants.items():
            self._stock.withdraw(substance, coefficient * extent)
        for substance, coefficient in reaction.products.items():
            self._stock.add(substance, coefficient * extent)
        return [f"ran {name} {extent} limit {limiting.formula}"]

    def _make(self, arguments):
        require(len(arguments) == 2)
        substance = parse_substance(arguments[0])
        quantity = parse_quantity(arguments[1])
        self._require_known_elements(substance)
        planner = Planner(self._stock, self._reactions.values())
        planner.obtain(substance, quantity)
        self._stock = planner.stock
        self._stock.add(substance, quantity)
        lines = [f"step {number}: {reaction.name} {extent}"
                 for number, (reaction, extent) in enumerate(planner.steps, 1)]
        return [*lines, f"made {substance.formula} {quantity}"]

    def _list_stock(self, arguments):
        require(not arguments)
        lines = []
        total = Fraction(0)
        for substance, moles in self._stock.sorted_items():
            grams = moles * self._molar_mass(substance)
            total += grams
            lines.append(f"{substance.formula} {moles} mol {grams} g")
        return [*lines, f"total {total} g"]


def run(text):
    """Execute every command in text and yield the output lines."""
    workbench = Workbench()
    for line in text.split("\n"):
        words = [word for word in line.split(" ") if word]
        if not words:
            continue
        try:
            yield from workbench.execute(words)
        except CommandError as error:
            yield f"error {error}"


def main():
    sys.set_int_max_str_digits(0)  # quantities are unbounded
    sys.setrecursionlimit(1_000_000)  # synthesis chains may be long
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
