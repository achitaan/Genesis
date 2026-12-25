#!/usr/bin/env python3
"""reactions: a calculator for the chemistry bench (see reactions.txt)."""
import math
import re
import sys
from fractions import Fraction

ELECTRON = "e^-"
NUMBER = re.compile(r"[0-9]+(\.[0-9]+)?\Z")
INTEGER = re.compile(r"[1-9][0-9]*\Z")
NAME = re.compile(r"[A-Za-z0-9_-]+:\Z")
SYMBOL = re.compile(r"[A-Z][a-z]?\Z")
FORMULA_TOKEN = re.compile(r"[A-Z][a-z]?|[0-9]+|[()\[\].]")
CHARGE = re.compile(r"\^([1-9][0-9]*)?([+-])\Z")
MASS_UNITS = {"kg": Fraction(1000), "g": Fraction(1), "mg": Fraction(1, 1000)}
MOLE_UNITS = {"mol": Fraction(1), "mmol": Fraction(1, 1000)}
VOLUME_UNITS = {"L": Fraction(1), "mL": Fraction(1, 1000)}

DEFAULT_MASSES = """H 1.008, He 4.0026, Li 6.94, B 10.81, C 12.011, N 14.007, O 15.999,
F 18.998, Na 22.990, Mg 24.305, Al 26.982, Si 28.085, P 30.974, S 32.06, Cl 35.45, K 39.098,
Ca 40.078, Cr 51.996, Mn 54.938, Fe 55.845, Co 58.933, Ni 58.693, Cu 63.546, Zn 65.38,
Br 79.904, Ag 107.87, Sn 118.71, I 126.90, Ba 137.33, Pb 207.2"""


class Faulty(Exception):
    pass


def require(truth):
    if not truth:
        raise Faulty()


class Substance:
    """A formula or the electron: element counts (in reading order) and charge."""

    def __init__(self, text):
        self.text = text
        self.charge = 0
        if text == ELECTRON:
            self.charge = -1
            self.atoms = {}
            return
        body, caret, rest = text.partition("^")
        if caret:
            match = CHARGE.match(caret + rest)
            require(match)
            size = int(match.group(1) or 1)
            self.charge = size if match.group(2) == "+" else -size
        self.atoms = count_atoms(body)


def count_atoms(body):
    """Atoms of a formula without charge. Elements keep their first position."""
    tokens = FORMULA_TOKEN.findall(body)
    require(tokens and "".join(tokens) == body)
    order = {}
    totals = {}
    stack = []           # (opening bracket, counts outside it)
    current = {}
    factor = 1           # multiplier of the current part
    last = None          # counts of the unit just read, which a number may multiply
    at_part_start = False

    def add(target, source, times=1):
        for element, number in source.items():
            target[element] = target.get(element, 0) + number * times

    def close_unit():
        nonlocal last
        if last is not None:
            add(current, last)
            last = None

    for token in tokens:
        if token[0].isdigit():
            require(INTEGER.match(token))
            if at_part_start:
                factor = int(token)
                at_part_start = False
            else:
                require(last is not None)
                add(current, last, int(token))
                last = None
            continue
        at_part_start = False
        close_unit()
        if token in "([":
            stack.append((token, current))
            current = {}
        elif token in ")]":
            require(stack and current and stack[-1][0] == ("(" if token == ")" else "["))
            last = current
            current = stack.pop()[1]
        elif token == ".":
            require(not stack and current)
            add(totals, current, factor)
            current, factor, at_part_start = {}, 1, True
        else:
            order.setdefault(token, None)
            last = {token: 1}
    close_unit()
    require(not stack and current)
    add(totals, current, factor)
    return {element: totals[element] for element in order}


class Reaction:
    def __init__(self, name):
        self.name = name
        self.reactants = []  # (coefficient or None, Substance)
        self.products = []
        self.notes = []      # (keyword, formula text, mol or (number, unit), percent)
        self.has_want = False


def number(word):
    require(NUMBER.match(word))
    value = Fraction(word)
    require(value > 0)
    return value


def parse_amount(words):
    """Returns (quantity, in_grams) for the words of an AMOUNT."""
    if len(words) == 2:
        value, unit = number(words[0]), words[1]
        if unit in MASS_UNITS:
            return value * MASS_UNITS[unit], True
        require(unit in MOLE_UNITS)
        return value * MOLE_UNITS[unit], False
    require(len(words) == 4 and words[1] in VOLUME_UNITS and words[3] == "M")
    return number(words[0]) * VOLUME_UNITS[words[1]] * number(words[2]), False


def parse_side(words):
    terms = []
    group = []
    for word in words + ["+"]:
        if word != "+":
            group.append(word)
            continue
        require(len(group) in (1, 2))
        coefficient = None
        if len(group) == 2:
            require(INTEGER.match(group[0]))
            coefficient = int(group[0])
        terms.append((coefficient, Substance(group[-1])))
        group = []
    return terms


