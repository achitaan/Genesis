"""A calculator for the chemistry bench: python3 reactions.py [FILE...]"""
import math
import re
import sys
from fractions import Fraction

MASSES = """H 1.008 He 4.0026 Li 6.94 B 10.81 C 12.011 N 14.007 O 15.999 F 18.998
Na 22.990 Mg 24.305 Al 26.982 Si 28.085 P 30.974 S 32.06 Cl 35.45 K 39.098 Ca 40.078
Cr 51.996 Mn 54.938 Fe 55.845 Co 58.933 Ni 58.693 Cu 63.546 Zn 65.38 Br 79.904
Ag 107.87 Sn 118.71 I 126.90 Ba 137.33 Pb 207.2""".split()

ELECTRON = 'e^-'
SYMBOL = r'[A-Z][a-z]?'
TOKEN = re.compile(r'([A-Z][a-z]?)|([(\[])|([)\]])|([1-9][0-9]*)|(\.)')
WEIGHTS = {'kg': 1000, 'g': 1, 'mg': Fraction(1, 1000)}
MOLES = {'mol': 1, 'mmol': Fraction(1, 1000)}


class Faulty(Exception):
    pass


class Problem(Exception):
    pass


def need(condition):
    if not condition:
        raise Faulty()


class Substance:
    def __init__(self, text, atoms, charge):
        self.text = text
        self.atoms = atoms  # symbol -> count, in order of first appearance
        self.charge = charge


def add_atoms(target, source, factor):
    for symbol, count in source.items():
        target[symbol] = target.get(symbol, 0) + count * factor


def parse_formula(word):
    body, caret, charge_text = word.partition('^')
    charge = 0
    if caret:
        match = re.fullmatch(r'([1-9][0-9]*)?([+-])', charge_text)
        need(match)
        charge = int(match[1] or 1) * (1 if match[2] == '+' else -1)

    tokens = []
    position = 0
    while position < len(body):
        match = TOKEN.match(body, position)
        need(match)
        tokens.append((match.lastindex, match[0]))
        position = match.end()
    tokens.append((0, ''))

    total = {}
    i = 0
    first_part = True
    while True:
        factor = 1
        if not first_part and tokens[i][0] == 4:
            factor = int(tokens[i][1])
            i += 1
        stack = [('', {})]  # (opening bracket, atoms inside)
        while tokens[i][0] in (1, 2, 3):
            kind, text = tokens[i]
            i += 1
            if kind == 2:
                stack.append((text, {}))
                continue
            if kind == 1:
                inner = {text: 1}
            else:
                opening, inner = stack.pop()
                need(opening + text in ('()', '[]') and inner)
            count = 1
            if tokens[i][0] == 4:
                count = int(tokens[i][1])
                i += 1
            add_atoms(stack[-1][1], inner, count)
        need(len(stack) == 1 and stack[0][1])
        add_atoms(total, stack[0][1], factor)
        first_part = False
        if tokens[i][0] != 5:
            break
        i += 1
    need(tokens[i][0] == 0)
    return Substance(word, total, charge)


def parse_substance(word):
    if word == ELECTRON:
        return Substance(word, {}, -1)
    return parse_formula(word)


def parse_number(word):
    need(re.fullmatch(r'[0-9]+(\.[0-9]+)?', word))
    value = Fraction(word)
    need(value > 0)
    return value


def parse_amount(words):
    """Return ('g' or 'mol', quantity)."""
    if len(words) == 2:
        number = parse_number(words[0])
        if words[1] in WEIGHTS:
            return 'g', number * WEIGHTS[words[1]]
        need(words[1] in MOLES)
        return 'mol', number * MOLES[words[1]]
    need(len(words) == 4 and words[1] in ('L', 'mL') and words[3] == 'M')
    volume = parse_number(words[0])
    if words[1] == 'mL':
        volume /= 1000
    return 'mol', volume * parse_number(words[2])


def parse_side(words):
    """Return a list of (coefficient or None, substance)."""
    terms = []
    i = 0
    while True:
        coefficient = None
        need(i < len(words))
        if re.fullmatch(r'[1-9][0-9]*', words[i]):
            coefficient = int(words[i])
            i += 1
            need(i < len(words))
        terms.append((coefficient, parse_substance(words[i])))
        i += 1
        if i == len(words):
            return terms
        need(words[i] == '+')
        i += 1


class Reaction:
    def __init__(self):
        self.name = None
        self.left = self.right = None
        self.lines = []  # (keyword, formula, (unit, quantity), percent)
        self.wanted = False


