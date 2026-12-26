"""Molecule describer and reaction balancer.

One command per line; blank lines and lines starting with '#' are ignored.

    element SYM MASS               add an element or isotope label (e.g. D 2.014)
    alias NAME FORMULA             shorthand usable inside formulas (e.g. Ph C6H5)
    mass FORMULA
    composition FORMULA
    oxidation FORMULA              oxidation state of every element
    unsaturation FORMULA           rings plus double bonds
    convert FORMULA AMOUNT g|mol
    empirical SYM=PERCENT ... [mm=MOLAR_MASS]
    balance A + B -> C + D
    react A + B -> C ; A=GRAMS B=GRAMS     limiting reagent and yields

Formulas allow brackets "Ca3(PO4)2", hydrates "CuSO4.5H2O", charges "SO4^2-"
or "Fe^+", and the electron "e^-".
"""

from __future__ import annotations

import math
import re
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum, auto
from fractions import Fraction

AVOGADRO = 6.02214076e23
ATOMIC_MASSES = """
H 1.008 He 4.0026 Li 6.94 Be 9.0122 B 10.81 C 12.011 N 14.007 O 15.999
F 18.998 Ne 20.180 Na 22.990 Mg 24.305 Al 26.982 Si 28.085 P 30.974 S 32.06
Cl 35.45 Ar 39.95 K 39.098 Ca 40.078 Ti 47.867 V 50.942 Cr 51.996 Mn 54.938
Fe 55.845 Co 58.933 Ni 58.693 Cu 63.546 Zn 65.38 Br 79.904 Kr 83.798
Sr 87.62 Ag 107.87 Sn 118.71 I 126.90 Ba 137.33 Pt 195.08 Au 196.97
Hg 200.59 Pb 207.2 U 238.03
"""
FIXED_STATES = {"Li": 1, "Na": 1, "K": 1, "Ag": 1, "Be": 2, "Mg": 2, "Ca": 2,
                "Sr": 2, "Ba": 2, "Zn": 2, "Al": 3, "F": -1}
METALS = {"Li", "Na", "K", "Be", "Mg", "Ca", "Sr", "Ba", "Al"}


class ChemError(Exception):
    pass


@dataclass(frozen=True)
class Species:
    text: str
    atoms: Counter[str]
    charge: int = 0


class Kind(Enum):
    SYMBOL = auto()
    NUMBER = auto()
    OPEN = auto()
    CLOSE = auto()
    DOT = auto()


TOKEN = re.compile(r"(?P<SYMBOL>[A-Z][a-z]*)|(?P<NUMBER>\d+)|(?P<OPEN>[(\[])"
                   r"|(?P<CLOSE>[)\]])|(?P<DOT>\.)|(?P<BAD>.)")
CLOSERS = {"(": ")", "[": "]"}


class FormulaParser:
    def __init__(self, text: str, table: Table) -> None:
        self.table = table
        self.tokens: list[tuple[Kind, str]] = []
        for match in TOKEN.finditer(text):
            if match.lastgroup == "BAD":
                raise ChemError(f"unexpected '{match[0]}' in formula '{text}'")
            self.tokens.append((Kind[match.lastgroup or ""], match[0]))
        self.index = 0

    def peek(self) -> Kind | None:
        return self.tokens[self.index][0] if self.index < len(self.tokens) else None

    def take(self) -> str:
        self.index += 1
        return self.tokens[self.index - 1][1]

    def count(self) -> int:
        if self.peek() is not Kind.NUMBER:
            return 1
        digits = self.take()
        value = int(digits) if len(digits) <= 5 else 0
        if not 1 <= value <= 10_000:
            raise ChemError("counts must be between 1 and 10000")
        return value

    def parse(self) -> Counter[str]:
        total: Counter[str] = Counter()
        while True:
            multiplier = self.count()
            for symbol, n in self.sequence().items():
                total[symbol] += n * multiplier
            if self.peek() is not Kind.DOT:
                break
            self.take()
        if self.peek() is not None:
            raise ChemError(f"unmatched '{self.take()}'")
        return total

    def sequence(self) -> Counter[str]:
        atoms: Counter[str] = Counter()
        while self.peek() in (Kind.SYMBOL, Kind.OPEN):
            unit = self.unit()
            factor = self.count()
            for symbol, n in unit.items():
                atoms[symbol] += n * factor
        if not atoms:
            raise ChemError("empty formula or group")
        return atoms

    def unit(self) -> Counter[str]:
        if self.peek() is Kind.OPEN:
            opener = self.take()
            inner = self.sequence()
            if self.peek() is not Kind.CLOSE or self.take() != CLOSERS[opener]:
                raise ChemError(f"'{opener}' is not closed properly")
            return inner
        symbol = self.take()
        if symbol in self.table.aliases:
            return self.table.aliases[symbol]
        if symbol not in self.table.masses:
            raise ChemError(f"unknown element '{symbol}'")
        return Counter({symbol: 1})


