"""reactions - a calculator for the chemistry bench (see reactions.txt)."""
import re
import sys
from fractions import Fraction
from math import floor, gcd

DEFAULT_MASSES = """H 1.008 He 4.0026 Li 6.94 B 10.81 C 12.011 N 14.007 O 15.999 F 18.998
Na 22.990 Mg 24.305 Al 26.982 Si 28.085 P 30.974 S 32.06 Cl 35.45 K 39.098 Ca 40.078
Cr 51.996 Mn 54.938 Fe 55.845 Co 58.933 Ni 58.693 Cu 63.546 Zn 65.38 Br 79.904
Ag 107.87 Sn 118.71 I 126.90 Ba 137.33 Pb 207.2"""

ELECTRON = "e^-"
INTEGER = r"[1-9][0-9]*"
UNITS = {"kg": ("g", 1000), "g": ("g", 1), "mg": ("g", Fraction(1, 1000)),
         "mol": ("mol", 1), "mmol": ("mol", Fraction(1, 1000))}


class Faulty(Exception):
    """A line that does not have its form."""


class Problem(Exception):
    """Something wrong with a reaction."""


def require(condition):
    if not condition:
        raise Faulty


def number(word):
    require(re.fullmatch(r"[0-9]+(\.[0-9]+)?", word))
    value = Fraction(word)
    require(value > 0)
    return value


class Substance:
    def __init__(self, text, atoms, charge):
        self.text = text
        self.atoms = atoms  # symbol -> count, in order of first appearance
        self.charge = charge


def parse_formula(text):
    charge = 0
    body, caret, suffix = text.partition("^")
    if caret:
        match = re.fullmatch(r"(%s)?([+-])" % INTEGER, suffix)
        require(match)
        charge = int(match[1] or 1) * (1 if match[2] == "+" else -1)
    atoms = {}
    for index, part in enumerate(body.split(".")):
        factor = 1
        if index:
            leading = re.match(INTEGER, part)
            if leading:
                factor = int(leading[0])
                part = part[leading.end():]
        for symbol, count in parse_part(part).items():
            atoms[symbol] = atoms.get(symbol, 0) + factor * count
    return Substance(text, atoms, charge)


def parse_part(part):
    """One or more units -> symbol counts."""
    stack = [(None, {})]  # (closing bracket expected, counts)
    position = 0
    token = re.compile(r"([A-Z][a-z]?)(%s)?|([(\[])|([)\]])(%s)?" % (INTEGER, INTEGER))
    while position < len(part):
        match = token.match(part, position)
        require(match)
        position = match.end()
        symbol, count, opening, closing, multiplier = match.groups()
        if symbol:
            counts = stack[-1][1]
            counts[symbol] = counts.get(symbol, 0) + int(count or 1)
        elif opening:
            stack.append((")" if opening == "(" else "]", {}))
        else:
            expected, inner = stack.pop()
            require(expected == closing and inner)
            counts = stack[-1][1]
            for name, amount in inner.items():
                counts[name] = counts.get(name, 0) + amount * int(multiplier or 1)
    require(len(stack) == 1 and stack[0][1])
    return stack[0][1]


def parse_substance(word):
    if word == ELECTRON:
        return Substance(word, {}, -1)
    return parse_formula(word)


def parse_side(words):
    """-> [(coefficient or None, Substance)]"""
    terms = [[]]
    for word in words:
        if word == "+":
            terms.append([])
        else:
            terms[-1].append(word)
    side = []
    for term in terms:
        coefficient = None
        if len(term) == 2:
            require(re.fullmatch(INTEGER, term[0]))
            coefficient = int(term[0])
            term = term[1:]
        require(len(term) == 1)
        side.append((coefficient, parse_substance(term[0])))
    return side


def parse_amount(words):
    """-> (kind 'g' or 'mol', value)"""
    if len(words) == 2:
        require(words[1] in UNITS)
        kind, factor = UNITS[words[1]]
        return kind, number(words[0]) * factor
    require(len(words) == 4 and words[1] in ("L", "mL") and words[3] == "M")
    litres = number(words[0]) / (1 if words[1] == "L" else 1000)
    return "mol", litres * number(words[2])


class Reaction:
    def __init__(self):
        self.name = None
        self.left = self.right = None
        self.entries = []  # (keyword, formula text, amount, percent)
        self.has_want = False