class Worksheet:
    def __init__(self):
        pairs = zip(MASSES[::2], MASSES[1::2])
        self.masses = {symbol: Fraction(value) for symbol, value in pairs}
        self.set_masses = set()
        self.reactions = []

    def add_line(self, words):
        keyword = words[0]
        if keyword == 'mass':
            need(len(words) == 3 and re.fullmatch(SYMBOL, words[1]))
            value = parse_number(words[2])
            need(words[1] not in self.set_masses)
            self.set_masses.add(words[1])
            self.masses[words[1]] = value
        elif keyword == 'reaction':
            # Even a faulty one takes the lines that follow it.
            reaction = Reaction()
            self.reactions.append(reaction)
            need(len(words) >= 2 and re.fullmatch(r'[A-Za-z0-9_-]+:', words[1]))
            rest = words[2:]
            need(rest.count('->') == 1)
            arrow = rest.index('->')
            reaction.left = parse_side(rest[:arrow])
            reaction.right = parse_side(rest[arrow + 1:])
            reaction.name = words[1][:-1]
        elif keyword in ('have', 'got', 'want'):
            need(self.reactions and len(words) >= 4)
            reaction = self.reactions[-1]
            parse_formula(words[1])
            amount = words[2:]
            percent = Fraction(100)
            if keyword == 'want' and len(amount) >= 3 and amount[-3] == 'at':
                need(amount[-1] == '%')
                percent = parse_number(amount[-2])
                need(percent <= 100)
                amount = amount[:-3]
            quantity = parse_amount(amount)
            if keyword == 'want':
                need(not reaction.wanted)
                reaction.wanted = True
            reaction.lines.append((keyword, words[1], quantity, percent))
        else:
            raise Faulty()

    def molar_mass(self, substance):
        return sum((self.masses[s] * n for s, n in substance.atoms.items()), Fraction(0))


def null_space(rows, width):
    """A basis of the solutions of rows * x = 0."""
    rows = [[Fraction(v) for v in row] for row in rows]
    pivots = []
    for column in range(width):
        r = len(pivots)
        found = next((i for i in range(r, len(rows)) if rows[i][column]), None)
        if found is None:
            continue
        rows[r], rows[found] = rows[found], rows[r]
        rows[r] = [v / rows[r][column] for v in rows[r]]
        for i in range(len(rows)):
            if i != r and rows[i][column]:
                factor = rows[i][column]
                rows[i] = [a - factor * b for a, b in zip(rows[i], rows[r])]
        pivots.append(column)
    basis = []
    for free in range(width):
        if free in pivots:
            continue
        vector = [Fraction(0)] * width
        vector[free] = Fraction(1)
        for r, column in enumerate(pivots):
            vector[column] = -rows[r][free]
        basis.append(vector)
    return basis


