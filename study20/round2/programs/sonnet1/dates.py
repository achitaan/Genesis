import sys
from datetime import date, timedelta

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def workdays(first, last):
    days = (last - first).days + 1
    if days <= 0:
        return 0
    weeks, rest = divmod(days, 7)
    return weeks * 5 + sum((first.weekday() + i) % 7 < 5 for i in range(rest))


def answer(line):
    command, *args = line.split()
    first = date.fromisoformat(args[0])
    if command == "diff":
        return (date.fromisoformat(args[1]) - first).days
    if command == "add":
        return (first + timedelta(days=int(args[1]))).isoformat()
    if command == "day":
        return WEEKDAYS[first.weekday()]
    if command == "workdays":
        return workdays(first, date.fromisoformat(args[1]))
    raise ValueError(f"unknown command: {command}")


def main():
    for line in sys.stdin.read().splitlines():
        if not line.strip():
            continue
        try:
            print(answer(line))
        except (ValueError, OverflowError):
            print("invalid")


if __name__ == "__main__":
    main()
