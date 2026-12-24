"""Recipe scaler and weekly meal planner.

The input has four kinds of section:

    [pantry]            one "quantity unit ingredient" per line
    [recipe NAME]       "serves N", optional "tags a,b", then ingredients
    [plan]              "day meal = recipe for N"
    [options]           "key = value"  (system = metric|us, avoid = tag)

Quantities may be written as 2, 1.5, 3/4 or 1 1/2.  All arithmetic is
done with exact fractions; rounding happens only when printing.
"""

import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from fractions import Fraction
from itertools import groupby
from operator import attrgetter
from typing import NamedTuple

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MEALS = ("breakfast", "lunch", "dinner")

# unit -> (dimension, size in the dimension's base unit)
UNITS: dict[str, tuple[str, Fraction]] = {
    "g": ("mass", Fraction(1)),
    "kg": ("mass", Fraction(1000)),
    "oz": ("mass", Fraction(2835, 100)),
    "lb": ("mass", Fraction(4536, 10)),
    "ml": ("volume", Fraction(1)),
    "l": ("volume", Fraction(1000)),
    "tsp": ("volume", Fraction(5)),
    "tbsp": ("volume", Fraction(15)),
    "cup": ("volume", Fraction(240)),
    "pc": ("count", Fraction(1)),
}

# Largest first; the first unit the amount reaches is used.
DISPLAY = {
    ("metric", "mass"): ("kg", "g"),
    ("metric", "volume"): ("l", "ml"),
    ("us", "mass"): ("lb", "oz"),
    ("us", "volume"): ("cup", "tbsp", "tsp"),
    ("metric", "count"): ("pc",),
    ("us", "count"): ("pc",),
}

QUANTITY = re.compile(
    r"""^(?P<qty> \d+\s+\d+/\d+ | \d+/\d+ | \d+(?:\.\d+)? )
        \s+ (?P<unit>[a-z]+)
        \s+ (?P<name>\S.*)$""",
    re.VERBOSE,
)
SLOT = re.compile(r"^(\w+)\s+(\w+)\s*=\s*(.+?)\s+for\s+(\d+)$")


class Ingredient(NamedTuple):
    name: str
    dimension: str
    amount: Fraction  # in base units

    def scaled(self, factor: Fraction) -> "Ingredient":
        return self._replace(amount=self.amount * factor)


class Recipe(NamedTuple):
    name: str
    serves: int
    tags: tuple[str, ...]
    ingredients: tuple[Ingredient, ...]


class Slot(NamedTuple):
    day: int
    meal: int
    recipe: str
    people: int


class Problems(list):
    """Collects complaints so that one bad line does not stop the run."""

    def add(self, line_no: int, message: str) -> None:
        self.append(f"line {line_no}: {message}")


def parse_quantity(text: str) -> Fraction:
    return sum((Fraction(part) for part in text.split()), Fraction(0))


def parse_ingredient(text: str) -> Ingredient:
    if not (found := QUANTITY.match(text)):
        raise ValueError(f"expected 'quantity unit name', got {text!r}")
    unit = found["unit"]
    if unit not in UNITS:
        raise ValueError(f"unknown unit {unit!r}")
    try:
        quantity = parse_quantity(found["qty"])
    except ZeroDivisionError:
        raise ValueError(f"division by zero in {found['qty']!r}") from None
    dimension, size = UNITS[unit]
    return Ingredient(found["name"].lower(), dimension, quantity * size)


def sections(lines: Iterable[str]) -> Iterator[tuple[str, list[tuple[int, str]]]]:
    """Yield (header, numbered body lines) for each bracketed section."""
    header, body = None, []
    for number, raw in enumerate(lines, 1):
        text = raw.split("#", 1)[0].strip()
        if not text:
            continue
        if text.startswith("[") and text.endswith("]"):
            if header is not None:
                yield header, body
            header, body = text[1:-1].strip(), []
        else:
            body.append((number, text))
    if header is not None:
        yield header, body


def read_recipe(name: str, body, problems: Problems) -> Recipe | None:
    serves, tags, found = 0, (), []
    for number, text in body:
        key, _, rest = text.partition(" ")
        if key == "serves":
            if rest.isdecimal():
                serves = int(rest)
            else:
                problems.add(number, f"bad serving count {rest!r}")
        elif key == "tags":
            tags = tuple(t.strip() for t in rest.split(",") if t.strip())
        else:
            try:
                found.append(parse_ingredient(text))
            except ValueError as err:
                problems.add(number, str(err))
    if serves <= 0:
        problems.append(f"recipe {name!r} skipped: no valid 'serves' line")
        return None
    return Recipe(name, serves, tags, tuple(found))


