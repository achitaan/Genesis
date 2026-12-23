"""Track stock from add/remove/report commands on stdin."""

import sys
from decimal import Decimal


def print_report(quantities, prices):
    total = Decimal(0)
    for name in sorted(quantities):
        value = quantities[name] * prices[name]
        total += value
        print(f"{name} {quantities[name]} {value:.2f}")
    print(f"total {total:.2f}")


def main():
    quantities = {}  # only items with a positive quantity
    prices = {}
    for line in sys.stdin:
        match line.split():
            case ["add", name, qty, price]:
                prices[name] = Decimal(price)
                if int(qty) > 0:
                    quantities[name] = quantities.get(name, 0) + int(qty)
            case ["remove", name, qty]:
                left = quantities.get(name, 0) - int(qty)
                if left < 0:
                    print(f"short {name} {-left}")
                elif left == 0:
                    quantities.pop(name, None)
                else:
                    quantities[name] = left
            case ["report"]:
                print_report(quantities, prices)


if __name__ == "__main__":
    main()
