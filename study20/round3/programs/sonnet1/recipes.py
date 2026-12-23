#!/usr/bin/env python3
"""Scale recipes to the ordered head counts and print a shopping list."""
import sys
from collections import defaultdict
from fractions import Fraction


def parse(lines):
    """Return ({name: (serves, ingredients)}, order_lines)."""
    recipes = {}
    current = None
    for index, line in enumerate(lines):
        fields = line.split()
        if fields == ["---"]:
            return recipes, lines[index + 1:]
        if not fields:
            current = None
        elif current is None:
            name, _, serves = fields
            current = []
            recipes[name] = (Fraction(serves), current)
        else:
            quantity, unit, ingredient = fields
            current.append((Fraction(quantity), unit, ingredient))
    return recipes, []


def format_amount(amount):
    whole, remainder = divmod(amount.numerator, amount.denominator)
    if not remainder:
        return str(whole)
    fraction = f"{remainder}/{amount.denominator}"
    return f"{whole} {fraction}" if whole else fraction


def main():
    recipes, orders = parse(sys.stdin.read().splitlines())
    totals = defaultdict(Fraction)  # (ingredient, unit) -> amount
    for line in orders:
        if not line.strip():
            continue
        name, people = line.split()
        if name not in recipes:
            print(f"unknown recipe: {name}")
            continue
        serves, ingredients = recipes[name]
        scale = Fraction(people) / serves
        for quantity, unit, ingredient in ingredients:
            totals[ingredient, unit] += quantity * scale

    if not totals:
        print("nothing to buy")
        return
    for (ingredient, unit), amount in sorted(totals.items()):
        print(f"{ingredient}: {format_amount(amount)} {unit}")


if __name__ == "__main__":
    main()
