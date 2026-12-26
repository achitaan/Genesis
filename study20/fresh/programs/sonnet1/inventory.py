#!/usr/bin/env python3
"""Track stock quantities and prices from commands on stdin."""
import sys
from decimal import Decimal


def main():
    quantities = {}
    prices = {}
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "add":
            name, qty, price = parts[1], int(parts[2]), Decimal(parts[3])
            quantities[name] = quantities.get(name, 0) + qty
            prices[name] = price
        elif parts[0] == "remove":
            name, qty = parts[1], int(parts[2])
            held = quantities.get(name, 0)
            if qty > held:
                print(f"short {name} {qty - held}")
            else:
                quantities[name] = held - qty
        elif parts[0] == "report":
            total = Decimal(0)
            for name in sorted(quantities):
                qty = quantities[name]
                if qty:
                    value = qty * prices[name]
                    total += value
                    print(f"{name} {qty} {value:.2f}")
            print(f"total {total:.2f}")


if __name__ == "__main__":
    main()
