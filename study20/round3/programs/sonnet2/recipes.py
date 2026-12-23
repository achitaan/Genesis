#!/usr/bin/env python3
"""Scale ordered recipes and print a combined shopping list."""
import sys
from fractions import Fraction


def format_amount(amount):
    whole, remainder = divmod(amount.numerator, amount.denominator)
    if remainder == 0:
        return str(whole)
    fraction = f"{remainder}/{amount.denominator}"
    return f"{whole} {fraction}" if whole else fraction


def main():
    lines = iter(sys.stdin.read().splitlines())

    recipes = {}  # name -> (serves, [(quantity, unit, ingredient)])
    current = None
    for line in lines:
        parts = line.split()
        if parts == ["---"]:
            break
        if not parts:
            current = None
        elif current is None:
            name, _, serves = parts
            current = []
            recipes[name] = (Fraction(serves), current)
        else:
            quantity, unit, ingredient = parts
            current.append((Fraction(quantity), unit, ingredient))

    totals = {}  # (ingredient, unit) -> amount
    for line in lines:
        if not line.strip():
            continue
        name, people = line.split()
        if name not in recipes:
            print(f"unknown recipe: {name}")
            continue
        serves, ingredients = recipes[name]
        scale = Fraction(people) / serves
        for quantity, unit, ingredient in ingredients:
            key = (ingredient, unit)
            totals[key] = totals.get(key, 0) + quantity * scale

    if not totals:
        print("nothing to buy")
        return
    for (ingredient, unit), amount in sorted(totals.items()):
        print(f"{ingredient}: {format_amount(amount)} {unit}")


if __name__ == "__main__":
    main()
