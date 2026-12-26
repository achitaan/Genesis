"""A calculator for the chemistry bench: balances reactions and works out amounts."""

import re
import sys
from fractions import Fraction
from math import gcd, lcm

MASSES = {symbol: Fraction(mass) for symbol, mass in (item.split() for item in """
    H 1.008, He 4.0026, Li 6.94, B 10.81, C 12.011, N 14.007, O 15.999, F 18.998, Na 22.990,
    Mg 24.305, Al 26.982, Si 28.085, P 30.974, S 32.06, Cl 35.45, K 39.098, Ca 40.078,
    Cr 51.996, Mn 54.938, Fe 55.845, Co 58.933, Ni 58.693, Cu 63.546, Zn 65.38, Br 79.904,
    Ag 107.87, Sn 118.71, I 126.90, Ba 137.33, Pb 207.2""".split(","))}

ELECTRON = "e^-"
GRAMS = {"kg": Fraction(1000), "g": Fraction(1), "mg": Fraction(1, 1000)}
MOLES = {"mol": Fraction(1), "mmol": Fraction(1, 1000)}
LITRES = {"L": Fraction(1), "mL": Fraction(1, 1000)}

INTEGER = re.compile(r"[1-9][0-9]*")
NUMBER = re.compile(r"[0-9]+(\.[0-9]+)?")
SYMBOL = re.compile(r"[A-Z][a-z]?")
REACTION_NAME = re.compile(r"([A-Za-z0-9_-]+):")
CHARGE = re.compile(r"\^([1-9][0-9]*)?([+-])")
CLOSING = {"(": ")", "[": "]"}


class NotUnderstood(Exception):
    """A line does not have one of the allowed forms."""


class Problem(Exception):
    """A reaction cannot be calculated; the text says why."""


# ---------------------------------------------------------------- substances


class Substance:
    def __init__(self, text):
        self.text = text
        if text == ELECTRON:
            self.atoms, self.charge = [], -1
        else:
            self.atoms, self.charge = parse_formula(text)

    def count(self, symbol):
        return sum(number for other, number in self.atoms if other == symbol)

    def mass(self, masses):
        return sum((masses[symbol] * number for symbol, number in self.atoms), Fraction(0))


def parse_formula(text):
    """Return the atoms, as (symbol, number) in the order of writing, and the charge."""
    body, caret, _ = text.partition("^")
    charge = 0
    if caret:
        match = CHARGE.fullmatch(text, len(body))
        if not match:
            raise NotUnderstood
        charge = int(match[1] or 1) * (1 if match[2] == "+" else -1)
    atoms = []
    for index, part in enumerate(body.split(".")):
        match = INTEGER.match(part) if index else None
        factor = int(match[0]) if match else 1
        atoms += multiplied(parse_units(part[match.end():] if match else part), factor)
    return atoms, charge


def multiplied(atoms, factor):
    return [(symbol, number * factor) for symbol, number in atoms]


def parse_units(text):
    """The atoms of one or more units: symbols and groups in brackets, with multipliers."""
    open_groups = [("", [])]    # the bracket that closes each group, and its atoms so far
    position = 0
    while position < len(text):
        character = text[position]
        if character in CLOSING:
            open_groups.append((CLOSING[character], []))
            position += 1
            continue
        if character == open_groups[-1][0]:
            unit = open_groups.pop()[1]
            position += 1
        else:
            match = SYMBOL.match(text, position)
            if not match:
                raise NotUnderstood
            unit = [(match[0], 1)]
            position = match.end()
        if not unit:
            raise NotUnderstood
        match = INTEGER.match(text, position)
        if match:
            unit = multiplied(unit, int(match[0]))
            position = match.end()
        open_groups[-1][1].extend(unit)
    if len(open_groups) != 1 or not open_groups[0][1]:
        raise NotUnderstood
    return open_groups[0][1]


# ---------------------------------------------------------------- worksheet


