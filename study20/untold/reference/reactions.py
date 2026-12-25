"""Balance chemical equations and do the arithmetic of a bench worksheet."""

import re
import sys
from fractions import Fraction
from math import gcd, lcm

ATOMIC_MASSES = """
H 1.008 He 4.0026 Li 6.94 B 10.81 C 12.011 N 14.007 O 15.999 F 18.998
Na 22.990 Mg 24.305 Al 26.982 Si 28.085 P 30.974 S 32.06 Cl 35.45
K 39.098 Ca 40.078 Cr 51.996 Mn 54.938 Fe 55.845 Co 58.933 Ni 58.693
Cu 63.546 Zn 65.38 Br 79.904 Ag 107.87 Sn 118.71 I 126.90 Ba 137.33 Pb 207.2
"""
ELECTRON = "e^-"
GRAMS = {"kg": Fraction(1000), "g": Fraction(1), "mg": Fraction(1, 1000)}
MOLES = {"mol": Fraction(1), "mmol": Fraction(1, 1000)}
LITRES = {"L": Fraction(1), "mL": Fraction(1, 1000)}
CLOSING = {"(": ")", "[": "]"}

NUMBER = re.compile(r"[0-9]+(\.[0-9]+)?")
INTEGER = re.compile(r"[1-9][0-9]*")
SYMBOL = re.compile(r"[A-Z][a-z]?")
CHARGE = re.compile(r"\^([1-9][0-9]*)?([+-])")
NAME = re.compile(r"[A-Za-z0-9_-]+:")


class Faulty(Exception):
    """A worksheet line that does not have one of the allowed forms."""


class Problem(Exception):
    """A reaction that cannot be calculated."""


class Substance:
    """A formula: how many atoms of each element, and the charge."""

    def __init__(self, text):
        self.text = text
        self.atoms = {}
        self.charge = 0
        if text == ELECTRON:
            self.charge = -1
            return
        body, caret, _ = text.partition("^")
        if caret:
            match = CHARGE.fullmatch(text[len(body):])
            if not match:
                raise Faulty
            size = int(match[1] or 1)
            self.charge = size if match[2] == "+" else -size
        for index, part in enumerate(body.split(".")):
            factor, pos = (1, 0) if index == 0 else read_count(part, 0)
            atoms, pos = read_units(part, pos, None)
            if pos != len(part):
                raise Faulty
            add_atoms(self.atoms, atoms, factor)

    def molar_mass(self, masses):
        return sum((masses[s] * n for s, n in self.atoms.items()), Fraction(0))


def add_atoms(total, atoms, factor):
    for symbol, count in atoms.items():
        total[symbol] = total.get(symbol, 0) + count * factor


def read_count(text, pos):
    match = INTEGER.match(text, pos)
    return (int(match[0]), match.end()) if match else (1, pos)


def read_units(text, pos, closing):
    """Read one or more units up to the closing bracket or the end."""
    atoms = {}
    start = pos
    while pos < len(text) and text[pos] != closing:
        if text[pos] in CLOSING:
            inner, pos = read_units(text, pos + 1, CLOSING[text[pos]])
            pos += 1
        else:
            match = SYMBOL.match(text, pos)
            if not match:
                raise Faulty
            inner, pos = {match[0]: 1}, match.end()
        count, pos = read_count(text, pos)
        add_atoms(atoms, inner, count)
    if pos == start or (closing and pos == len(text)):
        raise Faulty
    return atoms, pos


class Amount:
    """An amount in grams or in moles."""

    def __init__(self, grams=None, moles=None):
        self.grams = grams
        self.moles = moles

    def in_moles(self, molar_mass):
        return self.moles if self.grams is None else self.grams / molar_mass


class Entry:
    """A have, got or want line."""

    def __init__(self, kind, substance, amount, percent=Fraction(100)):
        self.kind = kind
        self.substance = substance
        self.amount = amount
        self.percent = percent


class Reaction:
    def __init__(self, name="", left=(), right=()):
        self.name = name
        self.left = [substance for _, substance in left]
        self.right = [substance for _, substance in right]
        self.written = [count for count, _ in [*left, *right]]
        self.entries = []

    def substances(self):
        return self.left + self.right


# ---------------------------------------------------------------- worksheet

def read_number(word):
    if not NUMBER.fullmatch(word) or Fraction(word) == 0:
        raise Faulty
    return Fraction(word)


def read_amount(words):
    if len(words) == 2:
        value, unit = read_number(words[0]), words[1]
        if unit in GRAMS:
            return Amount(grams=value * GRAMS[unit])
        if unit in MOLES:
            return Amount(moles=value * MOLES[unit])
    if len(words) == 4 and words[1] in LITRES and words[3] == "M":
        volume = read_number(words[0]) * LITRES[words[1]]
        return Amount(moles=volume * read_number(words[2]))
    raise Faulty


