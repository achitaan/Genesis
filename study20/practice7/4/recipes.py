"""Scale recipes to a number of servings, convert kitchen units and build a shopping list."""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Iterator
from fractions import Fraction
from typing import NamedTuple

# Each unit maps to (dimension, size in the base unit of that dimension).
UNITS: dict[str, tuple[str, Fraction]] = {
    "tsp": ("volume", Fraction(5)),
    "tbsp": ("volume", Fraction(15)),
    "cup": ("volume", Fraction(240)),
    "ml": ("volume", Fraction(1)),
    "l": ("volume", Fraction(1000)),
    "g": ("mass", Fraction(1)),
    "kg": ("mass", Fraction(1000)),
    "oz": ("mass", Fraction(28)),
    "lb": ("mass", Fraction(448)),
}

ALIASES = {
    "teaspoon": "tsp", "teaspoons": "tsp", "tablespoon": "tbsp", "tablespoons": "tbsp",
    "cups": "cup", "gram": "g", "grams": "g", "litre": "l", "litres": "l",
    "pound": "lb", "pounds": "lb", "ounce": "oz", "ounces": "oz",
}

QUANTITY = re.compile(
    r"""^\s*
    (?:(?P<whole>\d+)\s+(?=\d+/))?
    (?:(?P<num>\d+)/(?P<den>\d+)|(?P<decimal>\d+(?:\.\d+)?))
    \s+(?P<rest>.+)$""",
    re.VERBOSE,
)


class Ingredient(NamedTuple):
    name: str
    amount: Fraction | None
    unit: str
    optional: bool = False


class Recipe:
    def __init__(self, title: str, serves: int) -> None:
        self.title = title
        self.serves = serves
        self.ingredients: list[Ingredient] = []
        self.steps: list[str] = []
        self.tags: set[str] = set()

    def scaled(self, servings: int) -> Iterator[Ingredient]:
        factor = Fraction(servings, self.serves)
        for item in self.ingredients:
            if item.amount is None:
                yield item
            else:
                yield item._replace(amount=item.amount * factor)


class ParseError(Exception):
    def __init__(self, line: int, message: str) -> None:
        super().__init__(f"line {line}: {message}")


def parse_ingredient(text: str) -> Ingredient:
    optional = text.endswith("(optional)")
    if optional:
        text = text.removesuffix("(optional)").rstrip()
    found = QUANTITY.match(text)
    if found is None:
        if text[:1].isdigit():
            raise ValueError(f"cannot read quantity in '{text}'")
        return Ingredient(text.lower(), None, "", optional)
    if found["decimal"] is not None:
        amount = Fraction(found["decimal"])
    else:
        if int(found["den"]) == 0:
            raise ValueError("division by zero in quantity")
        amount = Fraction(int(found["num"]), int(found["den"]))
    if found["whole"]:
        amount += int(found["whole"])
    if amount <= 0:
        raise ValueError("quantity must be positive")
    first, _, remainder = found["rest"].partition(" ")
    unit = ALIASES.get(first.lower(), first.lower())
    if unit in UNITS and remainder:
        return Ingredient(remainder.strip().lower(), amount, unit, optional)
    return Ingredient(found["rest"].strip().lower(), amount, "", optional)


def parse(lines: Iterable[str]) -> tuple[list[Recipe], dict[str, int], set[str], list[str]]:
    recipes: list[Recipe] = []
    orders: dict[str, int] = {}
    pantry: set[str] = set()
    errors: list[str] = []
    current: Recipe | None = None
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        try:
            if line.startswith("== "):
                title, sep, serves = line[3:].rpartition(" serves ")
                if not sep or not serves.isdigit() or int(serves) == 0:
                    current = None
                    raise ParseError(number, "header needs 'TITLE serves N'")
                if any(r.title.lower() == title.strip().lower() for r in recipes):
                    current = None
                    raise ParseError(number, f"recipe '{title.strip()}' already defined")
                current = Recipe(title.strip(), int(serves))
                recipes.append(current)
            elif line.startswith("cook "):
                current = None
                title, sep, people = line[5:].rpartition(" for ")
                if not sep or not people.isdigit() or int(people) == 0:
                    raise ParseError(number, "expected 'cook TITLE for N'")
                orders[title.lower()] = orders.get(title.lower(), 0) + int(people)
            elif line.startswith("pantry "):
                current = None
                pantry.update(p.strip().lower() for p in line[7:].split(",") if p.strip())
            elif current is None:
                raise ParseError(number, f"stray text '{line}'")
            elif line.startswith("- "):
                current.ingredients.append(parse_ingredient(line[2:]))
            elif line.startswith("#"):
                current.tags.update(tag.lower() for tag in re.findall(r"#(\w+)", line))
            else:
                current.steps.append(re.sub(r"^\d+[.)]\s*", "", line))
        except ParseError as error:
            errors.append(str(error))
        except ValueError as error:
            errors.append(str(ParseError(number, str(error))))
    return recipes, orders, pantry, errors