class Worksheet:
    def __init__(self):
        self.masses = {}
        for entry in DEFAULT_MASSES.split(","):
            symbol, value = entry.split()
            self.masses[symbol] = Fraction(value)
        self.set_symbols = set()
        self.reactions = []
        self.current = None  # reaction of the nearest "reaction" line
        self.seen_reaction = False

    def add_line(self, words):
        keyword = words[0]
        if keyword == "mass":
            require(len(words) == 3 and SYMBOL.match(words[1]))
            value = number(words[2])
            require(words[1] not in self.set_symbols)
            self.set_symbols.add(words[1])
            self.masses[words[1]] = value
        elif keyword == "reaction":
            # A faulty reaction line still takes the lines below it.
            self.seen_reaction = True
            self.current = Reaction("")
            require(len(words) >= 2 and NAME.match(words[1]))
            rest = words[2:]
            require(rest.count("->") == 1)
            arrow = rest.index("->")
            self.current.name = words[1][:-1]
            self.current.reactants = parse_side(rest[:arrow])
            self.current.products = parse_side(rest[arrow + 1:])
            self.reactions.append(self.current)
        elif keyword in ("have", "got", "want"):
            require(self.seen_reaction and len(words) >= 4)
            formula = words[1]
            require(formula != ELECTRON)
            Substance(formula)
            amount_words = words[2:]
            percent = Fraction(100)
            if keyword == "want" and len(amount_words) > 3 and amount_words[-3] == "at":
                require(amount_words[-1] == "%")
                percent = number(amount_words[-2])
                require(percent <= 100)
                amount_words = amount_words[:-3]
            amount = parse_amount(amount_words)
            if keyword == "want":
                require(not self.current.has_want)
                self.current.has_want = True
            self.current.notes.append((keyword, formula, amount, percent))
        else:
            raise Faulty()


def nullspace(rows, width):
    """A basis of the solutions x of rows * x = 0."""
    rows = [[Fraction(v) for v in row] for row in rows]
    pivots = []
    rank = 0
    for column in range(width):
        found = next((r for r in range(rank, len(rows)) if rows[r][column]), None)
        if found is None:
            continue
        rows[rank], rows[found] = rows[found], rows[rank]
        pivot = rows[rank][column]
        rows[rank] = [v / pivot for v in rows[rank]]
        for r, row in enumerate(rows):
            if r != rank and row[column]:
                factor = row[column]
                rows[r] = [a - factor * b for a, b in zip(row, rows[rank])]
        pivots.append(column)
        rank += 1
    basis = []
    for free in (c for c in range(width) if c not in pivots):
        vector = [Fraction(0)] * width
        vector[free] = Fraction(1)
        for r, column in enumerate(pivots):
            vector[column] = -rows[r][free]
        basis.append(vector)
    return basis


class Problem(Exception):
    pass


