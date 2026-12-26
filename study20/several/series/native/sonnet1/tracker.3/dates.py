"""Days written as `2026-03-09`; as texts they compare in the order of time."""

from forms import DIGITS

DAYS_IN_MONTH = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def _is_leap_year(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _days_in_month(year: int, month: int) -> int:
    if month == 2 and _is_leap_year(year):
        return 29
    return DAYS_IN_MONTH[month - 1]


def is_date(text: str) -> bool:
    """Whether the text is an existing day such as 2026-03-09."""
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    digits = text[:4] + text[5:7] + text[8:]
    if not all(char in DIGITS for char in digits):
        return False
    year = int(text[:4])
    month = int(text[5:7])
    day = int(text[8:])
    return year >= 1 and 1 <= month <= 12 and 1 <= day <= _days_in_month(year, month)


def _day_number(year: int, month: int, day: int) -> int:
    before = year - 1
    number = before * 365 + before // 4 - before // 100 + before // 400
    for earlier in range(1, month):
        number += _days_in_month(year, earlier)
    return number + day


def day_number(date: str) -> int:
    """The number of a day, counted so that the next day has the next number."""
    return _day_number(int(date[:4]), int(date[5:7]), int(date[8:]))


def days_between(start: str, end: str) -> int:
    return day_number(end) - day_number(start)


def _date_of(number: int) -> str:
    """The day with this number."""
    year = number // 366 + 1
    while _day_number(year + 1, 1, 1) <= number:
        year += 1
    month = 1
    day = number - _day_number(year, 1, 1) + 1
    while day > _days_in_month(year, month):
        day -= _days_in_month(year, month)
        month += 1
    return f"{str(year).rjust(4, '0')}-{str(month).rjust(2, '0')}-{str(day).rjust(2, '0')}"


def add_days(date: str, days: int) -> str:
    """The day so many days after the date, or before it if `days` is negative."""
    return _date_of(day_number(date) + days)
