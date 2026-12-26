"""Scale recipes and merge them into one shopping list.

Format:

    recipe Pancakes serves 4
      2 cups flour
      1 1/2 cups milk
      2 eggs
      pinch salt
    end
    pantry 500 g flour
    price flour 1.20 per 1 kg
    plan Pancakes for 10
"""

import re
import sys
from fractions import Fraction
from itertools import groupby
from math import ceil

# unit -> (dimension, size in base units)
UNITS = {
    "tsp": ("volume", Fraction(5)),
    "tbsp": ("volume", Fraction(15)),
    "cup": ("volume", Fraction(240)),
    "ml": ("volume", Fraction(1)),
    "l": ("volume", Fraction(1000)),
    "g": ("mass", Fraction(1)),
    "kg": ("mass", Fraction(1000)),
    "oz": ("mass", Fraction(2835, 100)),
    "lb": ("mass", Fraction(4536, 10)),
    "each": ("count", Fraction(1)),
    "dozen": ("count", Fraction(12)),
    "pinch": ("pinch", Fraction(1)),
}

ALIASES = {
    "teaspoon": "tsp", "teaspoons": "tsp", "tablespoon": "tbsp", "tablespoons": "tbsp",
    "cups": "cup", "gram": "g", "grams": "g", "kilo": "kg", "kilos": "kg",
    "litre": "l", "litres": "l", "liter": "l", "liters": "l", "ounce": "oz",
    "ounces": "oz", "pound": "lb", "pounds": "lb", "lbs": "lb", "pinches": "pinch",
}

# grams per millilitre, for ingredients we can convert between volume and mass
DENSITY = {
    "flour": Fraction(53, 100),
    "sugar": Fraction(85, 100),
    "butter": Fraction(96, 100),
    "rice": Fraction(80, 100),
    "milk": Fraction(103, 100),
    "oil": Fraction(92, 100),
}

AISLES = {
    "dairy": {"milk", "butter", "egg", "cheese", "cream", "yogurt"},
    "dry goods": {"flour", "sugar", "rice", "oil", "salt", "yeast", "pasta", "cocoa"},
    "produce": {"onion", "tomato", "garlic", "lemon", "apple", "banana", "carrot", "basil"},
}

QUANTITY = re.compile(
    r"""^\s*
        (?:(?P<whole>\d+)\s+(?P<num>\d+)/(?P<den>\d+)   # mixed number
          |(?P<fnum>\d+)/(?P<fden>\d+)                  # plain fraction
          |(?P<decimal>\d+(?:\.\d+)?))                  # integer or decimal
        \s*""",
    re.VERBOSE,
)


class RecipeError(ValueError):
    pass


def parse_quantity(text):
    """Return (amount, rest of line); amount is None if there is no number."""
    m = QUANTITY.match(text)
    if not m:
        return None, text.strip()
    try:
        if m["whole"]:
            value = int(m["whole"]) + Fraction(int(m["num"]), int(m["den"]))
        elif m["fnum"]:
            value = Fraction(int(m["fnum"]), int(m["fden"]))
        else:
            value = Fraction(m["decimal"])
    except ZeroDivisionError:
        raise RecipeError("fraction with zero denominator") from None
    return value, text[m.end():].strip()


def singular(word):
    if word.endswith("oes"):
        return word[:-2]
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def parse_ingredient(text):
    amount, rest = parse_quantity(text)
    words = rest.lower().split()
    if not words:
        raise RecipeError(f"no ingredient named in {text!r}")
    head = ALIASES.get(words[0], words[0])
    if head in UNITS and len(words) > 1:
        unit, words = head, words[1:]
        if words[0] == "of":
            words = words[1:]
    else:
        unit = "each"
    if amount is None:
        if unit != "pinch":
            raise RecipeError(f"no quantity in {text!r}")
        amount = Fraction(1)
    if amount <= 0:
        raise RecipeError(f"quantity must be positive in {text!r}")
    if not words:
        raise RecipeError(f"no ingredient named in {text!r}")
    words[-1] = singular(words[-1])
    return amount, unit, " ".join(words)


def to_base(amount, unit, name):
    """Convert to base units, preferring mass when the density is known."""
    dimension, size = UNITS[unit]
    base = amount * size
    if dimension == "volume" and name in DENSITY:
        return "mass", base * DENSITY[name]
    return dimension, base


def pretty_fraction(value):
    """Round to the nearest eighth and write as a mixed number."""
    eighths = round(value * 8)
    if eighths == 0 and value > 0:
        eighths = 1
    whole, part = divmod(eighths, 8)
    frac = Fraction(part, 8)
    if not part:
        return str(whole)
    return f"{whole} {frac}" if whole else str(frac)


def pretty_amount(dimension, base):
    if dimension == "mass":
        if base >= 1000:
            return f"{float(base / 1000):.2f} kg"
        return f"{ceil(base)} g"
    if dimension == "volume":
        if base >= 1000:
            return f"{float(base / 1000):.2f} l"
        if base >= 60:
            return f"{pretty_fraction(base / 240)} cup"
        if base >= 15:
            return f"{pretty_fraction(base / 15)} tbsp"
        return f"{pretty_fraction(base / 5)} tsp"
    if dimension == "pinch":
        n = ceil(base)
        return f"{n} pinch" + ("es" if n > 1 else "")
    return str(ceil(base))


class Recipe:
    def __init__(self, name, serves):
        self.name = name
        self.serves = serves
        self.items = []
        self.uses = []      # (other recipe name, batches)

    def add(self, line):
        if line.startswith("use "):
            batches, other = parse_quantity(line[4:])
            if batches is None or not other:
                raise RecipeError("expected: use <batches> <recipe>")
            self.uses.append((other.lower(), batches))
        else:
            self.items.append(parse_ingredient(line))


