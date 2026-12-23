#!/usr/bin/env python3
"""Print summary statistics and a histogram for one line of numbers."""
import statistics
import sys
from fractions import Fraction

BINS = 5


def histogram(values):
    """Return (low, high, count) for equal bins; the last includes the maximum.

    Fractions keep values that fall on a boundary in the correct bin. If all
    values are equal, they are counted in the first bin.
    """
    low = min(values)
    width = (max(values) - low) / BINS
    counts = [0] * BINS
    for value in values:
        index = min(int((value - low) / width), BINS - 1) if width else 0
        counts[index] += 1
    return [
        (low + i * width, low + (i + 1) * width, count)
        for i, count in enumerate(counts)
    ]


def main():
    values = [Fraction(field) for field in sys.stdin.readline().split()]
    print("count", len(values))
    summary = {
        "mean": statistics.mean(values),
        "median": statistics.median(values),
        "stddev": statistics.pstdev(values),
        "min": min(values),
        "max": max(values),
    }
    for name, value in summary.items():
        print(f"{name} {float(value):.3f}")
    for low, high, count in histogram(values):
        print(f"{float(low):.2f}..{float(high):.2f} {count}")


if __name__ == "__main__":
    main()
