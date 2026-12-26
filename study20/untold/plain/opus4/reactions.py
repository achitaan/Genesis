"""A calculator for the chemistry bench: balances equations and does the sums."""
import re
import sys
from fractions import Fraction
from math import gcd, lcm

STANDARD_MASSES = """
H 1.008, He 4.0026, Li 6.94, B 10.81, C 12.011, N 14.007, O 15.999, F 18.998, Na 22.990, Mg 24.305,
Al 26.982, Si 28.085, P 30.974, S 32.06, Cl 35.45, K 39.098, Ca 40.078, Cr 51.996, Mn 54.938,
Fe 55.845, Co 58.933, Ni 58.693, Cu 63.546, Zn 65.38, Br 79.904, Ag 107.87, Sn 118.71, I 126.90,
Ba 137.33, Pb 207.2
"""
ELECTRON = "e^-"
INTEGER = r"[1-9][0-9]*"
SYMBOL = r"[A-Z][a-z]?"
GRAMS = {"kg": Fraction(1000), "g": Fraction(1), "mg": Fraction(1, 1000)}
MOLES = {"mol": Fraction(1), "mmol": Fraction(1, 1000)}
LITRES = {"L": Fraction(1), "mL": Fraction(1, 1000)}
CLOSING = {"(": ")", "[": "]"}


class Faulty(Exception):
    """A line of the worksheet that is not understood."""


class Problem(Exception):
    """Something is wrong with a reaction; str() says what."""


def require(condition):
    if not condition:
        raise Faulty()


# ---------------------------------------------------------------- formulas

class Substance:
    def __init__(self, text):
        self.text = text
        self.atoms = {}  # symbol -> number, in the order of the formula
        self.charge = 0
        if text == ELECTRON:
            self.charge = -1
        else:
            FormulaParser(text, self).parse()

    def mass(self, masses):
        return sum(masses[symbol] * count for symbol, count in self.atoms.items())


class FormulaParser:
    def __init__(self, text, substance):
        self.text = text
        self.substance = substance
        self.position = 0

    def parse(self):
        self._add_atoms(self._units(), 1)
        while self._take(r"\."):
            factor = int(self._take(INTEGER) or 1)
            self._add_atoms(self._units(), factor)
        charge = self._take(r"\^(?:" + INTEGER + r")?[+-]")
        if charge:
            size = int(charge[1:-1] or 1)
            self.substance.charge = size if charge[-1] == "+" else -size
        require(self.position == len(self.text))

    def _take(self, pattern):
        """The text at the position that fits the pattern, or ''."""
        match = re.compile(pattern).match(self.text, self.position)
        if not match:
            return ""
        self.position = match.end()
        return match.group()

    def _units(self):
        """One or more units, as a list of (symbol, number)."""
        atoms = []
        while True:
            symbol = self._take(SYMBOL)
            if symbol:
                unit = [(symbol, 1)]
            else:
                bracket = self._take(r"[(\[]")
                if not bracket:
                    break
                unit = self._units()
                require(self._take(re.escape(CLOSING[bracket])))
            factor = int(self._take(INTEGER) or 1)
            atoms.extend((name, count * factor) for name, count in unit)
        require(atoms)
        return atoms

    def _add_atoms(self, atoms, factor):
        table = self.substance.atoms
        for symbol, count in atoms:
            table[symbol] = table.get(symbol, 0) + count * factor


# ---------------------------------------------------------------- worksheet

class Amount:
    """An amount of a substance, given in grams or in moles."""

    def __init__(self, grams=None, moles=None):
        self.grams = grams
        self.moles = moles

    def in_moles(self, molar_mass):
        return self.moles if self.grams is None else self.grams / molar_mass


class Entry:
    """A have, got or want line."""

    def __init__(self, keyword, formula, amount, percent=Fraction(100)):
        self.keyword = keyword
        self.formula = formula
        self.amount = amount
        self.percent = percent


