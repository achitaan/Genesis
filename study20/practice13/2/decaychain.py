"""Radioactive decay chain calculator.

Nuclides, decays and a starting sample are declared first; questions about the
sample are answered in the order in which they are asked.

    nuclide Mo-99 65.94 h           half-life, in ns us ms s m h d y ky My Gy
    nuclide Tc-99 stable
    decay Mo-99 -> Tc-99m 87.5      branching percentage (100 if left out)
    sample Mo-99 40 GBq             in Bq kBq MBq GBq TBq, atoms or mol

    table 0 h 24 h 6 h              activities from 0 h to 24 h every 6 h
    amounts 3 d                     atoms of everything after 3 d
    peak Tc-99m                     when its activity is greatest
    below 1 MBq                     when the total activity falls to 1 MBq
    chain Mo-99                     the decay tree
    clear                           remove the sample, keep the nuclides

The amount of each nuclide is a sum of exponentials, one for every nuclide
above it in the chain (the Bateman solution).
"""

import math
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

AVOGADRO = 6.02214076e23
YEAR = 365.25 * 86400
TIME_UNITS = {
    "ns": 1e-9, "us": 1e-6, "ms": 1e-3, "s": 1.0, "m": 60.0, "h": 3600.0,
    "d": 86400.0, "y": YEAR, "ky": 1e3 * YEAR, "My": 1e6 * YEAR, "Gy": 1e9 * YEAR,
}
ACTIVITY_UNITS = {"Bq": 1.0, "kBq": 1e3, "MBq": 1e6, "GBq": 1e9, "TBq": 1e12}
MAX_TABLE_ROWS = 50

# Two decay constants closer than this (relatively) make the Bateman formula
# divide by almost nothing, so one of them is shifted by this fraction.
DEGENERATE = 1e-6


class ChainError(Exception):
    pass


@dataclass
class Nuclide:
    name: str
    half_life: float  # seconds; infinite when stable
    daughters: dict[str, float] = field(default_factory=dict)

    @property
    def stable(self) -> bool:
        return math.isinf(self.half_life)

    @property
    def decay_constant(self) -> float:
        return math.log(2) / self.half_life


# --------------------------------------------------------------- formatting

def format_time(seconds: float) -> str:
    """Show a time in the largest unit that makes it at least 1."""
    if seconds == 0:
        return "0 s"
    unit = "ns"
    for name, size in TIME_UNITS.items():
        if seconds >= size:
            unit = name
    return f"{seconds / TIME_UNITS[unit]:.4g} {unit}"


def format_activity(becquerels: float) -> str:
    if becquerels < 1e-3:
        return "0"
    unit = "Bq"
    for name, size in ACTIVITY_UNITS.items():
        if becquerels >= size:
            unit = name
    return f"{becquerels / ACTIVITY_UNITS[unit]:.4g} {unit}"


# ------------------------------------------------------------------ physics