def balance(reaction, masses):
    """Return the coefficients of all terms, or raise Problem."""
    terms = reaction.left + reaction.right
    for _, substance in terms:
        for symbol in substance.atoms:
            if symbol not in masses:
                raise Problem('unknown element ' + symbol)
    seen = set()
    for _, substance in terms:
        if substance.text in seen:
            raise Problem(substance.text + ' occurs twice')
        seen.add(substance.text)

    signs = [1] * len(reaction.left) + [-1] * len(reaction.right)
    elements = {symbol for _, s in terms for symbol in s.atoms}
    rows = [[sign * s.atoms.get(e, 0) for sign, (_, s) in zip(signs, terms)]
            for e in elements]
    rows.append([sign * s.charge for sign, (_, s) in zip(signs, terms)])

    if any(c is not None for c, _ in terms):
        coefficients = [c or 1 for c, _ in terms]
        if any(sum(a * c for a, c in zip(row, coefficients)) for row in rows):
            raise Problem('not balanced')
        return coefficients

    basis = null_space(rows, len(terms))
    if len(basis) > 1:
        raise Problem('more than one way to balance')
    if basis:
        vector = basis[0]
        if all(v < 0 for v in vector):
            vector = [-v for v in vector]
        if all(v > 0 for v in vector):
            scale = math.lcm(*(v.denominator for v in vector))
            whole = [int(v * scale) for v in vector]
            divisor = math.gcd(*whole)
            return [v // divisor for v in whole]
    raise Problem('cannot be balanced')


def fixed(value, decimals):
    """A value that is not negative, rounded half up."""
    scaled = math.floor(value * 10 ** decimals + Fraction(1, 2))
    whole, rest = divmod(scaled, 10 ** decimals)
    return '%d.%0*d' % (whole, decimals, rest)


def evaluate(reaction, sheet, shopping):
    """The lines of one reaction after its heading, without indentation."""
    coefficients = balance(reaction, sheet.masses)
    split = len(reaction.left)
    terms = [(c, s) for c, (_, s) in zip(coefficients, reaction.left + reaction.right)]
    reactants, products = terms[:split], terms[split:]
    reactant_names = {s.text for _, s in reactants}
    product_names = {s.text for _, s in products}
    masses = {s.text: sheet.molar_mass(s) for _, s in terms}

    has_stock = any(line[0] == 'have' for line in reaction.lines)
    for keyword, formula, _, _ in reaction.lines:
        allowed = reactant_names if keyword == 'have' else product_names
        if formula not in allowed:
            kind = 'reactant' if keyword == 'have' else 'product'
            raise Problem('%s %s: not a %s' % (keyword, formula, kind))
        if keyword == 'got' and not has_stock:
            raise Problem('got %s: nothing in stock' % formula)

    stock, obtained, wanted = {}, {}, None
    for keyword, formula, (unit, quantity), percent in reaction.lines:
        moles = quantity / masses[formula] if unit == 'g' else quantity
        if keyword == 'want':
            wanted = (formula, moles, percent)
        else:
            totals = stock if keyword == 'have' else obtained
            totals[formula] = totals.get(formula, 0) + moles

    def side(terms_):
        return ' + '.join(s.text if c == 1 else '%d %s' % (c, s.text) for c, s in terms_)

    out = ['%s -> %s' % (side(reactants), side(products))]
    out += ['mass %s %s g/mol' % (s.text, fixed(masses[s.text], 3)) for _, s in terms]

    def quantity_line(word, name, moles):
        out.append('%s %s %s mol %s g' % (
            word, name, fixed(moles, 4), fixed(moles * masses[name], 3)))

    if stock:
        limited = [(c, s.text) for c, s in reactants if s.text in stock]
        coefficient, limiting = min(limited, key=lambda t: stock[t[1]] / t[0])
        extent = stock[limiting] / coefficient
        out.append('limiting ' + limiting)
        for c, name in limited:
            quantity_line('left', name, stock[name] - c * extent)
        for c, s in products:
            quantity_line('expect', s.text, c * extent)
        for c, s in products:
            if s.text in obtained:
                percentage = obtained[s.text] / (c * extent) * 100
                out.append('yield %s %s %%' % (s.text, fixed(percentage, 1)))

    if wanted:
        formula, moles, percent = wanted
        coefficient = next(c for c, s in products if s.text == formula)
        extent = moles / coefficient / (percent / 100)
        for c, s in reactants:
            quantity_line('need', s.text, c * extent)
        for c, s in reactants:
            total = shopping.setdefault(s.text, [0, 0])
            total[0] += c * extent
            total[1] += c * extent * masses[s.text]
    return out


def read_sheet(names):
    """Return a list of (name, text), or None if a file cannot be read."""
    if not names:
        return [('-', sys.stdin.buffer.read().decode('latin-1'))]
    texts = []
    for name in names:
        try:
            with open(name, 'rb') as file:
                texts.append((name, file.read().decode('latin-1')))
        except OSError:
            return None
    return texts


def main(arguments):
    sys.stdout.reconfigure(errors='surrogateescape')
    if any(a.startswith('-') for a in arguments):
        return 2
    texts = read_sheet(arguments)
    if texts is None:
        return 2

    sheet = Worksheet()
    faulty = []
    for name, text in texts:
        for number, line in enumerate(text.split('\n'), 1):
            words = [w for w in re.split(r'[ \t]+', line.rstrip('\r').split('#')[0]) if w]
            if not words:
                continue
            try:
                sheet.add_line(words)
            except (Faulty, ValueError):
                faulty.append('%s:%d: not understood' % (name, number))
    if faulty:
        print('\n'.join(faulty))
        return 2

    status = 0
    shopping = {}
    for reaction in sheet.reactions:
        print('reaction ' + reaction.name)
        try:
            lines = evaluate(reaction, sheet, shopping)
        except Problem as problem:
            lines = ['problem: %s' % problem]
            status = 1
        for line in lines:
            print('  ' + line)

    if shopping:
        print('shopping list')
        names = sorted(n for n in shopping if n != ELECTRON)
        width = max(map(len, names), default=0)
        for name in names:
            moles, grams = shopping[name]
            print('  %-*s %12s mol %12s g' % (width, name, fixed(moles, 4), fixed(grams, 3)))
    return status


if __name__ == '__main__':
    if hasattr(sys, 'set_int_max_str_digits'):
        sys.set_int_max_str_digits(0)
    sys.exit(main(sys.argv[1:]))