def parse_reaction(reaction, words):
    require(len(words) >= 5 and words.count("->") == 1)
    match = re.fullmatch(r"([A-Za-z0-9_-]+):", words[1])
    require(match)
    arrow = words.index("->")
    require(arrow >= 2)
    reaction.name = match[1]
    reaction.left = parse_side(words[2:arrow])
    reaction.right = parse_side(words[arrow + 1:])


def parse_entry(reaction, words):
    require(reaction is not None and len(words) >= 4)
    keyword, formula = words[0], words[1]
    parse_formula(formula)
    rest, percent = words[2:], Fraction(100)
    if keyword == "want" and len(rest) >= 3 and rest[-3] == "at" and rest[-1] == "%":
        percent = number(rest[-2])
        require(percent <= 100)
        rest = rest[:-3]
    amount = parse_amount(rest)
    if keyword == "want":
        require(not reaction.has_want)
        reaction.has_want = True
    reaction.entries.append((keyword, formula, amount, percent))


def parse_worksheet(sources):
    """sources: [(name, text)] -> (masses, reactions, faulty places)."""
    words = DEFAULT_MASSES.split()
    masses = {s: Fraction(m) for s, m in zip(words[::2], words[1::2])}
    reactions, faults, given = [], [], set()
    current = None
    for name, text in sources:
        for line_number, line in enumerate(text.split("\n"), 1):
            words = [w for w in re.split(r"[ \t]+", line.split("#", 1)[0]) if w]
            if not words:
                continue
            try:
                if words[0] == "mass":
                    require(len(words) == 3 and re.fullmatch(r"[A-Z][a-z]?", words[1]))
                    value = number(words[2])
                    require(words[1] not in given)
                    given.add(words[1])
                    masses[words[1]] = value
                elif words[0] == "reaction":
                    current = Reaction()
                    reactions.append(current)
                    parse_reaction(current, words)
                elif words[0] in ("have", "got", "want"):
                    parse_entry(current, words)
                else:
                    raise Faulty
            except (Faulty, ValueError):
                faults.append("%s:%d: not understood" % (name, line_number))
    return masses, reactions, faults


def null_space(rows, columns):
    """A basis of the solutions of rows * x = 0."""
    rows = [[Fraction(v) for v in row] for row in rows]
    pivots = []
    for column in range(columns):
        rank = len(pivots)
        found = next((r for r in range(rank, len(rows)) if rows[r][column]), None)
        if found is None:
            continue
        rows[rank], rows[found] = rows[found], rows[rank]
        lead = rows[rank][column]
        rows[rank] = [v / lead for v in rows[rank]]
        for r in range(len(rows)):
            factor = rows[r][column]
            if r != rank and factor:
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[rank])]
        pivots.append(column)
    basis = []
    for free in range(columns):
        if free in pivots:
            continue
        vector = [Fraction(0)] * columns
        vector[free] = Fraction(1)
        for r, column in enumerate(pivots):
            vector[column] = -rows[r][free]
        basis.append(vector)
    return basis


