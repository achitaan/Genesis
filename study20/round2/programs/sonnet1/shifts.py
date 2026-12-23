import sys

DAY = 24 * 60


def minutes(text):
    hours, mins = text.split(":")
    return int(hours) * 60 + int(mins)


def main():
    worked = {}
    active = [0] * DAY
    for line in sys.stdin.read().splitlines():
        if not line.strip():
            continue
        name, span = line.split()
        start, end = (minutes(part) for part in span.split("-"))
        if end <= start:
            end += DAY
        person = worked.setdefault(name, set())
        for minute in range(start, end):
            person.add(minute % DAY)
            active[minute % DAY] += 1

    for name in sorted(worked):
        hours, mins = divmod(len(worked[name]), 60)
        print(f"{name} {hours}:{mins:02d}")

    peak = max(active)
    hours, mins = divmod(active.index(peak), 60)
    print(f"peak {peak} {hours:02d}:{mins:02d}")


if __name__ == "__main__":
    main()
