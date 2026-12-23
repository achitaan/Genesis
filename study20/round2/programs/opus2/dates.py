import sys
from datetime import date, timedelta

WEEKDAYS = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


def parse_date(text):
    """Parse YYYY-MM-DD; raises ValueError if the date does not exist."""
    year, month, day = map(int, text.split("-"))
    return date(year, month, day)


def count_workdays(first, last):
    """Count Mondays to Fridays from first to last, both included."""
    days = (last - first).days + 1
    if days <= 0:
        return 0
    weeks, rest = divmod(days, 7)
    extra = sum((first.weekday() + i) % 7 < 5 for i in range(rest))
    return weeks * 5 + extra


def answer(command, args):
    first = parse_date(args[0])
    if command == "diff":
        return (parse_date(args[1]) - first).days
    if command == "add":
        return first + timedelta(days=int(args[1]))
    if command == "day":
        return WEEKDAYS[first.weekday()]
    if command == "workdays":
        return count_workdays(first, parse_date(args[1]))
    raise ValueError(f"unknown command: {command}")


def main():
    for line in sys.stdin:
        parts = line.split()
        if not parts:
            continue
        try:
            print(answer(parts[0], parts[1:]))
        except (ValueError, OverflowError):
            print("invalid")


if __name__ == "__main__":
    main()
