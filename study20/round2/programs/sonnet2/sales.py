import csv
import io
import sys
from collections import defaultdict
from decimal import Decimal


def main():
    reader = csv.DictReader(io.StringIO(sys.stdin.read(), newline=""))
    revenue = defaultdict(Decimal)
    units = defaultdict(lambda: defaultdict(Decimal))
    for row in reader:
        region = row["region"]
        count = Decimal(row["units"])
        revenue[region] += count * Decimal(row["price"])
        units[region][row["product"]] += count

    for region in sorted(revenue, key=lambda r: (-revenue[r], r)):
        products = units[region]
        best = min(products, key=lambda p: (-products[p], p))
        print(f"{region:<12}{revenue[region]:>12,.2f} {best}")
    total = sum(revenue.values(), Decimal(0))
    print(f"{'TOTAL':<12}{total:>12,.2f}")


if __name__ == "__main__":
    main()
