#!/usr/bin/env python3
"""Summary statistics and a five-bin histogram for a list of numbers."""
import statistics
import sys
from fractions import Fraction

BINS = 5


def main():
    # Fractions keep bin boundaries exact.
    values = [Fraction(token) for token in sys.stdin.read().split()]
    if not values:
        print("count 0")
        return
    low, high = min(values), max(values)
    print("count", len(values))
    for name, value in (
        ("mean", statistics.mean(values)),
        ("median", statistics.median(values)),
        ("stddev", statistics.pstdev(values)),
        ("min", low),
        ("max", high),
    ):
        print(f"{name} {float(value):.3f}")

    width = (high - low) / BINS
    counts = [0] * BINS
    for value in values:
        # The maximum belongs to the last bin; if all are equal, use the first.
        index = min(int((value - low) / width), BINS - 1) if width else 0
        counts[index] += 1
    for i, count in enumerate(counts):
        left = float(low + i * width)
        right = float(low + (i + 1) * width)
        print(f"{left:.2f}..{right:.2f} {count}")


if __name__ == "__main__":
    main()
