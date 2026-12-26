"""Arithmetic on dates that section 2 has already checked."""
import datetime


def days_between(first: str, second: str) -> int:
    """The number of days from first to second; negative if second is earlier."""
    difference = datetime.date.fromisoformat(second) - datetime.date.fromisoformat(first)
    return difference.days