def balance(reaction, masses):
    """The coefficients of all terms, reactants first."""
    terms = reaction.reactants + reaction.products
    for _, substance in terms:
        for element in substance.atoms:
            if element not in masses:
                raise Problem("unknown element %s" % element)
    seen = set()
    for _, substance in terms:
        if substance.text in seen:
            raise Problem("%s occurs twice" % substance.text)
        seen.add(substance.text)
    signs = [1] * len(reaction.reactants) + [-1] * len(reaction.products)
    elements = {e for _, s in terms for e in s.atoms}
    rows = [[sign * s.atoms.get(e, 0) for sign, (_, s) in zip(signs, terms)]
            for e in elements]
    rows.append([sign * s.charge for sign, (_, s) in zip(signs, terms)])
    if any(c is not None for c, _ in terms):
        given = [1 if c is None else c for c, _ in terms]
        if any(sum(a * b for a, b in zip(row, given)) for row in rows):
            raise Problem("not balanced")
        return given
    basis = nullspace(rows, len(terms))
    if len(basis) > 1:
        raise Problem("more than one way to balance")
    if not basis:
        raise Problem("cannot be balanced")
    vector = basis[0]
    if all(v < 0 for v in vector):
        vector = [-v for v in vector]
    if not all(v > 0 for v in vector):
        raise Problem("cannot be balanced")
    scale = math.lcm(*(v.denominator for v in vector))
    whole = [int(v * scale) for v in vector]
    divisor = math.gcd(*whole)
    return [v // divisor for v in whole]


def check_notes(reaction):
    reactants = {s.text for _, s in reaction.reactants}
    products = {s.text for _, s in reaction.products}
    stocked = any(note[0] == "have" for note in reaction.notes)
    for keyword, formula, _, _ in reaction.notes:
        if keyword == "have" and formula not in reactants:
            raise Problem("have %s: not a reactant" % formula)
        if keyword != "have" and formula not in products:
            raise Problem("%s %s: not a product" % (keyword, formula))
        if keyword == "got" and not stocked:
            raise Problem("got %s: nothing in stock" % formula)


def decimal(value, places):
    scaled = math.floor(value * 10 ** places + Fraction(1, 2))
    whole, part = divmod(scaled, 10 ** places)
    return "%d.%0*d" % (whole, places, part)


def equation(reaction, coefficients):
    texts = []
    for c, (_, s) in zip(coefficients, reaction.reactants + reaction.products):
        texts.append(s.text if c == 1 else "%d %s" % (c, s.text))
    split = len(reaction.reactants)
    return "%s -> %s" % (" + ".join(texts[:split]), " + ".join(texts[split:]))


def report(reaction, masses, shopping):
    """The indented lines of one reaction; adds its needs to shopping."""
    coefficients = balance(reaction, masses)
    check_notes(reaction)
    terms = [(c, s) for c, (_, s) in
             zip(coefficients, reaction.reactants + reaction.products)]
    reactants = terms[:len(reaction.reactants)]
    products = terms[len(reaction.reactants):]
    molar = {s.text: sum((masses[e] * n for e, n in s.atoms.items()), Fraction(0))
             for _, s in terms}

    def quantity(substance, mol):
        return "%s %s mol %s g" % (substance, decimal(mol, 4),
                                   decimal(mol * molar[substance], 3))

    lines = [equation(reaction, coefficients)]
    lines += ["mass %s %s g/mol" % (s.text, decimal(molar[s.text], 3)) for _, s in terms]

    totals = {"have": {}, "got": {}}
    want = None
    for keyword, formula, (value, in_grams), percent in reaction.notes:
        mol = value / molar[formula] if in_grams else value
        if keyword == "want":
            want = (formula, mol, percent)
        else:
            totals[keyword][formula] = totals[keyword].get(formula, 0) + mol
    stock, got = totals["have"], totals["got"]
    if stock:
        stocked = [(c, s.text) for c, s in reactants if s.text in stock]
        extent, limiting = None, None
        for c, text in stocked:
            if extent is None or stock[text] / c < extent:
                extent, limiting = stock[text] / c, text
        lines.append("limiting %s" % limiting)
        lines += ["left " + quantity(text, stock[text] - c * extent) for c, text in stocked]
        lines += ["expect " + quantity(s.text, c * extent) for c, s in products]
        lines += ["yield %s %s %%" % (s.text, decimal(got[s.text] / (c * extent) * 100, 1))
                  for c, s in products if s.text in got]
    if want:
        formula, mol, percent = want
        product_coefficient = next(c for c, s in products if s.text == formula)
        for c, s in reactants:
            need = mol * c / product_coefficient / (percent / 100)
            lines.append("need " + quantity(s.text, need))
            if s.text != ELECTRON:
                total, _ = shopping.get(s.text, (0, 0))
                shopping[s.text] = (total + need, molar[s.text])
    return lines


def read_sources(paths):
    """A list of (name, text), or None if a file cannot be read."""
    if not paths:
        return [("-", sys.stdin.buffer.read())]
    sources = []
    for path in paths:
        try:
            with open(path, "rb") as handle:
                sources.append((path, handle.read()))
        except (OSError, ValueError) as error:
            print("reactions: %s: %s" % (path, error), file=sys.stderr)
            return None
    return sources


def main(argv):
    if any(arg.startswith("-") for arg in argv):
        print("usage: reactions.py [FILE...]", file=sys.stderr)
        return 2
    sources = read_sources(argv)
    if sources is None:
        return 2
    sheet = Worksheet()
    faults = []
    for name, data in sources:
        for line_number, line in enumerate(data.decode("latin-1").split("\n"), 1):
            line = line.rstrip("\r").split("#", 1)[0]
            words = [w for w in re.split(r"[ \t]+", line) if w]
            if not words:
                continue
            try:
                sheet.add_line(words)
            except Faulty:
                faults.append("%s:%d: not understood" % (name, line_number))
    if faults:
        sys.stdout.reconfigure(errors="surrogateescape")
        print("\n".join(faults))
        return 2
    status = 0
    shopping = {}
    wanted = False
    for reaction in sheet.reactions:
        print("reaction %s" % reaction.name)
        try:
            lines = report(reaction, sheet.masses, shopping)
            wanted = wanted or reaction.has_want
        except Problem as problem:
            lines = ["problem: %s" % problem]
            status = 1
        for line in lines:
            print("  " + line)
    if wanted:
        print("shopping list")
        width = max((len(name) for name in shopping), default=0)
        for name in sorted(shopping):
            mol, molar = shopping[name]
            print("  %s %12s mol %12s g" % (name.ljust(width), decimal(mol, 4),
                                            decimal(mol * molar, 3)))
    return status


if __name__ == "__main__":
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.exit(main(sys.argv[1:]))
