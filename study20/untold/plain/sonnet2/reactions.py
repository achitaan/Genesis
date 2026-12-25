#!/usr/bin/env python3
"""A calculator for the chemistry bench: reactions.py [FILE...]"""
import re
import sys
from fractions import Fraction
from math import gcd, lcm

MASSES = """H 1.008, He 4.0026, Li 6.94, B 10.81, C 12.011, N 14.007, O 15.999, F 18.998,
Na 22.990, Mg 24.305, Al 26.982, Si 28.085, P 30.974, S 32.06, Cl 35.45, K 39.098, Ca 40.078,
Cr 51.996, Mn 54.938, Fe 55.845, Co 58.933, Ni 58.693, Cu 63.546, Zn 65.38, Br 79.904,
Ag 107.87, Sn 118.71, I 126.90, Ba 137.33, Pb 207.2"""
ELECTRON = "e^-"
NUMBER = re.compile(r"[0-9]+(\.[0-9]+)?")
INTEGER = re.compile(r"[1-9][0-9]*")
TOKEN = re.compile(r"[A-Z][a-z]?|[1-9][0-9]*|[()\[\]]")
CHARGE = re.compile(r"\^([1-9][0-9]*)?([+-])")
MASS_UNITS = {"kg": 1000, "g": 1, "mg": Fraction(1, 1000)}
MOLE_UNITS = {"mol": 1, "mmol": Fraction(1, 1000)}


class Faulty(Exception):
    pass


def require(condition):
    if not condition:
        raise Faulty()


def number(word):
    require(NUMBER.fullmatch(word))
    value = Fraction(word)
    require(value > 0)
    return value


class Substance:
    """A formula or the electron: its atoms (in order of appearance) and charge."""

    def __init__(self, text):
        self.text = text
        self.atoms = {}
        self.charge = 0
        if text == ELECTRON:
            self.charge = -1
            return
        body = text
        caret = text.find("^")
        if caret >= 0:
            match = CHARGE.fullmatch(text[caret:])
            require(match)
            self.charge = int(match.group(1) or 1) * (1 if match.group(2) == "+" else -1)
            body = text[:caret]
        for position, part in enumerate(body.split(".")):
            factor = 1
            leading = INTEGER.match(part)
            if position and leading:
                factor = int(leading.group())
                part = part[leading.end():]
            for symbol, count in parse_units(part).items():
                self.atoms[symbol] = self.atoms.get(symbol, 0) + count * factor


def parse_units(text):
    """Atom counts of one part of a formula."""
    tokens = TOKEN.findall(text)
    require(tokens and "".join(tokens) == text)
    stack = [({}, None)]  # (counts, expected closing bracket)
    last = None  # counts of the unit just read, still open for a multiplier

    def merge():
        if last is not None:
            counts = stack[-1][0]
            for symbol, count in last.items():
                counts[symbol] = counts.get(symbol, 0) + count

    for token in tokens:
        if token[0].isdigit():
            require(last is not None)
            last = {s: c * int(token) for s, c in last.items()}
            merge()
            last = None
            continue
        merge()
        last = None
        if token in "([":
            stack.append(({}, ")" if token == "(" else "]"))
        elif token in ")]":
            counts, closer = stack.pop()
            require(closer == token and counts)
            last = counts
        else:
            last = {token: 1}
    merge()
    require(len(stack) == 1)
    return stack[0][0]


class Amount:
    def __init__(self, words):
        self.grams = self.moles = None
        if len(words) == 2 and words[1] in MASS_UNITS:
            self.grams = number(words[0]) * MASS_UNITS[words[1]]
        elif len(words) == 2 and words[1] in MOLE_UNITS:
            self.moles = number(words[0]) * MOLE_UNITS[words[1]]
        else:
            require(len(words) == 4 and words[1] in ("L", "mL") and words[3] == "M")
            litres = number(words[0]) / (1 if words[1] == "L" else 1000)
            self.moles = litres * number(words[2])

    def in_moles(self, molar_mass):
        return self.moles if self.moles is not None else self.grams / molar_mass