def read_formula(word):
    if word == ELECTRON:
        raise Faulty
    return Substance(word)


def read_side(words):
    terms = [[]]
    for word in words:
        if word == "+":
            terms.append([])
        else:
            terms[-1].append(word)
    side = []
    for term in terms:
        count = None
        if len(term) == 2 and INTEGER.fullmatch(term[0]):
            count = int(term.pop(0))
        if len(term) != 1:
            raise Faulty
        side.append((count, Substance(term[0])))
    return side


class Worksheet:
    def __init__(self):
        words = ATOMIC_MASSES.split()
        self.masses = dict(zip(words[::2], map(Fraction, words[1::2])))
        self.replaced = set()
        self.reactions = []

    def read_line(self, words):
        keyword, rest = words[0], words[1:]
        if keyword == "mass":
            self.read_mass(rest)
        elif keyword == "reaction":
            self.reactions.append(Reaction())  # owns later lines even if faulty
            self.reactions[-1] = self.read_reaction(rest)
        elif keyword in ("have", "got", "want"):
            self.read_entry(keyword, rest)
        else:
            raise Faulty

    def read_mass(self, words):
        if len(words) != 2 or not SYMBOL.fullmatch(words[0]):
            raise Faulty
        symbol, value = words[0], read_number(words[1])
        if symbol in self.replaced:
            raise Faulty
        self.replaced.add(symbol)
        self.masses[symbol] = value

    def read_reaction(self, words):
        if not words or not NAME.fullmatch(words[0]) or words.count("->") != 1:
            raise Faulty
        arrow = words.index("->")
        return Reaction(words[0][:-1], read_side(words[1:arrow]),
                        read_side(words[arrow + 1:]))

    def read_entry(self, kind, words):
        if not self.reactions or not words:
            raise Faulty
        entries = self.reactions[-1].entries
        substance, words = read_formula(words[0]), words[1:]
        percent = Fraction(100)
        if kind == "want":
            if any(entry.kind == "want" for entry in entries):
                raise Faulty
            if len(words) > 3 and words[-3] == "at" and words[-1] == "%":
                percent = read_number(words[-2])
                if percent > 100:
                    raise Faulty
                words = words[:-3]
        entries.append(Entry(kind, substance, read_amount(words), percent))


def read_worksheet(sources):
    """Read (name, text) pairs; return the worksheet and the faulty places."""
    sheet = Worksheet()
    faults = []
    for name, text in sources:
        for number, line in enumerate(text.split("\n"), 1):
            words = line.partition("#")[0].split()
            if not words:
                continue
            try:
                sheet.read_line(words)
            except Faulty:
                faults.append(f"{name}:{number}: not understood")
    return sheet, faults


# ---------------------------------------------------------------- balancing

def conservation_rows(reaction):
    """One row per element and one for the charge; right-hand side negative."""
    signed = [(1, s) for s in reaction.left] + [(-1, s) for s in reaction.right]
    symbols = dict.fromkeys(a for _, s in signed for a in s.atoms)
    rows = [[sign * s.atoms.get(a, 0) for sign, s in signed] for a in symbols]
    rows.append([sign * s.charge for sign, s in signed])
    return rows


def null_space(rows, width):
    """Return a basis of the solutions of rows * x = 0."""
    rows = [[Fraction(value) for value in row] for row in rows]
    pivots = []
    for column in range(width):
        rank = len(pivots)
        found = next((r for r in range(rank, len(rows)) if rows[r][column]), None)
        if found is None:
            continue
        rows[rank], rows[found] = rows[found], rows[rank]
        pivot = rows[rank][column]
        rows[rank] = [value / pivot for value in rows[rank]]
        for r, row in enumerate(rows):
            if r != rank and row[column]:
                factor = row[column]
                rows[r] = [a - factor * b for a, b in zip(row, rows[rank])]
        pivots.append(column)
    basis = []
    for free in (c for c in range(width) if c not in pivots):
        vector = [Fraction(0)] * width
        vector[free] = Fraction(1)
        for r, column in enumerate(pivots):
            vector[column] = -rows[r][free]
        basis.append(vector)
    return basis