class Reaction:
    def __init__(self, name, left, right):
        self.name = name
        self.left = [substance for _, substance in left]
        self.right = [substance for _, substance in right]
        self.written = [number for number, _ in left + right]  # None if not written
        self.entries = []

    def substances(self):
        return self.left + self.right

    def entries_of(self, keyword):
        return [entry for entry in self.entries if entry.keyword == keyword]


def parse_number(word):
    require(re.fullmatch(r"[0-9]+(\.[0-9]+)?", word))
    number = Fraction(word)
    require(number > 0)
    return number


def parse_amount(words):
    require(len(words) in (2, 4))
    number, unit = parse_number(words[0]), words[1]
    if len(words) == 4:
        require(unit in LITRES and words[3] == "M")
        return Amount(moles=number * LITRES[unit] * parse_number(words[2]))
    if unit in GRAMS:
        return Amount(grams=number * GRAMS[unit])
    require(unit in MOLES)
    return Amount(moles=number * MOLES[unit])


def parse_side(words):
    """The terms as (coefficient or None, Substance)."""
    terms = [[]]
    for word in words:
        if word == "+":
            terms.append([])
        else:
            terms[-1].append(word)
    result = []
    for term in terms:
        require(len(term) in (1, 2))
        number = None
        if len(term) == 2:
            require(re.fullmatch(INTEGER, term[0]))
            number = int(term[0])
        result.append((number, Substance(term[-1])))
    return result


class Worksheet:
    def __init__(self):
        self.masses = {}
        for item in STANDARD_MASSES.split(","):
            symbol, number = item.split()
            self.masses[symbol] = Fraction(number)
        self.set_masses = set()
        self.reactions = []
        self.in_reaction = False
        self.has_want = False  # does the reaction have a good want line?
        self.current = None  # None too if the last reaction line was faulty

    def read_line(self, line):
        """Raises Faulty if the line is not understood."""
        words = [word for word in re.split(r"[ \t]+", line.split("#")[0]) if word]
        if not words:
            return
        if words[0] == "mass":
            self._read_mass(words[1:])
        elif words[0] == "reaction":
            self._read_reaction(words[1:])
        elif words[0] in ("have", "got", "want"):
            self._read_entry(words[0], words[1:])
        else:
            raise Faulty()

    def _read_mass(self, args):
        require(len(args) == 2 and re.fullmatch(SYMBOL, args[0]))
        number = parse_number(args[1])
        require(args[0] not in self.set_masses)
        self.set_masses.add(args[0])
        self.masses[args[0]] = number

    def _read_reaction(self, args):
        self.in_reaction = True
        self.has_want = False
        self.current = None
        require(args and re.fullmatch(r"[A-Za-z0-9_-]+:", args[0]))
        require(args.count("->") == 1)
        arrow = args.index("->")
        self.current = Reaction(args[0][:-1], parse_side(args[1:arrow]),
                                parse_side(args[arrow + 1:]))
        self.reactions.append(self.current)

    def _read_entry(self, keyword, args):
        require(self.in_reaction and args and args[0] != ELECTRON)
        Substance(args[0])  # checks the form
        amount, percent = args[1:], Fraction(100)
        if keyword == "want" and len(amount) >= 3 and amount[-3] == "at":
            percent = parse_number(amount[-2])
            require(amount[-1] == "%" and percent <= 100)
            amount = amount[:-3]
        entry = Entry(keyword, args[0], parse_amount(amount), percent)
        if keyword == "want":
            require(not self.has_want)
            self.has_want = True
        if self.current:
            self.current.entries.append(entry)


# ---------------------------------------------------------------- balancing

