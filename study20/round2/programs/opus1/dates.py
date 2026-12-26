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


def count_workdays(first, last):
    """Count Monday to Friday from first to last, both included."""
    if last < first:
        return 0
    weeks, extra = divmod((last - first).days + 1, 7)
    count = weeks * 5
    for i in range(extra):
        if (first.weekday() + i) % 7 < 5:
            count += 1
    return count


def answer(command, args):
    first = date.fromisoformat(args[0])
    if command == "add":
        return first + timedelta(days=int(args[1]))
    if command == "day":
        return WEEKDAYS[first.weekday()]
    second = date.fromisoformat(args[1])
    if command == "diff":
        return (second - first).days
    if command == "workdays":
        return count_workdays(first, second)
    raise ValueError(f"unknown command: {command}")


def main():
    for line in sys.stdin:
        if not line.strip():
            continue
        command, *args = line.split()
        try:
            print(answer(command, args))
        except (ValueError, OverflowError):
            print("invalid")


if __name__ == "__main__":
    main()
