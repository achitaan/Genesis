"""Scale recipes to the ordered number of people and print a shopping list."""

import sys
from collections import defaultdict
from fractions import Fraction


def parse_recipes(lines):
    """Return {name: (serves, [(quantity, unit, ingredient), ...])}."""
    recipes = {}
    ingredients = None  # list for the current block, None between blocks
    for line in lines:
        fields = line.split()
        if not fields:
            ingredients = None
        elif ingredients is None:
            name, _, serves = fields
            ingredients = []
            recipes[name] = (int(serves), ingredients)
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
    lines = sys.stdin.read().splitlines()
    divider = lines.index("---")
    recipes = parse_recipes(lines[:divider])

    totals = defaultdict(Fraction)  # (ingredient, unit) -> amount
    for line in lines[divider + 1:]:
        if not line.strip():
            continue
        name, people = line.split()
        if name not in recipes:
            print(f"unknown recipe: {name}")
            continue
        serves, ingredients = recipes[name]
        scale = Fraction(int(people), serves)
        for quantity, unit, ingredient in ingredients:
            totals[ingredient, unit] += quantity * scale

    if not totals:
        print("nothing to buy")
    for (ingredient, unit), amount in sorted(totals.items()):
        print(f"{ingredient}: {format_amount(amount)} {unit}")


if __name__ == "__main__":
    main()
