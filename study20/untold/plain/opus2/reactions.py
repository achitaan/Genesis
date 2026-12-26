"""Reactions - a calculator for the chemistry bench (see reactions.txt)."""
import re
import sys
from fractions import Fraction
from math import gcd, lcm

MASSES = """
H 1.008, He 4.0026, Li 6.94, B 10.81, C 12.011, N 14.007, O 15.999, F 18.998, Na 22.990, Mg 24.305,
Al 26.982, Si 28.085, P 30.974, S 32.06, Cl 35.45, K 39.098, Ca 40.078, Cr 51.996, Mn 54.938,
Fe 55.845, Co 58.933, Ni 58.693, Cu 63.546, Zn 65.38, Br 79.904, Ag 107.87, Sn 118.71, I 126.90,
Ba 137.33, Pb 207.2
"""
ELECTRON = "e^-"
INTEGER = re.compile(r"[1-9][0-9]*")
SYMBOL = re.compile(r"[A-Z][a-z]?")
NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?")
REACTION_NAME = re.compile(r"([A-Za-z0-9_-]+):")
CHARGE = re.compile(r"\^([1-9][0-9]*)?([+-])")
GRAMS = {"kg": Fraction(1000), "g": Fraction(1), "mg": Fraction(1, 1000)}
MOLES = {"mol": Fraction(1), "mmol": Fraction(1, 1000)}
LITRES = {"L": Fraction(1), "mL": Fraction(1, 1000)}


class Faulty(Exception):
    """A line of the worksheet that is not understood."""


class Problem(Exception):
    """Something is wrong with a reaction."""


def require(condition):
    if not condition:
        raise Faulty


# ----------------------------------------------------------------- formulas

class Substance:
    def __init__(self, text):
        self.text = text
        self.atoms = {}         # symbol -> number, in order of appearance
        self.charge = 0
        if text == ELECTRON:
            self.charge = -1
            return
        self._position = 0
        self._parse_part(1)
        while self._accept("."):
            self._parse_part(self._integer())
        match = CHARGE.fullmatch(text, self._position)
        if match:
            self.charge = int(match[1] or 1) * (1 if match[2] == "+" else -1)
        else:
            require(self._position == len(text))

    def _accept(self, character):
        if self.text.startswith(character, self._position):
            self._position += 1
            return True
        return False

    def _match(self, pattern):
        match = pattern.match(self.text, self._position)
        if match:
            self._position = match.end()
            return match[0]
        return None

    def _integer(self):
        return int(self._match(INTEGER) or 1)

    def _parse_part(self, factor):
        for symbol, number in self._units():
            self.atoms[symbol] = self.atoms.get(symbol, 0) + factor * number

    def _units(self):
        """One or more units as a list of (symbol, number)."""
        found = []
        while True:
            if self._accept("("):
                unit = self._group(")")
            elif self._accept("["):
                unit = self._group("]")
            else:
                symbol = self._match(SYMBOL)
                if symbol is None:
                    break
                unit = [(symbol, 1)]
            factor = self._integer()
            found.extend((symbol, number * factor) for symbol, number in unit)
        require(found)
        return found

    def _group(self, closing):
        units = self._units()
        require(self._accept(closing))
        return units

    def mass(self, masses):
        return sum((masses[symbol] * number for symbol, number in self.atoms.items()), Fraction(0))


# ---------------------------------------------------------------- worksheet

class Entry:
    """A line with have, got or want."""

    def __init__(self, kind, formula, amount, percent=None):
        self.kind = kind
        self.formula = formula
        self.quantity, self.in_grams = amount
        self.percent = percent


class Reaction:
    def __init__(self):
        self.name = None
        self.reactants = []     # Substance
        self.products = []
        self.coefficients = []  # as written, None where there is none; reactants, then products
        self.entries = []

    @property
    def substances(self):
        return self.reactants + self.products


class Worksheet:
    def __init__(self):
        self.masses = {}
        for item in MASSES.split(","):
            symbol, number = item.split()
            self.masses[symbol] = Fraction(number)
        self.reactions = []
        self.set_masses = set()

    def read_line(self, words):
        """Takes over a line; raises Faulty."""
        keyword, rest = words[0], words[1:]
        if keyword == "mass":
            self._read_mass(rest)
        elif keyword == "reaction":
            # Lines below belong to this reaction even if its own line is faulty.
            reaction = Reaction()
            self.reactions.append(reaction)
            read_equation(reaction, rest)
        elif keyword in ("have", "got", "want"):
            require(self.reactions)
            entry = read_entry(keyword, rest)
            entries = self.reactions[-1].entries
            require(keyword != "want" or all(other.kind != "want" for other in entries))
            entries.append(entry)
        else:
            raise Faulty

    def _read_mass(self, words):
        require(len(words) == 2 and SYMBOL.fullmatch(words[0]))
        number = read_number(words[1])
        require(words[0] not in self.set_masses)
        self.set_masses.add(words[0])
        self.masses[words[0]] = number


