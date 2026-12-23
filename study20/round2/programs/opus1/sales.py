import csv
import io
import sys
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal


def format_money(amount):
    return f"{amount.quantize(Decimal('0.01'), ROUND_HALF_UP):,.2f}"


def main():
    revenue = defaultdict(Decimal)
    units_sold = defaultdict(lambda: defaultdict(Decimal))
    for row in csv.DictReader(io.StringIO(sys.stdin.read(), newline="")):
        region = row["region"]
        units = Decimal(row["units"])
        revenue[region] += units * Decimal(row["price"])
        units_sold[region][row["product"]] += units

    for region in sorted(revenue, key=lambda name: (-revenue[name], name)):
        products = units_sold[region]
        best = min(products, key=lambda name: (-products[name], name))
        print(f"{region:<12} {format_money(revenue[region]):>12} {best}")
    total = sum(revenue.values(), Decimal(0))
    print(f"{'TOTAL':<12} {format_money(total):>12}")


if __name__ == "__main__":
    main()