class Table:
    """Known elements and user aliases."""

    def __init__(self) -> None:
        words = ATOMIC_MASSES.split()
        self.masses = {s: float(m) for s, m in zip(words[::2], words[1::2])}
        self.aliases: dict[str, Counter[str]] = {}

    def species(self, text: str) -> Species:
        body, caret, suffix = text.partition("^")
        charge = 0
        if caret:
            match = re.fullmatch(r"(\d*)([+-])", suffix)
            if not match:
                raise ChemError(f"bad charge '^{suffix}'")
            charge = int(match[1] or 1) * (1 if match[2] == "+" else -1)
        if body == "e":
            if charge != -1:
                raise ChemError("the electron is written e^-")
            return Species(text, Counter(), -1)
        return Species(text, FormulaParser(body, self).parse(), charge)

    def molar_mass(self, species: Species) -> float:
        return sum(self.masses[s] * n for s, n in species.atoms.items())


def hill_order(atoms: Counter[str]) -> list[str]:
    """Carbon, then hydrogen, then alphabetical (alphabetical if no carbon)."""
    if "C" not in atoms:
        return sorted(atoms)
    return sorted(atoms, key=lambda s: (s != "C", s != "H", s))


def formula_of(atoms: Counter[str]) -> str:
    return "".join(f"{s}{atoms[s] if atoms[s] > 1 else ''}" for s in hill_order(atoms))


def null_space(matrix: list[list[Fraction]], width: int) -> list[list[Fraction]]:
    """Basis of the null space, via reduced row echelon form."""
    rows = [row[:] for row in matrix]
    pivots: list[int] = []
    for col in range(width):
        rank = len(pivots)
        pivot = next((r for r in range(rank, len(rows)) if rows[r][col]), None)
        if pivot is None:
            continue
        rows[rank], rows[pivot] = rows[pivot], rows[rank]
        rows[rank] = [v / rows[rank][col] for v in rows[rank]]
        for r, row in enumerate(rows):
            if r != rank and row[col]:
                rows[r] = [a - row[col] * b for a, b in zip(row, rows[rank])]
        pivots.append(col)
    basis = []
    for free in sorted(set(range(width)) - set(pivots)):
        vector = [Fraction(0)] * width
        vector[free] = Fraction(1)
        for r, col in enumerate(pivots):
            vector[col] = -rows[r][free]
        basis.append(vector)
    return basis