def read_number(word):
    require(NUMBER.fullmatch(word))
    number = Fraction(word)
    require(number > 0)
    return number


def read_equation(reaction, words):
    require(words)
    match = REACTION_NAME.fullmatch(words[0])
    require(match and words.count("->") == 1)
    reaction.name = match[1]
    arrow = words.index("->")
    for words_of_side, substances in ((words[1:arrow], reaction.reactants),
                                      (words[arrow + 1:], reaction.products)):
        term = []
        for word in words_of_side + ["+"]:
            if word != "+":
                term.append(word)
                continue
            require(1 <= len(term) <= 2)
            coefficient = None
            if len(term) == 2:
                require(INTEGER.fullmatch(term[0]))
                coefficient = int(term[0])
            substances.append(Substance(term[-1]))
            reaction.coefficients.append(coefficient)
            term = []


def read_entry(kind, words):
    percent = None
    if kind == "want" and len(words) > 3 and words[-3] == "at":
        require(words[-1] == "%")
        percent = read_number(words[-2])
        require(percent <= 100)
        words = words[:-3]
    require(len(words) >= 3 and words[0] != ELECTRON)
    formula = Substance(words[0]).text
    return Entry(kind, formula, read_amount(words[1:]), percent)


def read_amount(words):
    """(quantity, True for g or False for mol)."""
    number, unit = read_number(words[0]), words[1]
    if unit in LITRES:
        require(len(words) == 4 and words[3] == "M")
        return number * LITRES[unit] * read_number(words[2]), False
    require(len(words) == 2 and (unit in GRAMS or unit in MOLES))
    if unit in GRAMS:
        return number * GRAMS[unit], True
    return number * MOLES[unit], False


# ---------------------------------------------------------------- balancing

def equation_rows(reaction):
    """For each element and the charge the numbers in the substances, products negative."""
    substances = reaction.substances
    signs = [1] * len(reaction.reactants) + [-1] * len(reaction.products)
    symbols = dict.fromkeys(symbol for substance in substances for symbol in substance.atoms)
    rows = [[sign * substance.atoms.get(symbol, 0) for sign, substance in zip(signs, substances)]
            for symbol in symbols]
    rows.append([sign * substance.charge for sign, substance in zip(signs, substances)])
    return rows


def balance(reaction):
    """The coefficients of the balanced equation; raises Problem."""
    rows = equation_rows(reaction)
    if any(coefficient is not None for coefficient in reaction.coefficients):
        coefficients = [coefficient or 1 for coefficient in reaction.coefficients]
        if any(sum(a * b for a, b in zip(row, coefficients)) for row in rows):
            raise Problem("not balanced")
        return coefficients
    size = len(reaction.coefficients)
    rows = [[Fraction(value) for value in row] for row in rows]
    pivots = []                 # the column of the leading 1 of each finished row
    for column in range(size):
        done = len(pivots)
        pivot = next((row for row in rows[done:] if row[column]), None)
        if pivot is None:
            continue
        rows.remove(pivot)
        pivot = [value / pivot[column] for value in pivot]
        rows = [[a - row[column] * b for a, b in zip(row, pivot)] if row[column] else row
                for row in rows]
        rows.insert(done, pivot)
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


# ------------------------------------------------------------------- output

def rounded(value, decimals):
    """A number that is not negative, rounded half up."""
    units = int(value * 10 ** decimals + Fraction(1, 2))
    digits = str(units).zfill(decimals + 1)
    return f"{digits[:-decimals]}.{digits[-decimals:]}"


def check(reaction, masses):
    """Raises the first Problem that has nothing to do with the coefficients."""
    for substance in reaction.substances:
        for symbol in substance.atoms:
            if symbol not in masses:
                raise Problem(f"unknown element {symbol}")
    seen = set()
    for substance in reaction.substances:
        if substance.text in seen:
            raise Problem(f"{substance.text} occurs twice")
        seen.add(substance.text)


def check_entries(reaction):
    reactants = {substance.text for substance in reaction.reactants}
    products = {substance.text for substance in reaction.products}
    stocked = any(entry.kind == "have" for entry in reaction.entries)
    for entry in reaction.entries:
        if entry.kind == "have":
            if entry.formula not in reactants:
                raise Problem(f"have {entry.formula}: not a reactant")
        elif entry.formula not in products:
            raise Problem(f"{entry.kind} {entry.formula}: not a product")
        elif entry.kind == "got" and not stocked:
            raise Problem(f"got {entry.formula}: nothing in stock")