def balance(reaction, masses):
    """The coefficients of all terms, left then right; raises Problem."""
    terms = reaction.left + reaction.right
    for _, substance in terms:
        for symbol in substance.atoms:
            if symbol not in masses:
                raise Problem("unknown element %s" % symbol)
    seen = set()
    for _, substance in terms:
        if substance.text in seen:
            raise Problem("%s occurs twice" % substance.text)
        seen.add(substance.text)
    signs = [1] * len(reaction.left) + [-1] * len(reaction.right)
    symbols = {s for _, substance in terms for s in substance.atoms}
    rows = [[sign * sub.atoms.get(symbol, 0) for sign, (_, sub) in zip(signs, terms)]
            for symbol in symbols]
    rows.append([sign * sub.charge for sign, (_, sub) in zip(signs, terms)])
    if any(c is not None for c, _ in terms):
        coefficients = [c or 1 for c, _ in terms]
        if any(sum(a * c for a, c in zip(row, coefficients)) for row in rows):
            raise Problem("not balanced")
        return coefficients
    basis = null_space(rows, len(terms))
    if len(basis) > 1:
        raise Problem("more than one way to balance")
    if basis:
        vector = basis[0]
        scale = 1
        for value in vector:
            scale = scale * value.denominator // gcd(scale, value.denominator)
        whole = [int(value * scale) for value in vector]
        if all(v < 0 for v in whole):
            whole = [-v for v in whole]
        if all(v > 0 for v in whole):
            divisor = gcd(*whole)
            return [v // divisor for v in whole]
    raise Problem("cannot be balanced")


def check_entries(reaction):
    reactants = {s.text for _, s in reaction.left}
    products = {s.text for _, s in reaction.right}
    stocked = any(entry[0] == "have" for entry in reaction.entries)
    for keyword, formula, _, _ in reaction.entries:
        if keyword == "have" and formula not in reactants:
            raise Problem("have %s: not a reactant" % formula)
        if keyword != "have" and formula not in products:
            raise Problem("%s %s: not a product" % (keyword, formula))
        if keyword == "got" and not stocked:
            raise Problem("got %s: nothing in stock" % formula)


def fixed(value, places):
    """A non-negative exact value, rounded half up."""
    scaled = floor(value * 10 ** places + Fraction(1, 2))
    whole, part = divmod(scaled, 10 ** places)
    return "%d.%0*d" % (whole, places, part)


def report(reaction, coefficients, masses, shopping):
    """The indented lines of a good reaction; adds its needs to shopping."""
    terms = [s for _, s in reaction.left + reaction.right]
    split = len(reaction.left)
    molar = {s.text: sum((masses[e] * n for e, n in s.atoms.items()), Fraction(0)) for s in terms}
    coefficient = {s.text: c for s, c in zip(terms, coefficients)}
    reactants = [s.text for s in terms[:split]]
    products = [s.text for s in terms[split:]]

    def side(names):
        return " + ".join(n if coefficient[n] == 1 else "%d %s" % (coefficient[n], n)
                          for n in names)

    def quantity(word, name, moles):
        return "%s %s %s mol %s g" % (word, name, fixed(moles, 4), fixed(moles * molar[name], 3))

    lines = ["%s -> %s" % (side(reactants), side(products))]
    lines += ["mass %s %s g/mol" % (s.text, fixed(molar[s.text], 3)) for s in terms]

    totals = {"have": {}, "got": {}}
    want = None
    for keyword, formula, (kind, value), percent in reaction.entries:
        moles = value / molar[formula] if kind == "g" else value
        if keyword == "want":
            want = (formula, moles, percent)
        else:
            totals[keyword][formula] = totals[keyword].get(formula, 0) + moles

    have, got = totals["have"], totals["got"]
    if have:
        stocked = [n for n in reactants if n in have]
        limiting = min(stocked, key=lambda n: have[n] / coefficient[n])
        extent = have[limiting] / coefficient[limiting]
        lines.append("limiting %s" % limiting)
        lines += [quantity("left", n, have[n] - coefficient[n] * extent) for n in stocked]
        lines += [quantity("expect", n, coefficient[n] * extent) for n in products]
        lines += ["yield %s %s %%" % (n, fixed(got[n] * 100 / (coefficient[n] * extent), 1))
                  for n in products if n in got]
    if want:
        formula, moles, percent = want
        extent = moles / coefficient[formula] / (percent / 100)
        for name in reactants:
            need = coefficient[name] * extent
            lines.append(quantity("need", name, need))
            if name != ELECTRON:
                total = shopping.get(name, (0, 0))
                shopping[name] = (total[0] + need, total[1] + need * molar[name])
    return lines


def run(masses, reactions):
    status = 0
    shopping, wanted = {}, False
    for reaction in reactions:
        print("reaction %s" % reaction.name)
        try:
            coefficients = balance(reaction, masses)
            check_entries(reaction)
        except Problem as problem:
            print("  problem: %s" % problem)
            status = 1
            continue
        for line in report(reaction, coefficients, masses, shopping):
            print("  " + line)
        wanted = wanted or reaction.has_want
    if wanted:
        print("shopping list")
        width = max(map(len, shopping), default=0)
        for name in sorted(shopping):
            moles, grams = shopping[name]
            print("  %s %12s mol %12s g" % (name.ljust(width), fixed(moles, 4), fixed(grams, 3)))
    return status


def read_sources(argv):
    if not argv:
        return [("-", sys.stdin.buffer.read().decode("latin-1"))]
    sources = []
    for path in argv:
        with open(path, encoding="latin-1") as handle:
            sources.append((path, handle.read()))
    return sources


def main(argv):
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    if any(a.startswith("-") for a in argv):
        print("usage: reactions.py [FILE...]", file=sys.stderr)
        return 2
    try:
        sources = read_sources(argv)
    except (OSError, ValueError) as error:
        print("reactions: %s" % error, file=sys.stderr)
        return 2
    masses, reactions, faults = parse_worksheet(sources)
    if faults:
        print("\n".join(faults))
        return 2
    return run(masses, reactions)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
