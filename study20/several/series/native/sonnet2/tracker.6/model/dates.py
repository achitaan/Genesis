"""Days written `2026-03-09`."""
from model.values import all_digits


def month_length(year: int, month: int) -> int:
    lengths = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if month == 2 and year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
        return 29
    return lengths[month - 1]


def is_date(text: str) -> bool:
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    if not all_digits(text[0:4] + text[5:7] + text[8:10]):
        return False
    year = int(text[0:4])
    month = int(text[5:7])
    day = int(text[8:10])
    if year < 1 or month < 1 or month > 12 or day < 1:
        return False
    return day <= month_length(year, month)


def day_number(date: str) -> int:
    """The number of the day, counted from the start of the calendar."""
    year = int(date[0:4])
    month = int(date[5:7])
    before = year - 1
    total = before * 365 + before // 4 - before // 100 + before // 400
    for earlier in range(1, month):
        total += month_length(year, earlier)
    return total + int(date[8:10])


def days_between(first: str, second: str) -> int:
    """How many days `second` is after `first`."""
    return day_number(second) - day_number(first)


def add_days(date: str, count: int) -> str:
    """The date `count` days after `date`, or before it if count is negative."""
    year = int(date[0:4])
    month = int(date[5:7])
    day = int(date[8:10]) + count
    while day > month_length(year, month):
        day -= month_length(year, month)
        month += 1
        if month > 12:
            month = 1
            year += 1
    while day < 1:
        month -= 1
        if month < 1:
            month = 12
            year -= 1
        day += month_length(year, month)
    return (str(year).rjust(4, "0") + "-" + str(month).rjust(2, "0") + "-"
            + str(day).rjust(2, "0"))
