#!/usr/bin/env python3
"""Stoichiometry worksheet.

Commands:
  element SYM MASS          add or override an atomic mass
  mass FORMULA              molar mass and mass-percent composition
  balance A + B -> C + D    balance with smallest whole coefficients
  limit MOLES-OR-GRAMS      limiting reagent for the last balanced equation,
                            e.g. limit H2=10g O2=2mol
  empirical C=40.0 H=6.7 O=53.3 [molar=180]
  dilute M1=.. V1=.. M2=.. V2=?
"""

import re
import sys
from collections import Counter
from fractions import Fraction
from functools import reduce
from math import gcd, lcm
from string import Template

WEIGHTS = dict(
    (sym, float(w)) for sym, w in (item.split(":") for item in """
    H:1.008 He:4.0026 Li:6.94 Be:9.0122 B:10.81 C:12.011 N:14.007 O:15.999
    F:18.998 Ne:20.180 Na:22.990 Mg:24.305 Al:26.982 Si:28.085 P:30.974
    S:32.06 Cl:35.45 Ar:39.948 K:39.098 Ca:40.078 Cr:51.996 Mn:54.938
    Fe:55.845 Co:58.933 Ni:58.693 Cu:63.546 Zn:65.38 Br:79.904 Ag:107.87
    Sn:118.71 I:126.90 Ba:137.33 Au:196.97 Hg:200.59 Pb:207.2
    """.split())
)

TOKEN = re.compile(r"([A-Z][a-z]?)|(\d+)|([(\[{])|([)\]}])|([·*.])|(\^\d*[+-])|(.)")
PAIRS = {")": "(", "]": "[", "}": "{"}
SUMMARY = Template("$name: $value g/mol")


class ChemError(Exception):
    pass


class Species:
    """A formula with its atom counts and net charge."""

    def __init__(self, text):
        self.text = text
        self.atoms, self.charge = parse_formula(text)

    def __str__(self):
        return self.text

    def mass(self):
        try:
            return sum(WEIGHTS[el] * n for el, n in self.atoms.items())
        except KeyError as exc:
            raise ChemError(f"unknown element {exc.args[0]}") from None

    def hill(self):
        """Formula in Hill order: carbon, hydrogen, then alphabetical."""
        keys = sorted(self.atoms)
        if "C" in self.atoms:
            keys.sort(key=lambda k: {"C": 0, "H": 1}.get(k, 2))
        return "".join(k + (str(self.atoms[k]) if self.atoms[k] > 1 else "") for k in keys)


def parse_formula(text):
    """Parse things like K4[Fe(CN)6]·3H2O or SO4^2-."""
    stack = [Counter()]
    brackets = []
    total = Counter()
    charge = 0
    multiplier = 1
    last = None  # what a following number would multiply

    def close_part():
        if brackets:
            raise ChemError(f"unclosed bracket in {text}")
        if not stack[0]:
            raise ChemError(f"empty formula part in {text!r}")
        for el, n in stack[0].items():
            total[el] += n * multiplier
        stack[0] = Counter()

    for match in TOKEN.finditer(text):
        element, digits, opening, closing, dot, ion, junk = match.groups()
        if junk or charge:
            raise ChemError(f"unexpected {match.group()!r} in {text}")
        if element:
            last = Counter({element: 1})
            stack[-1].update(last)
        elif digits:
            n = int(digits)
            if n == 0:
                raise ChemError(f"zero count in {text}")
            if last is None:
                if stack[-1] or brackets:
                    raise ChemError(f"misplaced number in {text}")
                multiplier = n
            else:
                for el, k in last.items():
                    stack[-1][el] += k * (n - 1)
                last = None
        elif opening:
            brackets.append(opening)
            stack.append(Counter())
            last = None
        elif closing:
            if not brackets or brackets.pop() != PAIRS[closing]:
                raise ChemError(f"mismatched {closing} in {text}")
            last = stack.pop()
            stack[-1].update(last)
        elif dot:
            close_part()
            multiplier, last = 1, None
        else:
            size = int(ion[1:-1] or 1)
            charge = size if ion.endswith("+") else -size
            last = None
    close_part()
    return total, charge


