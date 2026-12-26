import csv
import sys
from collections import defaultdict
from decimal import Decimal


def main():
    revenue = defaultdict(Decimal)
    units_sold = defaultdict(lambda: defaultdict(Decimal))

    for row in csv.DictReader(sys.stdin):
        region = row["region"]
        units = Decimal(row["units"])
        revenue[region] += units * Decimal(row["price"])
        units_sold[region][row["product"]] += units

    for region in sorted(revenue, key=lambda name: (-revenue[name], name)):
        products = units_sold[region]
        best = min(products, key=lambda name: (-products[name], name))
        print(f"{region:<12} {revenue[region]:>12,.2f} {best}")

    total = sum(revenue.values(), Decimal(0))
    print(f"{'TOTAL':<12} {total:>12,.2f}")


if __name__ == "__main__":
    main()
