"""REACTIONS - a calculator for the chemistry bench (see reactions.txt)."""

import re
import sys
from fractions import Fraction
from math import gcd, lcm

ELECTRON = "e^-"
MASSES = {symbol: Fraction(mass) for symbol, mass in (item.split() for item in """
    H 1.008, He 4.0026, Li 6.94, B 10.81, C 12.011, N 14.007, O 15.999, F 18.998, Na 22.990,
    Mg 24.305, Al 26.982, Si 28.085, P 30.974, S 32.06, Cl 35.45, K 39.098, Ca 40.078,
    Cr 51.996, Mn 54.938, Fe 55.845, Co 58.933, Ni 58.693, Cu 63.546, Zn 65.38, Br 79.904,
    Ag 107.87, Sn 118.71, I 126.90, Ba 137.33, Pb 207.2""".split(","))}
GRAMS = {"kg": Fraction(1000), "g": Fraction(1), "mg": Fraction(1, 1000)}
MOLES = {"mol": Fraction(1), "mmol": Fraction(1, 1000)}
LITRES = {"L": Fraction(1), "mL": Fraction(1, 1000)}

SYMBOL = re.compile(r"[A-Z][a-z]?")
INTEGER = re.compile(r"[1-9][0-9]*")
FORMULA_TOKEN = re.compile(r"([A-Z][a-z]?)|([1-9][0-9]*)|([(\[])|([)\]])|(\.)")
CHARGE = re.compile(r"([1-9][0-9]*)?([+-])")


class Faulty(Exception):
    """A line that is not understood."""


class Problem(Exception):
    """Something wrong with a reaction; the text says what."""


def require(condition):
    if not condition:
        raise Faulty


# ---------------------------------------------------------------- worksheet

class Substance:
    def __init__(self, text):
        self.text = text
        if text == ELECTRON:
            self.atoms, self.charge = {}, -1
        else:
            self.atoms, self.charge = parse_formula(text)

    def mass(self, masses):
        return sum((count * masses[symbol] for symbol, count in self.atoms.items()), Fraction(0))


def parse_formula(text):
    """Returns ({symbol: count} in reading order, charge)."""
    body, caret, charge_text = text.partition("^")
    charge = 0
    if caret:
        match = CHARGE.fullmatch(charge_text)
        require(match)
        charge = int(match[1] or 1) * (1 if match[2] == "+" else -1)

    total = {}
    for number, part in enumerate(body.split(".")):
        factor = 1
        match = INTEGER.match(part)
        if match and number > 0:
            factor = int(match[0])
            part = part[match.end():]
        add_atoms(total, parse_part(part), factor)
    return total, charge


def parse_part(text):
    """Atoms of one part of a formula, without the number in front of it."""
    stack = [("", {})]  # (closing bracket, atoms so far) of every open group
    unit = None         # atoms of the last unit, while a number may follow it
    position = 0
    while position < len(text):
        match = FORMULA_TOKEN.match(text, position)
        require(match)
        symbol, number, opening, closing, _ = match.groups()
        position = match.end()
        if number:
            require(unit is not None)
            add_atoms(stack[-1][1], unit, int(number) - 1)
            unit = None
        elif symbol:
            unit = {symbol: 1}
            add_atoms(stack[-1][1], unit, 1)
        elif opening:
            stack.append((")" if opening == "(" else "]", {}))
            unit = None
        else:
            require(closing and closing == stack[-1][0] and stack[-1][1])
            unit = stack.pop()[1]
            add_atoms(stack[-1][1], unit, 1)
    require(len(stack) == 1 and stack[0][1])
    return stack[0][1]


def add_atoms(total, atoms, factor):
    for symbol, count in atoms.items():
        total[symbol] = total.get(symbol, 0) + count * factor


class Amount:
    def __init__(self, grams=None, moles=None):
        self.grams = grams
        self.moles = moles

    def in_moles(self, molar_mass):
        return self.grams / molar_mass if self.moles is None else self.moles


def parse_number(word):
    require(re.fullmatch(r"[0-9]+(\.[0-9]+)?", word))
    value = Fraction(word)
    require(value > 0)
    return value


def parse_amount(words):
    if len(words) == 2:
        value, unit = parse_number(words[0]), words[1]
        if unit in GRAMS:
            return Amount(grams=value * GRAMS[unit])
        require(unit in MOLES)
        return Amount(moles=value * MOLES[unit])
    require(len(words) == 4 and words[1] in LITRES and words[3] == "M")
    return Amount(moles=parse_number(words[0]) * LITRES[words[1]] * parse_number(words[2]))


class Entry:
    """A line with have, got or want."""

    def __init__(self, keyword, formula, amount, fraction=Fraction(1)):
        self.keyword = keyword
        self.formula = formula
        self.amount = amount
        self.fraction = fraction  # of the expected product that is obtained


