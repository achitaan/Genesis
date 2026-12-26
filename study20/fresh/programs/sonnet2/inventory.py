#!/usr/bin/env python3
"""Track stock from "add", "remove" and "report" commands read on stdin."""
import sys
from decimal import ROUND_HALF_UP, Decimal


def money(value):
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def main():
    quantities = {}
    prices = {}
    for line in sys.stdin.read().splitlines():
        command, *args = line.split()
        if command == "add":
            name, qty, price = args
            quantities[name] = quantities.get(name, 0) + int(qty)
            prices[name] = Decimal(price)
        elif command == "remove":
            name, qty = args
            left = quantities.get(name, 0) - int(qty)
            if left < 0:
                print(f"short {name} {-left}")
            else:
                quantities[name] = left
        elif command == "report":
            total = Decimal(0)
            for name, qty in sorted(quantities.items()):
                if qty:
                    value = qty * prices[name]
                    total += value
                    print(name, qty, money(value))
            print("total", money(total))


if __name__ == "__main__":
    main()
