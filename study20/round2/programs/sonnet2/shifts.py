import sys
from collections import defaultdict


def minutes(clock):
    h, m = clock.split(":")
    return int(h) * 60 + int(m)


def main():
    shifts = defaultdict(list)
    # +1/-1 changes in the number of active shifts, per minute of the day
    delta = [0] * 1441
    for line in sys.stdin:
        if not line.strip():
            continue
        name, span = line.split()
        start, end = map(minutes, span.split("-"))
        if end <= start:
            end += 1440
        shifts[name].append((start, end))
        delta[start] += 1
        if end <= 1440:
            delta[end] -= 1
        else:
            delta[1440] -= 1
            delta[0] += 1
            delta[end - 1440] -= 1

    for name in sorted(shifts):
        total = 0
        covered = 0  # end of the time already counted
        for start, end in sorted(shifts[name]):
            if end > covered:
                total += end - max(start, covered)
                covered = end
        print(f"{name} {total // 60}:{total % 60:02d}")

    active = peak = peak_at = 0
    for minute in range(1440):
        active += delta[minute]
        if active > peak:
            peak, peak_at = active, minute
    print(f"peak {peak} {peak_at // 60:02d}:{peak_at % 60:02d}")


if __name__ == "__main__":
    main()