def parse_entry(words):
    require(len(words) >= 2)
    keyword, formula, rest = words[0], words[1], words[2:]
    parse_formula(formula)
    fraction = Fraction(1)
    if keyword == "want" and "at" in rest:
        place = rest.index("at")
        require(len(rest) == place + 3 and rest[-1] == "%")
        percent = parse_number(rest[place + 1])
        require(percent <= 100)
        fraction = percent / 100
        rest = rest[:place]
    return Entry(keyword, formula, parse_amount(rest), fraction)


class Term:
    def __init__(self, words):
        require(len(words) in (1, 2))
        self.coefficient = None  # as written
        if len(words) == 2:
            require(INTEGER.fullmatch(words[0]))
            self.coefficient = int(words[0])
        self.substance = Substance(words[-1])


class Reaction:
    def __init__(self, words):
        require(len(words) >= 2 and re.fullmatch(r"[A-Za-z0-9_-]+:", words[1]))
        self.name = words[1][:-1]
        equation = words[2:]
        require(equation.count("->") == 1)
        arrow = equation.index("->")
        self.left = parse_side(equation[:arrow])
        self.right = parse_side(equation[arrow + 1:])


def parse_side(words):
    terms = [[]]
    for word in words:
        if word == "+":
            terms.append([])
        else:
            terms[-1].append(word)
    return [Term(term) for term in terms]


class Worksheet:
    def __init__(self):
        self.masses = dict(MASSES)
        self.reactions = []  # (reaction, its entries)
        self.faults = []
        self._set_masses = set()
        self._entries = None  # of the nearest reaction line, even a faulty one

    def read(self, name, lines):
        for number, line in enumerate(lines, 1):
            words = [w for w in re.split(r"[ \t]+", line.rstrip("\n").partition("#")[0]) if w]
            if words:
                try:
                    self._read_line(words)
                except Faulty:
                    self.faults.append("%s:%d: not understood" % (name, number))

    def _read_line(self, words):
        if words[0] == "mass":
            require(len(words) == 3 and SYMBOL.fullmatch(words[1]))
            require(words[1] not in self._set_masses)
            self.masses[words[1]] = parse_number(words[2])
            self._set_masses.add(words[1])
        elif words[0] == "reaction":
            self._entries = []
            self.reactions.append((Reaction(words), self._entries))
        else:
            require(words[0] in ("have", "got", "want") and self._entries is not None)
            entry = parse_entry(words)
            if entry.keyword == "want":
                require(all(other.keyword != "want" for other in self._entries))
            self._entries.append(entry)


# ---------------------------------------------------------------- balancing

def balance_rows(reaction):
    """One row for each element and one for the charge; each has a number for
    every term, negative on the right side."""
    terms = [(t.substance, 1) for t in reaction.left] + [(t.substance, -1) for t in reaction.right]
    symbols = dict.fromkeys(symbol for substance, _ in terms for symbol in substance.atoms)
    rows = [[sign * substance.atoms.get(symbol, 0) for substance, sign in terms]
            for symbol in symbols]
    rows.append([sign * substance.charge for substance, sign in terms])
    return rows


def find_coefficients(rows):
    """The smallest whole positive solution of rows x coefficients = 0."""
    size = len(rows[0])
    rows = [[Fraction(value) for value in row] for row in rows]
    pivots = []
    for column in range(size):
        rank = len(pivots)
        pivot = next((r for r in range(rank, len(rows)) if rows[r][column]), None)
        if pivot is None:
            continue
        rows[rank], rows[pivot] = rows[pivot], rows[rank]
        lead = rows[rank][column]
        rows[rank] = [value / lead for value in rows[rank]]
        for r, row in enumerate(rows):
            if r != rank and row[column]:
                factor = row[column]
                rows[r] = [a - factor * b for a, b in zip(row, rows[rank])]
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


def coefficients_of(reaction):
    written = [term.coefficient for term in reaction.left + reaction.right]
    rows = balance_rows(reaction)
    if all(value is None for value in written):
        return find_coefficients(rows)
    coefficients = [value or 1 for value in written]
    if any(sum(a * b for a, b in zip(row, coefficients)) for row in rows):
        raise Problem("not balanced")
    return coefficients


# ---------------------------------------------------------------- results

def rounded(value, places):
    """A number that is not negative with fixed decimals, rounded half up."""
    scaled = value * 10 ** places
    units = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    whole, part = divmod(units, 10 ** places)
    return "%d.%0*d" % (whole, places, part)