class Reaction:
    def __init__(self):
        self.name = None
        self.sides = ([], [])  # of (coefficient or None, Substance)
        self.entries = []  # (keyword, formula, Amount, percent) in order of lines
        self.has_want = False

    def read_head(self, words):
        require(len(words) >= 2 and re.fullmatch(r"[A-Za-z0-9_-]+:", words[1]))
        rest = words[2:]
        require(rest.count("->") == 1)
        arrow = rest.index("->")
        for side, part in zip(self.sides, (rest[:arrow], rest[arrow + 1:])):
            position = 0
            while True:
                coefficient = None
                require(position < len(part))
                if INTEGER.fullmatch(part[position]):
                    coefficient = int(part[position])
                    position += 1
                require(position < len(part))
                side.append((coefficient, Substance(part[position])))
                position += 1
                if position == len(part):
                    break
                require(part[position] == "+")
                position += 1
        self.name = words[1][:-1]

    def read_entry(self, words):
        keyword = words[0]
        require(len(words) >= 4 and words[1] != ELECTRON)
        Substance(words[1])
        rest, percent = words[2:], Fraction(100)
        if keyword == "want" and "at" in rest:
            require(len(rest) >= 3 and rest[-3] == "at" and rest[-1] == "%")
            percent = number(rest[-2])
            require(percent <= 100)
            rest = rest[:-3]
        amount = Amount(rest)
        if keyword == "want":
            require(not self.has_want)
            self.has_want = True
        self.entries.append((keyword, words[1], amount, percent))


class Worksheet:
    def __init__(self):
        self.masses = {}
        for item in MASSES.split(","):
            symbol, value = item.split()
            self.masses[symbol] = Fraction(value)
        self.reactions = []
        self.set_masses = set()
        self.faults = []

    def read(self, name, text):
        lines = text.split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        for line_number, line in enumerate(lines, 1):
            words = [w for w in re.split(r"[ \t]+", line.split("#")[0].rstrip("\r")) if w]
            if not words:
                continue
            try:
                self.statement(words)
            except (Faulty, ValueError):
                self.faults.append("%s:%d: not understood" % (name, line_number))

    def statement(self, words):
        keyword = words[0]
        if keyword == "mass":
            require(len(words) == 3 and re.fullmatch(r"[A-Z][a-z]?", words[1]))
            value = number(words[2])
            require(words[1] not in self.set_masses)
            self.set_masses.add(words[1])
            self.masses[words[1]] = value
        elif keyword == "reaction":
            # Even a faulty reaction line owns the lines below it.
            reaction = Reaction()
            self.reactions.append(reaction)
            reaction.read_head(words)
        else:
            require(keyword in ("have", "got", "want") and self.reactions)
            self.reactions[-1].read_entry(words)


def nullspace(rows, width):
    """A basis of the vectors x with rows * x = 0."""
    matrix = [[Fraction(v) for v in row] for row in rows]
    pivots = []
    for column in range(width):
        rank = len(pivots)
        found = next((r for r in range(rank, len(matrix)) if matrix[r][column]), None)
        if found is None:
            continue
        matrix[rank], matrix[found] = matrix[found], matrix[rank]
        lead = matrix[rank][column]
        matrix[rank] = [v / lead for v in matrix[rank]]
        for r in range(len(matrix)):
            factor = matrix[r][column]
            if r != rank and factor:
                matrix[r] = [a - factor * b for a, b in zip(matrix[r], matrix[rank])]
        pivots.append(column)
    basis = []
    for free in range(width):
        if free not in pivots:
            vector = [Fraction(0)] * width
            vector[free] = Fraction(1)
            for r, column in enumerate(pivots):
                vector[column] = -matrix[r][free]
            basis.append(vector)
    return basis


class Problem(Exception):
    pass