class DecayModel:
    """Nuclides, the decays between them, and the atoms present at time zero."""

    def __init__(self) -> None:
        self.nuclides: dict[str, Nuclide] = {}
        self.sample: dict[str, float] = {}

    def get(self, name: str) -> Nuclide:
        try:
            return self.nuclides[name]
        except KeyError:
            raise ChainError(f"unknown nuclide {name}") from None

    def add_nuclide(self, name: str, half_life: float) -> None:
        if name in self.nuclides:
            raise ChainError(f"{name} is already defined")
        self.nuclides[name] = Nuclide(name, half_life)

    def add_decay(self, parent_name: str, daughter_name: str, percent: float) -> None:
        parent, daughter = self.get(parent_name), self.get(daughter_name)
        if parent.stable:
            raise ChainError(f"{parent_name} is stable and cannot decay")
        if daughter_name in parent.daughters:
            raise ChainError(f"{parent_name} -> {daughter_name} is already defined")
        if not 0 < percent <= 100:
            raise ChainError("a branching percentage must be above 0 and at most 100")
        total = 100 * sum(parent.daughters.values()) + percent
        if total > 100 + 1e-9:
            raise ChainError(f"branches of {parent_name} would add up to {total:.6g}%")
        if parent_name in self.descendants(daughter):
            raise ChainError(f"{parent_name} -> {daughter_name} would make a loop")
        parent.daughters[daughter_name] = percent / 100

    def add_sample(self, name: str, amount: float, unit: str) -> None:
        nuclide = self.get(name)
        if unit == "atoms":
            atoms = amount
        elif unit == "mol":
            atoms = amount * AVOGADRO
        elif unit in ACTIVITY_UNITS:
            if nuclide.stable:
                raise ChainError(f"{name} is stable, give its amount in atoms or mol")
            atoms = amount * ACTIVITY_UNITS[unit] / nuclide.decay_constant
        else:
            raise ChainError(f"unknown unit of amount {unit!r}")
        self.sample[name] = self.sample.get(name, 0.0) + atoms

    def descendants(self, start: Nuclide) -> list[str]:
        """Names of the nuclide and all it decays into, parents before daughters."""
        finished: dict[str, None] = {}

        def visit(nuclide: Nuclide) -> None:
            if nuclide.name not in finished:
                for daughter in nuclide.daughters:
                    visit(self.nuclides[daughter])
                finished[nuclide.name] = None

        visit(start)
        return list(reversed(finished))

    def solve(self) -> "Solution":
        if not self.sample:
            raise ChainError("there is no sample yet")
        # A temporary root above the whole sample gives one common ordering.
        root = Nuclide("", 1.0, dict.fromkeys(self.sample, 1.0))
        order = self.descendants(root)[1:]

        constants: dict[str, float] = {}
        for name in order:
            nuclide = self.nuclides[name]
            constant = 0.0 if nuclide.stable else nuclide.decay_constant
            while constant and any(
                    math.isclose(constant, other, rel_tol=DEGENERATE / 2)
                    for other in constants.values()):
                constant *= 1 + DEGENERATE
            constants[name] = constant

        # terms[n][m] is the coefficient of exp(-constants[m] * t) in N_n(t).
        terms: dict[str, dict[str, float]] = {name: {} for name in order}
        for name in order:
            own = terms[name]
            own[name] = self.sample.get(name, 0.0) - sum(own.values())
            for daughter, fraction in self.nuclides[name].daughters.items():
                feed = fraction * constants[name]
                for source, coefficient in own.items():
                    gap = constants[daughter] - constants[source]
                    share = feed * coefficient / gap
                    terms[daughter][source] = terms[daughter].get(source, 0.0) + share
        return Solution(constants, terms)


@dataclass
class Solution:
    constants: dict[str, float]
    terms: dict[str, dict[str, float]]

    def atoms(self, name: str, time: float) -> float:
        total = math.fsum(
            coefficient * math.exp(-self.constants[source] * time)
            for source, coefficient in self.terms[name].items())
        return max(total, 0.0)  # rounding can leave a tiny negative

    def activity(self, name: str, time: float) -> float:
        return self.constants[name] * self.atoms(name, time)

    def total_activity(self, time: float) -> float:
        return sum(self.activity(name, time) for name in self.constants)

    def radioactive(self) -> list[str]:
        return [name for name, constant in self.constants.items() if constant]

    def time_scan(self) -> list[float]:
        """Times spread evenly on a log scale over every half-life present."""
        rates = [constant for constant in self.constants.values() if constant]
        first, last = 1e-3 / max(rates), 1e3 / min(rates)
        steps = 40 * max(1, math.ceil(math.log10(last / first)))
        ratio = (last / first) ** (1 / steps)
        return [0.0] + [first * ratio ** step for step in range(steps + 1)]


def maximise(function: Callable[[float], float], low: float, high: float) -> float:
    """Ternary search for the top of a single hump."""
    for _ in range(200):
        third = (high - low) / 3
        if function(low + third) < function(high - third):
            low += third
        else:
            high -= third
    return (low + high) / 2


def bisect_falling(function: Callable[[float], float], limit: float,
                   low: float, high: float) -> float:
    """Find where a function drops to the limit between low and high."""
    for _ in range(200):
        middle = (low + high) / 2
        if function(middle) > limit:
            low = middle
        else:
            high = middle
    return high


# ----------------------------------------------------------------- commands