def mixed(value: Fraction) -> str:
    """Render 7/3 as '2 1/3', keeping awkward fractions as one decimal place."""
    if value.denominator not in (1, 2, 3, 4, 8):
        nearest = Fraction(round(value * 8), 8)
        if abs(nearest - value) > value / 20 or nearest == 0:
            return f"{float(value):.1f}"
        value = nearest
    whole, part = divmod(value.numerator, value.denominator)
    if part == 0:
        return str(whole)
    text = f"{part}/{value.denominator}"
    return f"{whole} {text}" if whole else text


def tidy(amount: Fraction, unit: str) -> tuple[Fraction, str]:
    """Move an amount to the most readable unit of the same family."""
    ladders = (("tsp", "tbsp", "cup"), ("g", "kg"), ("ml", "l"), ("oz", "lb"))
    for ladder in ladders:
        if unit not in ladder:
            continue
        base = amount * UNITS[unit][1]
        for candidate in reversed(ladder):
            converted = base / UNITS[candidate][1]
            if candidate == "cup":
                # Cups only when a measuring cup can actually show the amount.
                usable = converted >= Fraction(1, 4) and converted.denominator in (1, 2, 3, 4)
            else:
                usable = converted >= 1
            if usable:
                return converted, candidate
        return base / UNITS[ladder[0]][1], ladder[0]
    return amount, unit


def plural(unit: str, amount: Fraction) -> str:
    return "cups" if unit == "cup" and amount > 1 else unit


def describe(item: Ingredient) -> str:
    if item.amount is None:
        text = item.name
    else:
        amount, unit = tidy(item.amount, item.unit)
        text = " ".join(filter(None, (mixed(amount), plural(unit, amount), item.name)))
    return text + (" (optional)" if item.optional else "")


class ShoppingList:
    def __init__(self) -> None:
        self._totals: dict[tuple[str, str], Fraction] = {}
        self._loose: set[str] = set()
        self._sources: dict[str, set[str]] = {}

    def add(self, item: Ingredient, recipe: str) -> None:
        self._sources.setdefault(item.name, set()).add(recipe)
        if item.amount is None:
            self._loose.add(item.name)
            return
        if item.unit:
            dimension, size = UNITS[item.unit]
        else:
            dimension, size = "count", Fraction(1)
        key = (item.name, dimension)
        self._totals[key] = self._totals.get(key, Fraction(0)) + item.amount * size

    def __iter__(self) -> Iterator[str]:
        base_units = {"volume": "ml", "mass": "g", "count": ""}
        entries: dict[str, list[str]] = {}
        for (name, dimension), total in self._totals.items():
            unit = base_units[dimension]
            if dimension == "volume" and total < 240:
                unit, total = "tsp", total / 5
            amount, unit = tidy(total, unit)
            entries.setdefault(name, []).append(f"{mixed(amount)} {plural(unit, amount)}".strip())
        for name in sorted(self._sources):
            quantity = " + ".join(entries.get(name, [])) or "some"
            used = ", ".join(sorted(self._sources[name]))
            yield f"{name:<22} {quantity:<16} [{used}]"


def tag_index(recipes: Iterable[Recipe]) -> list[str]:
    index: dict[str, list[str]] = {}
    for recipe in recipes:
        for tag in recipe.tags or {"untagged"}:
            index.setdefault(tag, []).append(recipe.title)
    return [f"  {tag}: {', '.join(sorted(titles))}" for tag, titles in sorted(index.items())]


def main() -> None:
    recipes, orders, pantry, errors = parse(sys.stdin)
    by_title = {r.title.lower(): r for r in recipes}
    shopping = ShoppingList()
    if not orders:
        print("Nothing to cook.")
    for title, people in orders.items():
        recipe = by_title.get(title)
        if recipe is None:
            errors.append(f"no recipe called '{title}'")
            continue
        tags = f"  [{', '.join(sorted(recipe.tags))}]" if recipe.tags else ""
        print(f"{recipe.title} for {people} (written for {recipe.serves}){tags}")
        for item in recipe.scaled(people):
            print(f"  * {describe(item)}")
            if not item.optional and item.name not in pantry:
                shopping.add(item, recipe.title)
        for index, step in enumerate(recipe.steps, 1):
            print(f"  {index}. {step}")
        print()
    lines = list(shopping)
    if lines:
        print("SHOPPING LIST")
        for line in lines:
            print(line.rstrip())
    if pantry:
        print("Already in the pantry:", ", ".join(sorted(pantry)))
    if recipes:
        print("RECIPE INDEX")
        print(*tag_index(recipes), sep="\n")
    for error in errors:
        print("!", error)


if __name__ == "__main__":
    main()