def balance(reaction):
    """Return the coefficients of all substances, left side first."""
    rows = conservation_rows(reaction)
    if any(reaction.written):
        counts = [count or 1 for count in reaction.written]
        if any(sum(a * c for a, c in zip(row, counts)) for row in rows):
            raise Problem("not balanced")
        return counts
    basis = null_space(rows, len(reaction.written))
    if len(basis) > 1:
        raise Problem("more than one way to balance")
    if not basis or min(basis[0]) <= 0 <= max(basis[0]):
        raise Problem("cannot be balanced")
    scale = lcm(*(value.denominator for value in basis[0]))
    whole = [abs(int(value * scale)) for value in basis[0]]
    divisor = gcd(*whole)
    return [value // divisor for value in whole]


# ---------------------------------------------------------------- calculation

def decimal(value, places):
    """Write a number that is not negative, rounded half up."""
    scaled = (value * 10 ** places * 2 + 1) // 2
    digits = str(scaled).rjust(places + 1, "0")
    return f"{digits[:-places]}.{digits[-places:]}"


def check_substances(reaction, masses):
    for substance in reaction.substances():
        for symbol in SYMBOL.findall(substance.text):
            if symbol not in masses:
                raise Problem(f"unknown element {symbol}")
    seen = set()
    for substance in reaction.substances():
        if substance.text in seen:
            raise Problem(f"{substance.text} occurs twice")
        seen.add(substance.text)


def check_entries(reaction):
    left = {s.text for s in reaction.left}
    right = {s.text for s in reaction.right}
    stocked = any(entry.kind == "have" for entry in reaction.entries)
    for entry in reaction.entries:
        text = entry.substance.text
        if entry.kind == "have" and text not in left:
            raise Problem(f"have {text}: not a reactant")
        if entry.kind != "have" and text not in right:
            raise Problem(f"{entry.kind} {text}: not a product")
        if entry.kind == "got" and not stocked:
            raise Problem(f"got {text}: nothing in stock")


def equation_text(reaction, counts):
    terms = [s.text if n == 1 else f"{n} {s.text}"
             for n, s in zip(counts, reaction.substances())]
    split = len(reaction.left)
    return f"{' + '.join(terms[:split])} -> {' + '.join(terms[split:])}"


def calculate(reaction, masses, shopping):
    """Return the output lines of a reaction; add its needs to shopping."""
    check_substances(reaction, masses)
    counts = {s.text: n for s, n in zip(reaction.substances(), balance(reaction))}
    check_entries(reaction)
    molar = {s.text: s.molar_mass(masses) for s in reaction.substances()}
    left = [s.text for s in reaction.left]
    right = [s.text for s in reaction.right]

    def line(word, text, moles):
        grams = moles * molar[text]
        return f"{word} {text} {decimal(moles, 4)} mol {decimal(grams, 3)} g"

    def total(kind):
        sums = {}
        for entry in reaction.entries:
            if entry.kind == kind:
                text = entry.substance.text
                sums[text] = sums.get(text, 0) + entry.amount.in_moles(molar[text])
        return sums

    lines = [equation_text(reaction, counts.values())]
    lines += [f"mass {text} {decimal(molar[text], 3)} g/mol" for text in counts]

    stock, got = total("have"), total("got")
    if stock:
        in_order = [text for text in left if text in stock]
        limiting = min(in_order, key=lambda text: stock[text] / counts[text])
        extent = stock[limiting] / counts[limiting]
        lines.append(f"limiting {limiting}")
        for text in in_order:
            lines.append(line("left", text, stock[text] - extent * counts[text]))
        for text in right:
            lines.append(line("expect", text, extent * counts[text]))
        for text in right:
            if text in got:
                percent = got[text] / (extent * counts[text]) * 100
                lines.append(f"yield {text} {decimal(percent, 1)} %")

    for entry in reaction.entries:
        if entry.kind == "want":
            text = entry.substance.text
            extent = entry.amount.in_moles(molar[text]) / counts[text]
            extent /= entry.percent / 100
            for text in left:
                moles = extent * counts[text]
                lines.append(line("need", text, moles))
                if text != ELECTRON:
                    old_moles, old_grams = shopping.get(text, (0, 0))
                    shopping[text] = (old_moles + moles,
                                      old_grams + moles * molar[text])
    return lines


def report(sheet):
    """Print everything; return the exit status."""
    status = 0
    shopping = {}
    wanted = False
    for reaction in sheet.reactions:
        print(f"reaction {reaction.name}")
        try:
            lines = calculate(reaction, sheet.masses, shopping)
            wanted = wanted or any(e.kind == "want" for e in reaction.entries)
        except Problem as problem:
            lines = [f"problem: {problem}"]
            status = 1
        for line in lines:
            print(f"  {line}")
    if wanted:
        print("shopping list")
        width = max(map(len, shopping), default=0)
        for text in sorted(shopping):
            moles, grams = shopping[text]
            print(f"  {text:<{width}} {decimal(moles, 4):>12} mol"
                  f" {decimal(grams, 3):>12} g")
    return status


def main(arguments):
    if any(argument.startswith("-") for argument in arguments):
        print("usage: reactions.py [FILE...]", file=sys.stderr)
        return 2
    try:
        sources = []
        for name in arguments:
            with open(name, encoding="ascii") as file:
                sources.append((name, file.read()))
        if not arguments:
            sources.append(("-", sys.stdin.read()))
    except (OSError, UnicodeDecodeError) as error:
        print(f"reactions.py: {error}", file=sys.stderr)
        return 2
    sheet, faults = read_worksheet(sources)
    if faults:
        print("\n".join(faults))
        return 2
    return report(sheet)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