def parse_number(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise ChainError(f"{text!r} is not a number") from None
    if not math.isfinite(value) or value < 0:
        raise ChainError(f"{text} is not a usable quantity")
    return value


def parse_time(number: str, unit: str) -> float:
    if unit not in TIME_UNITS:
        raise ChainError(f"unknown unit of time {unit!r}")
    return parse_number(number) * TIME_UNITS[unit]


def show_table(solution: Solution, start: float, stop: float, step: float,
               unit: str) -> Iterator[str]:
    if step <= 0 or stop < start:
        raise ChainError("a table needs a positive step and an end after its start")
    rows = int((stop - start) / step + 1e-9) + 1
    if rows > MAX_TABLE_ROWS:
        raise ChainError(f"the table would have {rows} rows, the limit is {MAX_TABLE_ROWS}")
    names = solution.radioactive()
    yield "".join(f"{heading:>12}" for heading in ["time", *names, "total"])
    for row in range(rows):
        time = start + row * step
        values = [solution.activity(name, time) for name in names]
        cells = [f"{time / TIME_UNITS[unit]:.6g} {unit}", *map(format_activity, values),
                 format_activity(sum(values))]
        yield "".join(f"{cell:>12}" for cell in cells)


def show_amounts(solution: Solution, time: float) -> Iterator[str]:
    amounts = {name: solution.atoms(name, time) for name in solution.constants}
    total = sum(amounts.values())
    yield f"after {format_time(time)}:"
    for name, atoms in amounts.items():
        share = 100 * atoms / total if total else 0.0
        yield f"  {name:<8} {atoms:.4e} atoms  {share:6.2f}%"


def show_peak(solution: Solution, name: str) -> Iterator[str]:
    if name not in solution.constants:
        raise ChainError(f"{name} never appears in this sample")
    if not solution.constants[name]:
        raise ChainError(f"{name} is stable and has no activity")
    times = solution.time_scan()
    best = max(range(len(times)), key=lambda i: solution.activity(name, times[i]))
    peak = 0.0
    if best > 0:
        after = times[min(best + 1, len(times) - 1)]
        peak = maximise(lambda t: solution.activity(name, t), times[best - 1], after)
    activity = format_activity(solution.activity(name, peak))
    yield f"{name} is most active at {format_time(peak)}: {activity}"


def show_below(solution: Solution, limit: float) -> Iterator[str]:
    if limit <= 0:
        raise ChainError("the limit must be above zero")
    # Total activity may rise before it falls, so look for the last crossing.
    times = solution.time_scan()
    above = [i for i, time in enumerate(times) if solution.total_activity(time) > limit]
    if not above:
        yield f"total activity never exceeds {format_activity(limit)}"
    else:
        last = above[-1]
        crossing = bisect_falling(solution.total_activity, limit,
                                  times[last], times[last + 1])
        yield f"total activity stays below {format_activity(limit)} after {format_time(crossing)}"


def show_chain(model: DecayModel, name: str, depth: int = 0, percent: str = "") -> Iterator[str]:
    nuclide = model.get(name)
    life = "stable" if nuclide.stable else f"half-life {format_time(nuclide.half_life)}"
    yield f"{'  ' * depth}{percent}{name} ({life})"
    for daughter, fraction in nuclide.daughters.items():
        yield from show_chain(model, daughter, depth + 1, f"{100 * fraction:.4g}% -> ")
    missing = 1 - sum(nuclide.daughters.values())
    if not nuclide.stable and missing > 1e-9:
        yield f"{'  ' * (depth + 1)}{100 * missing:.4g}% -> not followed"


def execute(model: DecayModel, words: list[str]) -> Iterator[str]:
    """Carry out one line of input, yielding what it prints."""
    match words:
        case ["nuclide", name, "stable"]:
            model.add_nuclide(name, math.inf)
        case ["nuclide", name, number, unit]:
            half_life = parse_time(number, unit)
            if half_life == 0:
                raise ChainError("a half-life must be above zero")
            model.add_nuclide(name, half_life)
        case ["decay", parent, "->", daughter]:
            model.add_decay(parent, daughter, 100.0)
        case ["decay", parent, "->", daughter, percent]:
            model.add_decay(parent, daughter, parse_number(percent.removesuffix("%")))
        case ["sample", name, number, unit]:
            model.add_sample(name, parse_number(number), unit)
        case ["clear"]:
            model.sample.clear()
        case ["table", start, unit1, stop, unit2, step, unit3]:
            yield from show_table(model.solve(), parse_time(start, unit1),
                                  parse_time(stop, unit2), parse_time(step, unit3), unit3)
        case ["amounts", number, unit]:
            yield from show_amounts(model.solve(), parse_time(number, unit))
        case ["peak", name]:
            yield from show_peak(model.solve(), model.get(name).name)
        case ["below", number, unit] if unit in ACTIVITY_UNITS:
            solution = model.solve()
            if not solution.radioactive():
                raise ChainError("nothing in the sample is radioactive")
            yield from show_below(solution, parse_number(number) * ACTIVITY_UNITS[unit])
        case ["chain", name]:
            yield from show_chain(model, name)
        case _:
            raise ChainError("cannot understand this line")


def main() -> None:
    model = DecayModel()
    questions = {"table", "amounts", "peak", "below", "chain"}
    errors = 0
    for number, raw in enumerate(sys.stdin, 1):
        words = raw.partition("#")[0].split()
        if not words:
            continue
        if words[0] in questions:
            print(f"> {' '.join(words)}")
        try:
            for line in execute(model, words):
                print(line)
        except ChainError as error:
            errors += 1
            print(f"line {number}: {error}")
    print(f"{len(model.nuclides)} nuclides, {errors} errors")


if __name__ == "__main__":
    main()
