"""Scale ordered recipes and print a combined shopping list."""
import sys
from collections import defaultdict
from fractions import Fraction


def parse_recipes(lines):
    """Return {name: (servings, [(quantity, unit, ingredient), ...])}."""
    recipes = {}
    ingredients = None  # list of the block being read, None between blocks
    for line in lines:
        fields = line.split()
        if not fields:
            ingredients = None
        elif ingredients is None:
            name, _, servings = fields
            ingredients = []
            recipes[name] = (int(servings), ingredients)
        else:
            quantity, unit, ingredient = fields
            ingredients.append((Fraction(quantity), unit, ingredient))
    return recipes


def format_amount(amount):
    whole, rest = divmod(amount, 1)
    if rest == 0:
        return str(whole)
    if whole == 0:
        return str(rest)
    return f"{whole} {rest}"


def main():
    lines = [line.strip() for line in sys.stdin]
    separator = lines.index("---")
    recipes = parse_recipes(lines[:separator])

    totals = defaultdict(Fraction)  # (ingredient, unit) -> amount
    for line in lines[separator + 1:]:
        if not line:
            continue
        name, people = line.split()
        if name not in recipes:
            print(f"unknown recipe: {name}")
            continue
        servings, ingredients = recipes[name]
        scale = Fraction(int(people), servings)
        for quantity, unit, ingredient in ingredients:
            totals[ingredient, unit] += quantity * scale

    if not totals:
        print("nothing to buy")
    for (ingredient, unit), amount in sorted(totals.items()):
        print(f"{ingredient}: {format_amount(amount)} {unit}")


if __name__ == "__main__":
    main()
