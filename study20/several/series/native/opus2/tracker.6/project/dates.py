"""Days, written like 2026-03-09, and counting with them."""

from project.values import DIGITS, consists_of

MONTH_LENGTHS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def is_leap_year(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def month_length(year: int, month: int) -> int:
    if month == 2 and is_leap_year(year):
        return 29
    return MONTH_LENGTHS[month - 1]


def is_date(text: str) -> bool:
    parts = text.split("-")
    if [len(part) for part in parts] != [4, 2, 2]:
        return False
    for part in parts:
        if not consists_of(part, DIGITS):
            return False
    year = int(parts[0])
    month = int(parts[1])
    day = int(parts[2])
    if year < 1 or month < 1 or month > 12 or day < 1:
        return False
    return day <= month_length(year, month)


def days_before_year(year: int) -> int:
    before = year - 1
    return before * 365 + before // 4 - before // 100 + before // 400


def day_number(date: str) -> int:
    """The number of the day of a DATE; 0001-01-01 is 1."""
    year = int(date[:4])
    days = days_before_year(year)
    for month in range(1, int(date[5:7])):
        days += month_length(year, month)
    return days + int(date[8:10])


def date_of_day(number: int) -> str:
    """The DATE of a day number."""
    year = number // 366 + 1  # not too late
    while days_before_year(year + 1) < number:
        year += 1
    day = number - days_before_year(year)
    month = 1
    while day > month_length(year, month):
        day -= month_length(year, month)
        month += 1
    return f"{year:04d}-{month:02d}-{day:02d}"