class Calculation:
    """A reaction without a problem, with coefficients and masses."""

    def __init__(self, reaction, entries, masses):
        self.check_substances(reaction, masses)
        terms = reaction.left + reaction.right
        self.coefficients = dict(zip((term.substance.text for term in terms),
                                     coefficients_of(reaction)))
        self.masses = {term.substance.text: term.substance.mass(masses) for term in terms}
        self.reactants = [term.substance.text for term in reaction.left]
        self.products = [term.substance.text for term in reaction.right]
        self.check_entries(entries)
        self.stock = self.added_up(entries, "have")
        self.obtained = self.added_up(entries, "got")
        self.needs = {}
        for entry in entries:
            if entry.keyword == "want":
                self.needs = self.find_needs(entry)

    @staticmethod
    def check_substances(reaction, masses):
        substances = [term.substance for term in reaction.left + reaction.right]
        for substance in substances:
            for symbol in substance.atoms:
                if symbol not in masses:
                    raise Problem("unknown element " + symbol)
        seen = set()
        for substance in substances:
            if substance.text in seen:
                raise Problem(substance.text + " occurs twice")
            seen.add(substance.text)

    def check_entries(self, entries):
        in_stock = any(entry.keyword == "have" for entry in entries)
        for entry in entries:
            side, name = ((self.reactants, "reactant") if entry.keyword == "have"
                          else (self.products, "product"))
            if entry.formula not in side:
                raise Problem("%s %s: not a %s" % (entry.keyword, entry.formula, name))
            if entry.keyword == "got" and not in_stock:
                raise Problem("got %s: nothing in stock" % entry.formula)

    def added_up(self, entries, keyword):
        """Moles of each substance in the lines with the keyword."""
        total = {}
        for entry in entries:
            if entry.keyword == keyword:
                moles = entry.amount.in_moles(self.masses[entry.formula])
                total[entry.formula] = total.get(entry.formula, 0) + moles
        return total

    def find_needs(self, want):
        moles = want.amount.in_moles(self.masses[want.formula]) / want.fraction
        extent = moles / self.coefficients[want.formula]
        return {name: extent * self.coefficients[name] for name in self.reactants}

    def lines(self):
        yield "%s -> %s" % (self.side_text(self.reactants), self.side_text(self.products))
        for name, mass in self.masses.items():
            yield "mass %s %s g/mol" % (name, rounded(mass, 3))
        if self.stock:
            yield from self.stock_lines()
        for name, moles in self.needs.items():
            yield self.quantity("need", name, moles)

    def side_text(self, names):
        return " + ".join(name if self.coefficients[name] == 1
                          else "%d %s" % (self.coefficients[name], name) for name in names)

    def stock_lines(self):
        stocked = [name for name in self.reactants if name in self.stock]
        limiting = min(stocked, key=lambda name: self.stock[name] / self.coefficients[name])
        extent = self.stock[limiting] / self.coefficients[limiting]
        yield "limiting " + limiting
        for name in stocked:
            yield self.quantity("left", name, self.stock[name] - extent * self.coefficients[name])
        for name in self.products:
            yield self.quantity("expect", name, extent * self.coefficients[name])
        for name in self.products:
            if name in self.obtained:
                share = self.obtained[name] / (extent * self.coefficients[name])
                yield "yield %s %s %%" % (name, rounded(share * 100, 1))

    def quantity(self, word, name, moles):
        return "%s %s %s mol %s g" % (word, name, rounded(moles, 4),
                                      rounded(moles * self.masses[name], 3))


def shopping_list(calculations):
    needs = {}  # substance -> [moles, grams]
    for calculation in calculations:
        for name, moles in calculation.needs.items():
            if name != ELECTRON:
                entry = needs.setdefault(name, [Fraction(0), Fraction(0)])
                entry[0] += moles
                entry[1] += moles * calculation.masses[name]
    width = max(map(len, needs), default=0)
    for name in sorted(needs):
        moles, grams = needs[name]
        yield "%-*s %12s mol %12s g" % (width, name, rounded(moles, 4), rounded(grams, 3))


def print_results(worksheet):
    """Prints everything and returns the exit status."""
    status = 0
    wanted = []
    for reaction, entries in worksheet.reactions:
        print("reaction " + reaction.name)
        try:
            calculation = Calculation(reaction, entries, worksheet.masses)
        except Problem as problem:
            print("  problem: %s" % problem)
            status = 1
            continue
        for line in calculation.lines():
            print("  " + line)
        if calculation.needs:
            wanted.append(calculation)
    if wanted:
        print("shopping list")
        for line in shopping_list(wanted):
            print("  " + line)
    return status


def main(paths):
    if any(path.startswith("-") for path in paths):
        return 2
    sys.set_int_max_str_digits(0)
    sys.stdin.reconfigure(encoding="latin-1")
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    sources = []
    try:
        for path in paths:
            with open(path, encoding="latin-1") as handle:
                sources.append((path, handle.readlines()))
        if not paths:
            sources.append(("-", sys.stdin.readlines()))
    except (OSError, ValueError):
        return 2
    worksheet = Worksheet()
    for name, lines in sources:
        worksheet.read(name, lines)
    if worksheet.faults:
        print("\n".join(worksheet.faults))
        return 2
    return print_results(worksheet)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