class Kitchen:
    def __init__(self) -> None:
        self.recipes: dict[str, Recipe] = {}
        self.pantry: defaultdict[tuple[str, str], Fraction] = defaultdict(Fraction)
        self.plan: dict[tuple[int, int], Slot] = {}
        self.options = {"system": "metric", "avoid": ""}
        self.problems = Problems()
        self._pending: list[tuple[int, str]] = []

    def load(self, lines: Iterable[str]) -> None:
        for header, body in sections(lines):
            kind, _, name = header.partition(" ")
            match kind:
                case "recipe" if name:
                    if recipe := read_recipe(name.strip(), body, self.problems):
                        self.recipes[recipe.name] = recipe
                case "pantry":
                    self._stock(body)
                case "options":
                    self._configure(body)
                case "plan":
                    # Resolved last, so a plan may precede its recipes.
                    self._pending.extend(body)
                case _:
                    self.problems.append(f"unknown section [{header}]")
        self._schedule()

    def _stock(self, body) -> None:
        for number, text in body:
            try:
                item = parse_ingredient(text)
            except ValueError as err:
                self.problems.add(number, str(err))
                continue
            self.pantry[item.name, item.dimension] += item.amount

    def _configure(self, body) -> None:
        for number, text in body:
            key, eq, value = (part.strip() for part in text.partition("="))
            if not eq or key not in self.options:
                self.problems.add(number, f"unknown option {text!r}")
            elif key == "system" and value not in ("metric", "us"):
                self.problems.add(number, f"unknown unit system {value!r}")
            else:
                self.options[key] = value

    def _schedule(self) -> None:
        for number, text in self._pending:
            if not (found := SLOT.match(text)):
                self.problems.add(number, f"cannot read plan entry {text!r}")
                continue
            day, meal, name, people = found.groups()
            if day not in DAYS or meal not in MEALS:
                self.problems.add(number, f"no such slot: {day} {meal}")
            elif name not in self.recipes:
                self.problems.add(number, f"no recipe called {name!r}")
            elif int(people) == 0:
                self.problems.add(number, "cannot cook for nobody")
            elif self.options["avoid"] in self.recipes[name].tags:
                self.problems.add(number, f"{name} is tagged {self.options['avoid']}")
            else:
                key = DAYS.index(day), MEALS.index(meal)
                if key in self.plan:
                    self.problems.add(number, f"{day} {meal} replaced")
                self.plan[key] = Slot(*key, name, int(people))

    def scaled(self, slot: Slot) -> list[Ingredient]:
        recipe = self.recipes[slot.recipe]
        factor = Fraction(slot.people, recipe.serves)
        return [item.scaled(factor) for item in recipe.ingredients]

    def show(self, amount: Fraction, dimension: str) -> str:
        units = DISPLAY[self.options["system"], dimension]
        unit = next((u for u in units if amount >= UNITS[u][1]), units[-1])
        return f"{pretty(amount / UNITS[unit][1])} {unit}"


def pretty(value: Fraction) -> str:
    """Round to the nearest eighth and print as a mixed number."""
    eighths = round(value * 8)
    if eighths == 0 and value > 0:
        return "<1/8"
    whole, rest = divmod(eighths, 8)
    if not rest:
        return str(whole)
    part = Fraction(rest, 8)
    return f"{whole} {part}" if whole else str(part)


def print_plan(kitchen: Kitchen) -> None:
    print("MEAL PLAN")
    slots = [kitchen.plan[key] for key in sorted(kitchen.plan)]
    if not slots:
        print("  (empty)")
    for day, meals in groupby(slots, key=attrgetter("day")):
        print(f"\n{DAYS[day].title()}")
        for slot in meals:
            print(f"  {MEALS[slot.meal]:<9} {slot.recipe} (for {slot.people})")
            for item in kitchen.scaled(slot):
                print(f"      {kitchen.show(item.amount, item.dimension):>10}  {item.name}")


def print_shopping(kitchen: Kitchen) -> None:
    needed: defaultdict[tuple[str, str], Fraction] = defaultdict(Fraction)
    for key in sorted(kitchen.plan):
        for item in kitchen.scaled(kitchen.plan[key]):
            needed[item.name, item.dimension] += item.amount

    print("\nSHOPPING LIST")
    covered = []
    for (name, dimension), amount in sorted(needed.items()):
        short = amount - kitchen.pantry.get((name, dimension), 0)
        if short > 0:
            print(f"  {name:<18} {kitchen.show(short, dimension)}")
        else:
            covered.append(name)
    if covered:
        print("  already in pantry:", ", ".join(covered))
    unused = [name for name, dim in sorted(kitchen.pantry) if (name, dim) not in needed]
    if unused:
        print("  pantry items not used:", ", ".join(unused))


def print_summary(kitchen: Kitchen) -> None:
    uses = Counter(slot.recipe for _, slot in sorted(kitchen.plan.items()))
    print("\nSUMMARY")
    print(f"  meals planned: {sum(uses.values())} of {len(DAYS) * len(MEALS)}")
    for name, count in sorted(uses.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  {name}: {count}x")
    if idle := sorted(set(kitchen.recipes) - set(uses)):
        print("  never cooked:", ", ".join(idle))
    if kitchen.problems:
        print(f"\nPROBLEMS ({len(kitchen.problems)})")
        for problem in kitchen.problems:
            print(f"  {problem}")


def main() -> int:
    kitchen = Kitchen()
    kitchen.load(sys.stdin)
    print_plan(kitchen)
    print_shopping(kitchen)
    print_summary(kitchen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