def nullspace(matrix, width):
    """Basis of the null space, by Gauss-Jordan over the rationals."""
    rows = [[Fraction(x) for x in row] for row in matrix]
    pivots = []
    for col in range(width):
        rank = len(pivots)
        pivot = next((r for r in range(rank, len(rows)) if rows[r][col]), None)
        if pivot is None:
            continue
        rows[rank], rows[pivot] = rows[pivot], rows[rank]
        lead = rows[rank][col]
        rows[rank] = [x / lead for x in rows[rank]]
        for r, row in enumerate(rows):
            if r != rank and row[col]:
                factor = row[col]
                rows[r] = [a - factor * b for a, b in zip(row, rows[rank])]
        pivots.append(col)
    basis = []
    for free in sorted(set(range(width)) - set(pivots)):
        vector = [Fraction(0)] * width
        vector[free] = Fraction(1)
        for r, col in enumerate(pivots):
            vector[col] = -rows[r][free]
        basis.append(vector)
    return basis


def integerize(vector):
    scale = reduce(lcm, (v.denominator for v in vector), 1)
    whole = [int(v * scale) for v in vector]
    divisor = gcd(*whole) or 1
    return [w // divisor for w in whole]


def split_side(text):
    # a '+' separates species only when surrounded by blanks
    names = [p.strip() for p in re.split(r"(?:^|\s+)\+(?:\s+|$)", text.strip())]
    if not all(names):
        raise ChemError("empty side or term in equation")
    return [Species(n) for n in names]


def balance(equation):
    sides = re.split(r"\s*(?:->|=)\s*", equation)
    if len(sides) != 2:
        raise ChemError("equation needs exactly one arrow")
    left, right = map(split_side, sides)
    species = left + right
    signs = [1] * len(left) + [-1] * len(right)
    elements = sorted({el for s in species for el in s.atoms})
    matrix = [[sign * s.atoms[el] for s, sign in zip(species, signs)] for el in elements]
    if any(s.charge for s in species):
        matrix.append([sign * s.charge for s, sign in zip(species, signs)])
    basis = nullspace(matrix, len(species))
    if not basis:
        raise ChemError("cannot be balanced")
    if len(basis) > 1:
        raise ChemError(f"ambiguous: {len(basis)} independent reactions")
    coefficients = integerize(basis[0])
    if all(c <= 0 for c in coefficients):
        coefficients = [-c for c in coefficients]
    if not all(c > 0 for c in coefficients):
        raise ChemError("needs a species on the other side or one is a spectator")
    n = len(left)
    return list(zip(coefficients[:n], left)), list(zip(coefficients[n:], right))


def format_side(side):
    return " + ".join(f"{c if c > 1 else ''}{' ' if c > 1 else ''}{s}" for c, s in side)


def parse_pairs(args):
    pairs = {}
    for arg in args:
        key, sep, value = arg.partition("=")
        if not sep or not key or key in pairs:
            raise ChemError(f"bad or repeated assignment {arg!r}")
        pairs[key] = value
    return pairs


def positive(text):
    try:
        value = float(text)
    except ValueError:
        raise ChemError(f"not a number: {text!r}") from None
    if not 0 < value < float("inf"):
        raise ChemError(f"must be positive: {text}")
    return value


def cmd_element(state, args):
    if len(args) != 2 or not re.fullmatch(r"[A-Z][a-z]?", args[0]):
        raise ChemError("usage: element SYM MASS")
    WEIGHTS[args[0]] = positive(args[1])
    print(f"element {args[0]} set to {WEIGHTS[args[0]]:g}")


def cmd_mass(state, args):
    if not args:
        raise ChemError("usage: mass FORMULA...")
    for name in args:
        species = Species(name)
        weight = species.mass()
        print(SUMMARY.substitute(name=name, value=f"{weight:.3f}"), f"[{species.hill()}]")
        shares = sorted(((WEIGHTS[el] * n / weight, el) for el, n in species.atoms.items()),
                        reverse=True)
        print("   " + "  ".join(f"{el} {share:.2%}" for share, el in shares))


def cmd_balance(state, args):
    state["last"] = None
    reactants, products = balance(" ".join(args))
    state["last"] = (reactants, products)
    print(f"{format_side(reactants)} -> {format_side(products)}")


def cmd_limit(state, args):
    if not state.get("last"):
        raise ChemError("balance an equation first")
    reactants, products = state["last"]
    amounts = {}
    by_name = {s.text: (c, s) for c, s in reactants}
    for name, value in parse_pairs(args).items():
        if name not in by_name:
            raise ChemError(f"{name} is not a reactant")
        match = re.fullmatch(r"(.+?)(g|mol)", value)
        if not match:
            raise ChemError(f"amount for {name} needs g or mol")
        amount = positive(match[1])
        if match[2] == "g":
            amount /= by_name[name][1].mass()
        amounts[name] = amount
    missing = [n for n in by_name if n not in amounts]
    if missing:
        raise ChemError(f"no amount for {', '.join(missing)}")
    extent, limiting = min((amounts[n] / by_name[n][0], n) for n in amounts)
    print(f"limiting reagent: {limiting}")
    for coefficient, species in products:
        moles = coefficient * extent
        print(f"  yields {moles:.4f} mol {species} = {moles * species.mass():.3f} g")
    for name, (coefficient, species) in by_name.items():
        spare = amounts[name] - coefficient * extent
        if spare > 1e-9:
            print(f"  leftover {name}: {spare:.4f} mol = {spare * species.mass():.3f} g")


def cmd_empirical(state, args):
    pairs = parse_pairs(args)
    molar = pairs.pop("molar", None)
    if not pairs:
        raise ChemError("no percentages given")
    percents = {el: positive(v) for el, v in pairs.items()}
    total = sum(percents.values())
    if abs(total - 100) > 1.5:
        raise ChemError(f"percentages add to {total:.1f}")
    unknown = [el for el in percents if el not in WEIGHTS]
    if unknown:
        raise ChemError(f"unknown element {unknown[0]}")
    moles = {el: p / WEIGHTS[el] for el, p in percents.items()}
    smallest = min(moles.values())
    ratios = {el: m / smallest for el, m in moles.items()}
    for factor in range(1, 9):
        if all(abs(r * factor - round(r * factor)) < 0.08 * min(factor, 2) for r in ratios.values()):
            break
    else:
        raise ChemError("no small whole-number ratio fits")
    counts = {el: round(r * factor) for el, r in ratios.items()}
    text = "".join(el + (str(n) if n > 1 else "") for el, n in counts.items())
    species = Species(text)
    print(f"empirical formula {species.hill()} ({species.mass():.2f} g/mol)")
    if molar is not None:
        k = round(positive(molar) / species.mass())
        if k < 1:
            raise ChemError("molar mass is below the empirical mass")
        full = "".join(el + (str(n * k) if n * k > 1 else "") for el, n in counts.items())
        print(f"molecular formula {Species(full).hill()}")


def cmd_dilute(state, args):
    pairs = parse_pairs(args)
    keys = ("M1", "V1", "M2", "V2")
    if set(pairs) != set(keys) or list(pairs.values()).count("?") != 1:
        raise ChemError("give M1 V1 M2 V2 with exactly one '?'")
    known = {k: positive(v) for k, v in pairs.items() if v != "?"}
    target = next(k for k, v in pairs.items() if v == "?")
    other_side = "12".replace(target[1], "")
    product = known["M" + other_side] * known["V" + other_side]
    partner = ("V" if target[0] == "M" else "M") + target[1]
    print(f"{target} = {product / known[partner]:.4g}")


def main():
    handlers = {name[4:]: func for name, func in globals().items() if name.startswith("cmd_")}
    state = {}
    counts = Counter()
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        fields = line.split()
        if not fields or fields[0].startswith("#"):
            continue
        verb, *args = fields
        try:
            if verb not in handlers:
                raise ChemError(f"unknown command {verb!r}")
            handlers[verb](state, args)
            counts["ok"] += 1
        except ChemError as exc:
            counts["failed"] += 1
            print(f"! line {number}: {exc}")
    print(f"done: {counts['ok']} ok, {counts['failed']} failed")


if __name__ == "__main__":
    main()
