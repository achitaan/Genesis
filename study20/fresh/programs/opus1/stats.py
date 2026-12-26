"""Print summary statistics and a histogram for the numbers on stdin."""

import statistics
import sys
from fractions import Fraction

BINS = 5


def fixed(value, places):
    """Format with fixed decimals, never producing a negative zero."""
    text = f"{float(value):.{places}f}"
    return text.lstrip("-") if float(text) == 0 else text


def histogram(numbers):
    """Return (low, high, count) per bin; the maximum is in the last bin."""
    low = min(numbers)
    width = (max(numbers) - low) / BINS
    counts = [0] * BINS
    for number in numbers:
        # With all numbers equal the bins have no width; use the first.
        index = (number - low) // width if width else 0
        counts[min(index, BINS - 1)] += 1
    return [
        (low + i * width, low + (i + 1) * width, count)
        for i, count in enumerate(counts)
    ]


def main():
    # Fractions keep values that lie exactly on a bin boundary in the right bin.
    numbers = [Fraction(field) for field in sys.stdin.readline().split()]
    print("count", len(numbers))
    print("mean", fixed(statistics.mean(numbers), 3))
    print("median", fixed(statistics.median(numbers), 3))
    print("stdev", fixed(statistics.pstdev(numbers), 3))
    print("min", fixed(min(numbers), 3))
    print("max", fixed(max(numbers), 3))
    for low, high, count in histogram(numbers):
        print(f"{fixed(low, 2)}..{fixed(high, 2)} {count}")


if __name__ == "__main__":
    main()