def balance(reaction, masses):
    """The coefficients of all terms, reactants first."""
    terms = reaction.sides[0] + reaction.sides[1]
    for _, substance in terms:
        for symbol in substance.atoms:
            if symbol not in masses:
                raise Problem("unknown element %s" % symbol)
    seen = set()
    for _, substance in terms:
        if substance.text in seen:
            raise Problem("%s occurs twice" % substance.text)
        seen.add(substance.text)
    signs = [1] * len(reaction.sides[0]) + [-1] * len(reaction.sides[1])
    symbols = {s for _, substance in terms for s in substance.atoms}
    rows = [[sign * t.atoms.get(symbol, 0) for sign, (_, t) in zip(signs, terms)]
            for symbol in sorted(symbols)]
    rows.append([sign * t.charge for sign, (_, t) in zip(signs, terms)])
    if any(c is not None for c, _ in terms):
        coefficients = [c or 1 for c, _ in terms]
        if any(sum(a * b for a, b in zip(row, coefficients)) for row in rows):
            raise Problem("not balanced")
        return coefficients
    basis = nullspace(rows, len(terms))
    if len(basis) > 1:
        raise Problem("more than one way to balance")
    if basis:
        vector = basis[0]
        if all(v > 0 for v in vector) or all(v < 0 for v in vector):
            scale = lcm(*(v.denominator for v in vector))
            whole = [abs(int(v * scale)) for v in vector]
            divisor = gcd(*whole)
            return [v // divisor for v in whole]
    raise Problem("cannot be balanced")


def fixed(value, places):
    scaled = value * 10 ** places
    rounded = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    whole, rest = divmod(rounded, 10 ** places)
    return "%d.%0*d" % (whole, places, rest)


def solve(reaction, masses, shopping):
    """The output lines below "reaction NAME"; adds what is needed to shopping."""
    coefficients = balance(reaction, masses)
    terms = [(c, s.text) for c, (_, s) in zip(coefficients, reaction.sides[0] + reaction.sides[1])]
    split = len(reaction.sides[0])
    reactants, products = terms[:split], terms[split:]
    coefficient = {text: c for c, text in terms}
    molar = {s.text: sum((masses[sym] * n for sym, n in s.atoms.items()), Fraction(0))
             for _, s in reaction.sides[0] + reaction.sides[1]}
    reactant_names = [t for _, t in reactants]
    product_names = [t for _, t in products]
    stock, got, want = {}, {}, None
    any_stock = any(e[0] == "have" for e in reaction.entries)
    for keyword, formula, amount, percent in reaction.entries:
        if keyword == "have":
            if formula not in reactant_names:
                raise Problem("have %s: not a reactant" % formula)
            stock[formula] = stock.get(formula, 0) + amount.in_moles(molar[formula])
        else:
            if formula not in product_names:
                raise Problem("%s %s: not a product" % (keyword, formula))
            if keyword == "got":
                if not any_stock:
                    raise Problem("got %s: nothing in stock" % formula)
                got[formula] = got.get(formula, 0) + amount.in_moles(molar[formula])
            else:
                want = (formula, amount.in_moles(molar[formula]), percent)

    def quantity(label, text, moles):
        return "%s %s %s mol %s g" % (label, text, fixed(moles, 4), fixed(moles * molar[text], 3))

    def side(part):
        return " + ".join(t if c == 1 else "%d %s" % (c, t) for c, t in part)

    lines = ["%s -> %s" % (side(reactants), side(products))]
    lines += ["mass %s %s g/mol" % (t, fixed(molar[t], 3)) for _, t in terms]
    if stock:
        limiting = min((t for t in reactant_names if t in stock),
                       key=lambda t: stock[t] / coefficient[t])
        extent = stock[limiting] / coefficient[limiting]
        lines.append("limiting %s" % limiting)
        for text in reactant_names:
            if text in stock:
                lines.append(quantity("left", text, stock[text] - extent * coefficient[text]))
        for text in product_names:
            lines.append(quantity("expect", text, extent * coefficient[text]))
        for text in product_names:
            if text in got:
                share = got[text] / (extent * coefficient[text]) * 100
                lines.append("yield %s %s %%" % (text, fixed(share, 1)))
    if want:
        formula, moles, percent = want
        extent = moles / coefficient[formula] / (percent / 100)
        for text in reactant_names:
            need = extent * coefficient[text]
            lines.append(quantity("need", text, need))
            if text != ELECTRON:
                total = shopping.get(text, (0, 0))
                shopping[text] = (total[0] + need, total[1] + need * molar[text])
    return lines


def report(sheet):
    """(output lines, exit status)"""
    output, status = [], 0
    shopping, wanted = {}, False
    for reaction in sheet.reactions:
        output.append("reaction %s" % reaction.name)
        try:
            output += ["  " + line for line in solve(reaction, sheet.masses, shopping)]
            wanted = wanted or reaction.has_want
        except Problem as problem:
            output.append("  problem: %s" % problem)
            status = 1
    if wanted:
        output.append("shopping list")
        width = max(map(len, shopping), default=0)
        for text in sorted(shopping):
            moles, grams = shopping[text]
            output.append("  %s %12s mol %12s g" % (
                text.ljust(width), fixed(moles, 4), fixed(grams, 3)))
    return output, status


def main(argv):
    if any(a.startswith("-") for a in argv):
        print("usage: reactions.py [FILE...]", file=sys.stderr)
        return 2
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.stdout.reconfigure(errors="surrogateescape")
    sources = []
    try:
        for path in argv:
            with open(path, "rb") as handle:
                sources.append((path, handle.read()))
    except OSError as error:
        print(error, file=sys.stderr)
        return 2
    if not argv:
        sources = [("-", sys.stdin.buffer.read())]
    sheet = Worksheet()
    for name, data in sources:
        sheet.read(name, data.decode("utf-8", "surrogateescape"))
    if sheet.faults:
        print("\n".join(sheet.faults))
        return 2
    output, status = report(sheet)
    if output:
        print("\n".join(output))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
