import sys
from collections import defaultdict

DAY = 24 * 60


def parse_time(text):
    hours, minutes = text.split(":")
    return int(hours) * 60 + int(minutes)


def covered_minutes(intervals):
    """Total length of the union of the (start, end) intervals."""
    total = 0
    covered_until = 0
    for start, end in sorted(intervals):
        start = max(start, covered_until)
        if end > start:
            total += end - start
            covered_until = end
    return total


def main():
    shifts = defaultdict(list)
    active = [0] * DAY
    for line in sys.stdin:
        if not line.strip():
            continue
        name, span = line.split()
        start, end = map(parse_time, span.split("-"))
        if end <= start:
            end += DAY
        shifts[name].append((start, end))
        for minute in range(start, end):
            active[minute % DAY] += 1

    for name in sorted(shifts):
        hours, minutes = divmod(covered_minutes(shifts[name]), 60)
        print(f"{name} {hours}:{minutes:02d}")

    peak = max(active)
    hours, minutes = divmod(active.index(peak), 60)
    print(f"peak {peak} {hours:02d}:{minutes:02d}")


if __name__ == "__main__":
    main()