class Amount:
    """An amount given either in mol or in grams."""

    def __init__(self, words):
        self.moles = self.grams = None
        if len(words) == 2 and words[1] in GRAMS:
            self.grams = parse_number(words[0]) * GRAMS[words[1]]
        elif len(words) == 2 and words[1] in MOLES:
            self.moles = parse_number(words[0]) * MOLES[words[1]]
        elif len(words) == 4 and words[1] in LITRES and words[3] == "M":
            self.moles = parse_number(words[0]) * LITRES[words[1]] * parse_number(words[2])
        else:
            raise NotUnderstood

    def in_moles(self, molar_mass):
        return self.grams / molar_mass if self.moles is None else self.moles


class Entry:
    """A have, got or want line."""

    def __init__(self, keyword, words):
        self.keyword = keyword
        self.fraction_obtained = Fraction(1)
        if keyword == "want" and len(words) > 3 and words[-3] == "at" and words[-1] == "%":
            percent = parse_number(words[-2])
            if percent > 100:
                raise NotUnderstood
            self.fraction_obtained = percent / 100
            words = words[:-3]
        if not words:
            raise NotUnderstood
        self.formula = words[0]
        parse_formula(self.formula)
        self.amount = Amount(words[1:])


class Reaction:
    """A reaction line and the entries that belong to it."""

    def __init__(self, words):
        match = REACTION_NAME.fullmatch(words[0]) if words else None
        if not match or words.count("->") != 1:
            raise NotUnderstood
        self.name = match[1]
        arrow = words.index("->")
        left, right = parse_side(words[1:arrow]), parse_side(words[arrow + 1:])
        self.substances = [substance for _, substance in left + right]
        self.reactant_count = len(left)
        written = [coefficient for coefficient, _ in left + right]
        self.coefficients = None    # until they are found by balancing
        if any(coefficient is not None for coefficient in written):
            self.coefficients = [coefficient or 1 for coefficient in written]
        self.entries = []


def parse_number(word):
    if not NUMBER.fullmatch(word) or Fraction(word) == 0:
        raise NotUnderstood
    return Fraction(word)


def parse_side(words):
    """The terms of one side as pairs of the written coefficient (or None) and Substance."""
    terms = [[]]
    for word in words:
        if word == "+":
            terms.append([])
        else:
            terms[-1].append(word)
    side = []
    for term in terms:
        coefficient = None
        if len(term) == 2 and INTEGER.fullmatch(term[0]):
            coefficient = int(term.pop(0))
        if len(term) != 1:
            raise NotUnderstood
        side.append((coefficient, Substance(term[0])))
    return side


class Worksheet:
    def __init__(self):
        self.reactions = []
        self.new_masses = {}
        self.faults = []            # (file, line number)
        self.below_reaction = False
        self.reaction = None        # the current one; None if its line is faulty
        self.has_want = False

    def read(self, file_name, text):
        for number, line in enumerate(text.split("\n"), 1):
            words = [word for word in re.split(r"[ \t]+", line.partition("#")[0]) if word]
            if not words:
                continue
            try:
                self.add_line(*words)
            except NotUnderstood:
                self.faults.append((file_name, number))

    def add_line(self, keyword, *words):
        if keyword == "mass":
            if len(words) != 2 or not SYMBOL.fullmatch(words[0]) or words[0] in self.new_masses:
                raise NotUnderstood
            self.new_masses[words[0]] = parse_number(words[1])
        elif keyword == "reaction":
            self.below_reaction, self.reaction, self.has_want = True, None, False
            self.reaction = Reaction(words)
            self.reactions.append(self.reaction)
        elif keyword in ("have", "got", "want") and self.below_reaction:
            entry = Entry(keyword, words)
            if keyword == "want":
                if self.has_want:
                    raise NotUnderstood
                self.has_want = True
            if self.reaction:
                self.reaction.entries.append(entry)
        else:
            raise NotUnderstood