class Kitchen:
    def __init__(self):
        self.recipes = {}
        self.pantry = {}
        self.prices = {}
        self.plan = []
        self.errors = []

    def expand(self, key, factor, seen=()):
        """Yield (name, dimension, base amount, recipe) for a scaled recipe."""
        if key in seen:
            chain = " -> ".join(seen + (key,))
            raise RecipeError(f"recipe cycle: {chain}")
        recipe = self.recipes.get(key)
        if recipe is None:
            raise RecipeError(f"unknown recipe {key!r}")
        for amount, unit, name in recipe.items:
            dimension, base = to_base(amount * factor, unit, name)
            yield name, dimension, base, recipe.name
        for other, batches in recipe.uses:
            yield from self.expand(other, factor * batches, seen + (key,))

    def add_pantry(self, text):
        amount, unit, name = parse_ingredient(text)
        dimension, base = to_base(amount, unit, name)
        key = (name, dimension)
        self.pantry[key] = self.pantry.get(key, 0) + base

    def add_price(self, text):
        m = re.fullmatch(r"(.+?)\s+(\d+(?:\.\d{1,2})?)\s+per\s+(.+)", text)
        if not m:
            raise RecipeError("expected: price <item> <cost> per <quantity> <unit>")
        name = singular(m[1].lower())
        amount, rest = parse_quantity(m[3])
        unit = ALIASES.get(rest.lower(), rest.lower())
        if amount is None or unit not in UNITS or amount == 0:
            raise RecipeError(f"bad price quantity {m[3]!r}")
        dimension, base = to_base(amount, unit, name)
        self.prices[name, dimension] = Fraction(m[2]) / base

    def add_plan(self, text):
        m = re.fullmatch(r"(.+?)\s+for\s+(\d+)", text)
        if not m or int(m[2]) == 0:
            raise RecipeError("expected: plan <recipe> for <people>")
        self.plan.append((m[1].lower(), int(m[2])))

    def read(self, lines):
        current = None
        for number, raw in enumerate(lines, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            keyword, _, rest = line.partition(" ")
            try:
                if current is not None:
                    if line == "end":
                        self.recipes[current.name.lower()] = current
                        current = None
                    elif keyword == "recipe":
                        raise RecipeError(f"missing 'end' for {current.name}")
                    else:
                        current.add(line)
                elif keyword == "recipe":
                    m = re.fullmatch(r"(.+?)\s+serves\s+(\d+)", rest)
                    if not m or int(m[2]) == 0:
                        raise RecipeError("expected: recipe <name> serves <n>")
                    current = Recipe(m[1], int(m[2]))
                elif keyword == "pantry":
                    self.add_pantry(rest)
                elif keyword == "price":
                    self.add_price(rest)
                elif keyword == "plan":
                    self.add_plan(rest)
                else:
                    raise RecipeError(f"unrecognised line {line!r}")
            except RecipeError as err:
                self.errors.append(f"line {number}: {err}")
        if current is not None:
            self.errors.append(f"recipe {current.name} was never closed")

    def shopping(self):
        need = {}
        used_by = {}
        menu = []
        for key, people in self.plan:
            recipe = self.recipes.get(key)
            try:
                if recipe is None:
                    raise RecipeError(f"unknown recipe {key!r}")
                factor = Fraction(people, recipe.serves)
                parts = list(self.expand(key, factor))
            except RecipeError as err:
                self.errors.append(f"plan: {err}")
                continue
            menu.append((recipe.name, people, factor))
            for name, dimension, base, source in parts:
                need[name, dimension] = need.get((name, dimension), 0) + base
                used_by.setdefault(name, set()).add(source)
        return menu, need, used_by


def aisle_of(name):
    last = name.split()[-1]
    for aisle, members in AISLES.items():
        if last in members:
            return aisle
    return "other"


def render(kitchen):
    menu, need, used_by = kitchen.shopping()
    out = []
    if kitchen.errors:
        out.append("Problems:")
        out.extend(f"  ! {e}" for e in kitchen.errors)
        out.append("")
    if not menu:
        out.append("Nothing planned.")
        return out
    out.append("Menu:")
    for name, people, factor in menu:
        out.append(f"  {name} for {people} (x{pretty_fraction(factor)})")
    out.append("")

    rows = []
    covered = []
    total = Fraction(0)
    for (name, dimension), amount in need.items():
        have = kitchen.pantry.get((name, dimension), 0)
        short = amount - have
        if short <= 0:
            covered.append(name)
            continue
        rate = kitchen.prices.get((name, dimension))
        cost = None if rate is None else rate * short
        total += cost or 0
        rows.append((aisle_of(name), name, dimension, short, cost))

    rows.sort(key=lambda r: (r[0] == "other", r[0], r[1], r[2]))
    for aisle, group in groupby(rows, key=lambda r: r[0]):
        out.append(f"[{aisle}]")
        for _, name, dimension, short, cost in group:
            price = "   ?" if cost is None else f"{float(cost):7.2f}"
            sources = ", ".join(sorted(used_by[name]))
            out.append(f"  {pretty_amount(dimension, short):>10}  {name:<14} {price:>7}  ({sources})")
    out.append("")
    if covered:
        out.append("Already in the pantry: " + ", ".join(sorted(covered)))
    unpriced = sum(1 for r in rows if r[4] is None)
    note = f" (+ {unpriced} unpriced)" if unpriced else ""
    out.append(f"Estimated cost: {float(total):.2f}{note}")
    return out


def main():
    kitchen = Kitchen()
    kitchen.read(sys.stdin)
    print("\n".join(render(kitchen)))


if __name__ == "__main__":
    main()
