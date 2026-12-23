import sys
from datetime import date, timedelta

WEEKDAYS = [
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
]


def workdays(first, last):
    days = (last - first).days + 1
    if days <= 0:
        return 0
    weeks, rest = divmod(days, 7)
    extra = sum((first.weekday() + i) % 7 < 5 for i in range(rest))
    return weeks * 5 + extra


def answer(parts):
    command = parts[0]
    start = date.fromisoformat(parts[1])
    if command == "diff":
        return (date.fromisoformat(parts[2]) - start).days
    if command == "add":
        return (start + timedelta(days=int(parts[2]))).isoformat()
    if command == "day":
        return WEEKDAYS[start.weekday()]
    return workdays(start, date.fromisoformat(parts[2]))


def main():
    for line in sys.stdin:
        parts = line.split()
        if not parts:
            continue
        try:
            print(answer(parts))
        except (ValueError, OverflowError):
            print("invalid")


if __name__ == "__main__":
    main()