def balance(left: Sequence[Species], right: Sequence[Species]) -> list[int]:
    species = [*left, *right]
    signs = [1] * len(left) + [-1] * len(right)
    elements = sorted({s for sp in species for s in sp.atoms})
    matrix = [[Fraction(sign * sp.atoms[el]) for sp, sign in zip(species, signs)]
              for el in elements]
    matrix.append([Fraction(sign * sp.charge) for sp, sign in zip(species, signs)])
    basis = null_space(matrix, len(species))
    if not basis:
        raise ChemError("cannot be balanced")
    if len(basis) > 1:
        raise ChemError(f"ambiguous: {len(basis)} independent reactions are mixed")
    scale = math.lcm(*(v.denominator for v in basis[0]))
    numbers = [int(v * scale) for v in basis[0]]
    divisor = math.gcd(*numbers)
    numbers = [n // divisor for n in numbers]
    if all(n <= 0 for n in numbers):
        numbers = [-n for n in numbers]
    if not all(n > 0 for n in numbers):
        raise ChemError("cannot be balanced with every species on its stated side")
    return numbers


def equation_text(left: Sequence[Species], right: Sequence[Species], numbers: list[int]) -> str:
    terms = [f"{n if n > 1 else ''}{sp.text}" for n, sp in zip(numbers, [*left, *right])]
    return f"{' + '.join(terms[:len(left)])} -> {' + '.join(terms[len(left):])}"


def oxidation_states(species: Species) -> dict[str, Fraction]:
    atoms = species.atoms
    if len(atoms) == 1:
        (symbol, n), = atoms.items()
        return {symbol: Fraction(species.charge, n)}
    states = {s: Fraction(v) for s, v in FIXED_STATES.items() if s in atoms}
    if "H" in atoms:
        hydride = all(s in METALS for s in atoms if s != "H")
        states["H"] = Fraction(-1 if hydride else 1)
    if "O" in atoms and "F" not in atoms:
        states["O"] = Fraction(-2)
    unknown = [s for s in atoms if s not in states]
    total = sum(states[s] * atoms[s] for s in states)
    if len(unknown) == 1:
        states[unknown[0]] = (species.charge - total) / atoms[unknown[0]]
    elif not unknown and total != species.charge and "O" in states:
        # Peroxides and superoxides: let oxygen absorb the difference.
        states["O"] += (species.charge - total) / atoms["O"]
    elif unknown or total != species.charge:
        raise ChemError("the simple rules cannot assign oxidation states")
    return states


class Describer:
    def __init__(self) -> None:
        self.table = Table()

    def run(self, line: str) -> None:
        command, _, rest = line.partition(" ")
        rest = rest.strip()
        match command, rest.split():
            case "element", [symbol, mass]:
                self.add_element(symbol, mass)
            case "alias", [name, formula]:
                if not re.fullmatch(r"[A-Z][a-z]*", name) or name in self.table.masses:
                    raise ChemError(f"'{name}' cannot be used as an alias")
                self.table.aliases[name] = self.table.species(formula).atoms
                print(f"{name} := {formula_of(self.table.aliases[name])}")
            case "mass", [text]:
                sp = self.table.species(text)
                print(f"M({text}) = {self.table.molar_mass(sp):.3f} g/mol")
            case "composition", [text]:
                self.composition(self.table.species(text))
            case "oxidation", [text]:
                states = oxidation_states(self.table.species(text))
                shown = ", ".join(f"{s} {'+' if v > 0 else ''}{v}" for s, v in states.items())
                print(f"oxidation states in {text}: {shown}")
            case "unsaturation", [text]:
                self.unsaturation(self.table.species(text))
            case "convert", [text, amount, ("g" | "mol") as unit]:
                self.convert(self.table.species(text), self.positive(amount), unit)
            case "empirical", [_, *_] as items:
                self.empirical(items)
            case "balance", [_, *_]:
                left, right = self.equation(rest)
                print(equation_text(left, right, balance(left, right)))
            case "react", [_, *_]:
                self.react(rest)
            case _:
                raise ChemError(f"unknown command or wrong arguments: {command}")

    def positive(self, text: str) -> float:
        try:
            value = float(text)
        except ValueError:
            raise ChemError(f"'{text}' is not a number") from None
        if not 0 < value < math.inf:
            raise ChemError(f"'{text}' must be positive")
        return value

    def add_element(self, symbol: str, mass: str) -> None:
        if not re.fullmatch(r"[A-Z][a-z]*", symbol):
            raise ChemError(f"bad symbol '{symbol}'")
        if symbol in self.table.masses or symbol in self.table.aliases:
            raise ChemError(f"'{symbol}' already exists")
        self.table.masses[symbol] = self.positive(mass)

    def composition(self, sp: Species) -> None:
        total = self.table.molar_mass(sp)
        if not total:
            raise ChemError("no atoms to describe")
        print(f"{sp.text}: {formula_of(sp.atoms)}, {sum(sp.atoms.values())} atoms, "
              f"charge {sp.charge:+d}, {total:.3f} g/mol")
        for symbol in hill_order(sp.atoms):
            part = self.table.masses[symbol] * sp.atoms[symbol]
            print(f"  {symbol:<3}{sp.atoms[symbol]:>4}  {part:9.3f}  {part / total:7.2%}")

    def unsaturation(self, sp: Species) -> None:
        extra = set(sp.atoms) - {"C", "H", "N", "O", "S", "F", "Cl", "Br", "I"}
        if extra or not sp.atoms["C"] or sp.charge:
            raise ChemError("needs a neutral organic compound")
        halogens = sum(sp.atoms[x] for x in ("F", "Cl", "Br", "I"))
        twice = 2 * sp.atoms["C"] + 2 + sp.atoms["N"] - sp.atoms["H"] - halogens
        if twice < 0 or twice % 2:
            raise ChemError(f"{sp.text} is not a plausible closed-shell molecule")
        print(f"degree of unsaturation of {sp.text}: {twice // 2}")

    def convert(self, sp: Species, amount: float, unit: str) -> None:
        molar = self.table.molar_mass(sp)
        if not molar:
            raise ChemError("cannot convert amounts of electrons")
        moles = amount / molar if unit == "g" else amount
        print(f"{sp.text}: {moles:.5g} mol = {moles * molar:.5g} g = "
              f"{moles * AVOGADRO:.4e} formula units")

    def empirical(self, items: list[str]) -> None:
        percents: dict[str, float] = {}
        molar_mass = None
        for item in items:
            key, equals, value = item.partition("=")
            if not equals:
                raise ChemError(f"expected SYM=PERCENT, got '{item}'")
            if key == "mm":
                molar_mass = self.positive(value)
            elif key in self.table.masses and key not in percents:
                percents[key] = self.positive(value)
            else:
                raise ChemError(f"unknown or repeated element '{key}'")
        if not percents or abs(sum(percents.values()) - 100) > 1:
            raise ChemError(f"percentages add up to {sum(percents.values()):g}, not 100")
        moles = {s: p / self.table.masses[s] for s, p in percents.items()}
        smallest = min(moles.values())
        ratios = {s: m / smallest for s, m in moles.items()}
        for multiplier in range(1, 9):
            scaled = {s: r * multiplier for s, r in ratios.items()}
            if all(abs(v - round(v)) < 0.08 for v in scaled.values()):
                break
        else:
            raise ChemError("no small whole-number ratio fits")
        atoms = Counter({s: round(v) for s, v in scaled.items()})
        text = f"empirical formula {formula_of(atoms)}"
        if molar_mass:
            unit_mass = self.table.molar_mass(Species("", atoms))
            units = round(molar_mass / unit_mass)
            if units < 1:
                raise ChemError("molar mass is smaller than the empirical unit")
            molecular = Counter({s: n * units for s, n in atoms.items()})
            text += f", molecular formula {formula_of(molecular)}"
        print(text)

    def equation(self, text: str) -> tuple[list[Species], list[Species]]:
        sides = text.split("->")
        if len(sides) != 2:
            raise ChemError("an equation needs exactly one '->'")
        # Species are separated by a spaced '+', so charges such as Fe^+ survive.
        left, right = ([self.table.species(t) for t in re.split(r"\s+\+\s+", side.strip())]
                       for side in sides)
        return left, right

    def react(self, rest: str) -> None:
        equation, semicolon, amounts = rest.partition(";")
        if not semicolon:
            raise ChemError("usage: react EQUATION ; A=GRAMS ...")
        left, right = self.equation(equation)
        numbers = balance(left, right)
        reactants = {sp.text: (sp, n) for sp, n in zip(left, numbers)}
        grams: dict[str, float] = {}
        for item in amounts.split():
            name, _, value = item.partition("=")
            if name not in reactants:
                raise ChemError(f"'{name}' is not a reactant")
            grams[name] = self.positive(value)
        if len(grams) != len(reactants):
            raise ChemError("give a mass for every reactant")
        extents = {name: grams[name] / self.table.molar_mass(sp) / n
                   for name, (sp, n) in reactants.items()}
        limiting = min(extents, key=extents.__getitem__)
        extent = extents[limiting]
        print(equation_text(left, right, numbers))
        print(f"  limiting reagent: {limiting}")
        for name, (sp, n) in reactants.items():
            spare = (extents[name] - extent) * n * self.table.molar_mass(sp)
            if name != limiting:
                print(f"  left over {name}: {spare:.3f} g")
        for sp, n in zip(right, numbers[len(left):]):
            print(f"  yields {sp.text}: {extent * n:.4f} mol, "
                  f"{extent * n * self.table.molar_mass(sp):.3f} g")


def main() -> None:
    describer = Describer()
    for number, raw in enumerate(sys.stdin, start=1):
        line = " ".join(raw.split())
        if not line or line.startswith("#"):
            continue
        try:
            describer.run(line)
        except ChemError as exc:
            print(f"line {number}: {exc}")
        except RecursionError:
            print(f"line {number}: formula is nested too deeply")


if __name__ == "__main__":
    main()