# ---------------------------------------------------------------- balancing


def balance_rows(substances, reactant_count):
    """One equation for each element and one for the charge, products counted negative."""
    signs = [1 if index < reactant_count else -1 for index in range(len(substances))]
    symbols = dict.fromkeys(symbol for substance in substances for symbol, _ in substance.atoms)
    rows = [[sign * substance.count(symbol) for sign, substance in zip(signs, substances)]
            for symbol in symbols]
    rows.append([sign * substance.charge for sign, substance in zip(signs, substances)])
    return rows


def find_coefficients(rows):
    """The smallest positive whole solution of the equations."""
    width = len(rows[0])
    rows = [[Fraction(value) for value in row] for row in rows]
    pivots = []     # the pivot column of each row that has been reduced
    for column in range(width):
        done = len(pivots)
        pivot = next((row for row in range(done, len(rows)) if rows[row][column]), None)
        if pivot is None:
            continue
        rows[done], rows[pivot] = rows[pivot], rows[done]
        divisor = rows[done][column]
        rows[done] = [value / divisor for value in rows[done]]
        for index, row in enumerate(rows):
            if index != done and row[column]:
                factor = row[column]
                rows[index] = [value - factor * other for value, other in zip(row, rows[done])]
        pivots.append(column)

    free = [column for column in range(width) if column not in pivots]
    if len(free) > 1:
        raise Problem("more than one way to balance")
    if not free:
        raise Problem("cannot be balanced")
    solution = [Fraction(1)] * width
    for row, column in zip(rows, pivots):
        solution[column] = -row[free[0]]
    if min(solution) <= 0:
        raise Problem("cannot be balanced")
    scale = lcm(*(value.denominator for value in solution))
    whole = [int(value * scale) for value in solution]
    divisor = gcd(*whole)
    return [value // divisor for value in whole]


# ---------------------------------------------------------------- calculation


def fixed(value, decimals):
    """A number that is not negative, rounded half up."""
    scale = 10 ** decimals
    units = (2 * value.numerator * scale + value.denominator) // (2 * value.denominator)
    return f"{units // scale}.{units % scale:0{decimals}}"


class Calculation:
    """The results for one reaction; raises Problem if something is wrong with it."""

    def __init__(self, reaction, masses):
        self.check_substances(reaction, masses)
        rows = balance_rows(reaction.substances, reaction.reactant_count)
        if reaction.coefficients is None:
            coefficients = find_coefficients(rows)
        else:
            coefficients = reaction.coefficients
            if any(sum(map(int.__mul__, row, coefficients)) for row in rows):
                raise Problem("not balanced")

        names = [substance.text for substance in reaction.substances]
        self.coefficients = dict(zip(names, coefficients))
        self.masses = {substance.text: substance.mass(masses)
                       for substance in reaction.substances}
        self.reactants = names[:reaction.reactant_count]
        self.products = names[reaction.reactant_count:]
        self.check_entries(reaction.entries)

        self.stock = self.total_moles(reaction.entries, "have")
        self.obtained = self.total_moles(reaction.entries, "got")
        self.needs = {}
        for entry in reaction.entries:
            if entry.keyword == "want":
                wanted = entry.amount.in_moles(self.masses[entry.formula])
                extent = wanted / self.coefficients[entry.formula] / entry.fraction_obtained
                self.needs = {name: self.coefficients[name] * extent for name in self.reactants}

    @staticmethod
    def check_substances(reaction, masses):
        for substance in reaction.substances:
            for symbol, _ in substance.atoms:
                if symbol not in masses:
                    raise Problem(f"unknown element {symbol}")
        seen = set()
        for substance in reaction.substances:
            if substance.text in seen:
                raise Problem(f"{substance.text} occurs twice")
            seen.add(substance.text)

    def check_entries(self, entries):
        has_stock = any(entry.keyword == "have" for entry in entries)
        for entry in entries:
            text = f"{entry.keyword} {entry.formula}"
            if entry.keyword == "have":
                if entry.formula not in self.reactants:
                    raise Problem(f"{text}: not a reactant")
            elif entry.formula not in self.products:
                raise Problem(f"{text}: not a product")
            elif entry.keyword == "got" and not has_stock:
                raise Problem(f"{text}: nothing in stock")

    def total_moles(self, entries, keyword):
        totals = {}
        for entry in entries:
            if entry.keyword == keyword:
                moles = entry.amount.in_moles(self.masses[entry.formula])
                totals[entry.formula] = totals.get(entry.formula, 0) + moles
        return totals

    def lines(self):
        lines = [f"{self.side(self.reactants)} -> {self.side(self.products)}"]
        lines += [f"mass {name} {fixed(mass, 3)} g/mol" for name, mass in self.masses.items()]
        if self.stock:
            lines += self.stock_lines()
        lines += [self.amount_line("need", name, moles) for name, moles in self.needs.items()]
        return lines

    def side(self, names):
        return " + ".join(name if self.coefficients[name] == 1
                          else f"{self.coefficients[name]} {name}" for name in names)

    def stock_lines(self):
        stocked = [name for name in self.reactants if name in self.stock]
        limiting = min(stocked, key=lambda name: self.stock[name] / self.coefficients[name])
        extent = self.stock[limiting] / self.coefficients[limiting]
        expected = {name: self.coefficients[name] * extent for name in self.products}
        lines = [f"limiting {limiting}"]
        lines += [self.amount_line("left", name,
                                   self.stock[name] - self.coefficients[name] * extent)
                  for name in stocked]
        lines += [self.amount_line("expect", name, moles) for name, moles in expected.items()]
        lines += [f"yield {name} {fixed(100 * self.obtained[name] / expected[name], 1)} %"
                  for name in self.products if name in self.obtained]
        return lines

    def amount_line(self, keyword, name, moles):
        return f"{keyword} {name} {fixed(moles, 4)} mol {fixed(moles * self.masses[name], 3)} g"


def shopping_lines(calculations):
    needs = {}      # substance -> [mol, g]
    for calculation in calculations:
        for name, moles in calculation.needs.items():
            if name != ELECTRON:
                total = needs.setdefault(name, [Fraction(0), Fraction(0)])
                total[0] += moles
                total[1] += moles * calculation.masses[name]
    width = max(map(len, needs), default=0)
    return [f"{name:<{width}} {fixed(moles, 4):>12} mol {fixed(grams, 3):>12} g"
            for name, (moles, grams) in sorted(needs.items())]


def read_worksheet(paths):
    """Raise OSError if a file cannot be read."""
    if paths:
        texts = []
        for path in paths:
            with open(path, "rb") as file:
                texts.append((path, file.read()))
    else:
        texts = [("-", sys.stdin.buffer.read())]
    worksheet = Worksheet()
    for name, data in texts:
        worksheet.read(name, data.decode("utf-8", "surrogateescape"))
    return worksheet


def main(arguments):
    if any(argument.startswith("-") for argument in arguments):
        return 2
    try:
        worksheet = read_worksheet(arguments)
    except (OSError, ValueError):
        return 2
    if worksheet.faults:
        for file_name, number in worksheet.faults:
            print(f"{file_name}:{number}: not understood")
        return 2

    masses = MASSES | worksheet.new_masses
    status = 0
    calculations = []
    for reaction in worksheet.reactions:
        print(f"reaction {reaction.name}")
        try:
            calculation = Calculation(reaction, masses)
        except Problem as problem:
            print(f"  problem: {problem}")
            status = 1
            continue
        calculations.append(calculation)
        for line in calculation.lines():
            print(f"  {line}")
    if any(calculation.needs for calculation in calculations):
        print("shopping list")
        for line in shopping_lines(calculations):
            print(f"  {line}")
    return status


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
