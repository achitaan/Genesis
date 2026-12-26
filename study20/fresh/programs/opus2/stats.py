"""Print summary statistics and a histogram for the numbers on stdin."""

import statistics
import sys
from fractions import Fraction

BINS = 5


def fixed(value, places):
    """Format with fixed decimals, never producing a negative zero."""
    return f"{round(float(value), places) + 0.0:.{places}f}"


def main():
    # Fractions keep values on a bin boundary from landing in the wrong bin.
    numbers = [Fraction(text) for text in sys.stdin.readline().split()]
    low, high = min(numbers), max(numbers)

    print("count", len(numbers))
    print("mean", fixed(statistics.mean(numbers), 3))
    print("median", fixed(statistics.median(numbers), 3))
    print("stdev", fixed(statistics.pstdev(numbers), 3))
    print("min", fixed(low, 3))
    print("max", fixed(high, 3))

    width = (high - low) / BINS
    counts = [0] * BINS
    for number in numbers:
        # The maximum belongs to the last bin; equal numbers all go in the first.
        index = min(int((number - low) / width), BINS - 1) if width else 0
        counts[index] += 1
    for i, count in enumerate(counts):
        print(f"{fixed(low + i * width, 2)}..{fixed(low + (i + 1) * width, 2)} {count}")


if __name__ == "__main__":
    main()
