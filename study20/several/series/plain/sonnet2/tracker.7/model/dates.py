"""Arithmetic on dates that section 2 has already checked."""
import datetime

MINUTES_PER_DAY = 24 * 60


def days_between(first: str, second: str) -> int:
    """The number of days from first to second; negative if second is earlier."""
    difference = datetime.date.fromisoformat(second) - datetime.date.fromisoformat(first)
    return difference.days


def add_days(day: str, days: int) -> str:
    """The day so many days later, or earlier for a negative number."""
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=days)).isoformat()


def in_range(day: str, first: str, last: str) -> bool:
    """Whether the day is between the two; an empty limit is no limit."""
    return (first == "" or day >= first) and (last == "" or day <= last)