def balance_rows(reaction):
    """For each element, and for the charge, its number in every substance.

    The right side counts negative, so a balanced equation adds up to 0.
    """
    signed = [(1, s) for s in reaction.left] + [(-1, s) for s in reaction.right]
    symbols = {symbol: None for _, s in signed for symbol in s.atoms}
    rows = [[sign * s.atoms.get(symbol, 0) for sign, s in signed] for symbol in symbols]
    rows.append([sign * s.charge for sign, s in signed])
    return rows


def coefficients(reaction):
    rows = balance_rows(reaction)
    if any(number is not None for number in reaction.written):
        numbers = [number or 1 for number in reaction.written]
        if any(sum(a * b for a, b in zip(row, numbers)) for row in rows):
            raise Problem("not balanced")
        return numbers
    return smallest_solution(rows)


def smallest_solution(rows):
    """The smallest positive whole numbers that make every row add up to 0."""
    size = len(rows[0])
    rows = [[Fraction(value) for value in row] for row in rows]
    pivots = []  # the pivot column of each of the first rows
    for column in range(size):
        rank = len(pivots)
        found = next((i for i in range(rank, len(rows)) if rows[i][column]), None)
        if found is None:
            continue
        rows[rank], rows[found] = rows[found], rows[rank]
        pivot = rows[rank][column]
        rows[rank] = [value / pivot for value in rows[rank]]
        for i, row in enumerate(rows):
            if i != rank and row[column]:
                factor = row[column]
                rows[i] = [a - factor * b for a, b in zip(row, rows[rank])]
        pivots.append(column)
    free = [column for column in range(size) if column not in pivots]
    if len(free) > 1:
        raise Problem("more than one way to balance")
    if not free:
        raise Problem("cannot be balanced")
    solution = [Fraction(1)] * size
    for row, column in zip(rows, pivots):
        solution[column] = -row[free[0]]
    if min(solution) <= 0:
        raise Problem("cannot be balanced")
    scale = lcm(*(value.denominator for value in solution))
    whole = [int(value * scale) for value in solution]
    divisor = gcd(*whole)
    return [value // divisor for value in whole]


# ---------------------------------------------------------------- results

def rounded(value, places):
    """An exact number that is not negative, rounded half up."""
    scale = 10 ** places
    units = (2 * value.numerator * scale + value.denominator) // (2 * value.denominator)
    return "%d.%0*d" % (units // scale, places, units % scale)


def check_substances(reaction, masses):
    for substance in reaction.substances():
        for symbol in substance.atoms:
            if symbol not in masses:
                raise Problem("unknown element " + symbol)
    seen = set()
    for substance in reaction.substances():
        if substance.text in seen:
            raise Problem(substance.text + " occurs twice")
        seen.add(substance.text)


def check_entries(reaction):
    reactants = {substance.text for substance in reaction.left}
    products = {substance.text for substance in reaction.right}
    for entry in reaction.entries:
        text = "%s %s: " % (entry.keyword, entry.formula)
        if entry.keyword == "have":
            if entry.formula not in reactants:
                raise Problem(text + "not a reactant")
        elif entry.formula not in products:
            raise Problem(text + "not a product")
        elif entry.keyword == "got" and not reaction.entries_of("have"):
            raise Problem(text + "nothing in stock")


class Calculation:
    """All results for one reaction; raises Problem if something is wrong."""

    def __init__(self, reaction, masses):
        check_substances(reaction, masses)
        self.reaction = reaction
        numbers = coefficients(reaction)
        check_entries(reaction)
        names = [substance.text for substance in reaction.substances()]
        self.numbers = dict(zip(names, numbers))
        self.masses = {substance.text: Fraction(substance.mass(masses))
                       for substance in reaction.substances()}
        self.reactants = names[:len(reaction.left)]
        self.products = names[len(reaction.left):]
        self.needs = {}  # reactant -> mol
        for want in reaction.entries_of("want"):
            runs = self._moles(want) / self.numbers[want.formula] / (want.percent / 100)
            self.needs = {name: runs * self.numbers[name] for name in self.reactants}

    def lines(self):
        result = [self._equation()]
        for name, mass in self.masses.items():
            result.append("mass %s %s g/mol" % (name, rounded(mass, 3)))
        if self.reaction.entries_of("have"):
            result += self._stock_lines()
        for name, moles in self.needs.items():
            result.append(self._amount_line("need", name, moles))
        return result

    def _moles(self, entry):
        return entry.amount.in_moles(self.masses[entry.formula])

    def _totals(self, keyword):
        """The amounts of all lines with this keyword, by substance."""
        totals = {}
        for entry in self.reaction.entries_of(keyword):
            totals[entry.formula] = totals.get(entry.formula, 0) + self._moles(entry)
        return totals

    def _equation(self):
        def side(names):
            return " + ".join(
                name if self.numbers[name] == 1 else "%d %s" % (self.numbers[name], name)
                for name in names)
        return side(self.reactants) + " -> " + side(self.products)

    def _amount_line(self, word, name, moles):
        return "%s %s %s mol %s g" % (word, name, rounded(moles, 4),
                                      rounded(moles * self.masses[name], 3))

    def _stock_lines(self):
        stock = self._totals("have")
        stocked = [name for name in self.reactants if name in stock]
        limiting = min(stocked, key=lambda name: stock[name] / self.numbers[name])
        runs = stock[limiting] / self.numbers[limiting]
        result = ["limiting " + limiting]
        for name in stocked:
            result.append(self._amount_line("left", name,
                                            stock[name] - runs * self.numbers[name]))
        expected = {name: runs * self.numbers[name] for name in self.products}
        for name, moles in expected.items():
            result.append(self._amount_line("expect", name, moles))
        obtained = self._totals("got")
        for name in self.products:
            if name in obtained:
                percent = obtained[name] / expected[name] * 100
                result.append("yield %s %s %%" % (name, rounded(percent, 1)))
        return result


def shopping_lines(calculations):
    needs = {}  # substance -> (mol, g)
    for calculation in calculations:
        for name, moles in calculation.needs.items():
            if name != ELECTRON:
                old = needs.get(name, (0, 0))
                needs[name] = (old[0] + moles, old[1] + moles * calculation.masses[name])
    if not needs:
        return []
    width = max(map(len, needs))
    return ["shopping list"] + [
        "  %s %s mol %s g" % (name.ljust(width), rounded(moles, 4).rjust(12),
                              rounded(grams, 3).rjust(12))
        for name, (moles, grams) in sorted(needs.items())]


# ---------------------------------------------------------------- program

def read_sources(paths):
    """A list of (name, text); raises OSError or ValueError."""
    if not paths:
        return [("-", sys.stdin.buffer.read().decode("utf-8", "surrogateescape"))]
    sources = []
    for path in paths:
        with open(path, "rb") as handle:
            sources.append((path, handle.read().decode("utf-8", "surrogateescape")))
    return sources


def main(args):
    if any(arg.startswith("-") for arg in args):
        return 2
    try:
        sources = read_sources(args)
    except (OSError, ValueError):
        return 2
    worksheet = Worksheet()
    faults = []
    for name, text in sources:
        for number, line in enumerate(text.split("\n"), 1):
            try:
                worksheet.read_line(line)
            except Faulty:
                faults.append("%s:%d: not understood" % (name, number))
    if faults:
        print("\n".join(faults))
        return 2
    status = 0
    calculations = []
    for reaction in worksheet.reactions:
        print("reaction " + reaction.name)
        try:
            calculation = Calculation(reaction, worksheet.masses)
        except Problem as problem:
            print("  problem: %s" % problem)
            status = 1
            continue
        calculations.append(calculation)
        for line in calculation.lines():
            print("  " + line)
    for line in shopping_lines(calculations):
        print(line)
    return status


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    sys.set_int_max_str_digits(0)  # numbers may have any length
    sys.exit(main(sys.argv[1:]))