def side_text(substances, coefficients):
    return " + ".join(substance.text if coefficient == 1 else f"{coefficient} {substance.text}"
                      for substance, coefficient in zip(substances, coefficients))


def calculate(reaction, masses, shopping):
    """The lines for a reaction; adds its needs to shopping. Raises Problem."""
    check(reaction, masses)
    coefficients = balance(reaction)
    check_entries(reaction)
    split = len(reaction.reactants)
    reactants = list(zip((s.text for s in reaction.reactants), coefficients[:split]))
    products = list(zip((s.text for s in reaction.products), coefficients[split:]))
    coefficient_of = dict(reactants + products)
    mass_of = {substance.text: substance.mass(masses) for substance in reaction.substances}

    def moles(entry):
        return entry.quantity / mass_of[entry.formula] if entry.in_grams else entry.quantity

    def quantity(word, name, amount):
        return f"{word} {name} {rounded(amount, 4)} mol {rounded(amount * mass_of[name], 3)} g"

    lines = [side_text(reaction.reactants, coefficients[:split]) + " -> "
             + side_text(reaction.products, coefficients[split:])]
    lines += [f"mass {name} {rounded(mass, 3)} g/mol" for name, mass in mass_of.items()]

    totals = {"have": {}, "got": {}}
    want = None
    for entry in reaction.entries:
        if entry.kind == "want":
            want = entry
        else:
            total = totals[entry.kind]
            total[entry.formula] = total.get(entry.formula, 0) + moles(entry)
    have, got = totals["have"], totals["got"]
    if have:
        stocked = [(name, number) for name, number in reactants if name in have]
        limiting, number = min(stocked, key=lambda item: have[item[0]] / item[1])
        extent = have[limiting] / number
        lines.append(f"limiting {limiting}")
        lines += [quantity("left", name, have[name] - extent * number) for name, number in stocked]
        lines += [quantity("expect", name, extent * number) for name, number in products]
        lines += [f"yield {name} {rounded(got[name] / (extent * number) * 100, 1)} %"
                  for name, number in products if name in got]
    if want:
        extent = moles(want) / coefficient_of[want.formula]
        if want.percent is not None:
            extent = extent * 100 / want.percent
        for name, number in reactants:
            lines.append(quantity("need", name, extent * number))
            if name != ELECTRON:
                old_moles, old_grams = shopping.get(name, (0, 0))
                shopping[name] = (old_moles + extent * number,
                                  old_grams + extent * number * mass_of[name])
    return lines


def report(worksheet):
    """Prints the results; returns the exit status."""
    status = 0
    lines = []
    shopping = {}
    shopping_needed = False
    for reaction in worksheet.reactions:
        lines.append(f"reaction {reaction.name}")
        try:
            results = calculate(reaction, worksheet.masses, shopping)
            if any(entry.kind == "want" for entry in reaction.entries):
                shopping_needed = True
        except Problem as problem:
            results = [f"problem: {problem}"]
            status = 1
        lines += ["  " + line for line in results]
    if shopping_needed:
        lines.append("shopping list")
        width = max(map(len, shopping), default=0)
        for name in sorted(shopping):
            moles, grams = shopping[name]
            lines.append(f"  {name:<{width}} {rounded(moles, 4):>12} mol {rounded(grams, 3):>12} g")
    sys.stdout.write("".join(line + "\n" for line in lines))
    return status


def read_inputs(paths):
    """The texts as (name, text); raises OSError."""
    if not paths:
        sys.stdin.reconfigure(encoding="latin-1")
        return [("-", sys.stdin.read())]
    texts = []
    for path in paths:
        with open(path, encoding="latin-1") as file:
            texts.append((path, file.read()))
    return texts


def main():
    paths = sys.argv[1:]
    if any(path.startswith("-") for path in paths):
        print("usage: reactions.py [FILE...]", file=sys.stderr)
        return 2
    try:
        texts = read_inputs(paths)
    except (OSError, ValueError) as error:
        print(f"reactions: {error}", file=sys.stderr)
        return 2
    worksheet = Worksheet()
    faulty = []
    for name, text in texts:
        for number, line in enumerate(text.split("\n"), 1):
            words = [word for word in re.split(r"[ \t]+", line.split("#", 1)[0]) if word]
            if not words:
                continue
            try:
                worksheet.read_line(words)
            except Faulty:
                faulty.append(f"{name}:{number}: not understood")
    if faulty:
        print("\n".join(faulty))
        return 2
    return report(worksheet)


if __name__ == "__main__":
    sys.exit(main())
