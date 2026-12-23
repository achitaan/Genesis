"""Track stock from add/remove/report commands on stdin."""

import sys
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def money(value):
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP))


def print_report(quantities, prices):
    total = Decimal(0)
    for name in sorted(quantities):
        quantity = quantities[name]
        if quantity > 0:
            value = quantity * prices[name]
            total += value
            print(name, quantity, money(value))
    print("total", money(total))


def main():
    quantities = {}
    prices = {}
    for line in sys.stdin:
        match line.split():
            case ["add", name, quantity, price]:
                quantities[name] = quantities.get(name, 0) + int(quantity)
                prices[name] = Decimal(price)
            case ["remove", name, quantity]:
                missing = int(quantity) - quantities.get(name, 0)
                if missing > 0:
                    print("short", name, missing)
                elif name in quantities:
                    quantities[name] -= int(quantity)
            case ["report"]:
                print_report(quantities, prices)


if __name__ == "__main__":
    main()
