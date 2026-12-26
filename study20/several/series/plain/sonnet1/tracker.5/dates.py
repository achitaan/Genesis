"""Calculating with days written as in forms.is_date."""

from datetime import date, timedelta


def days_between(first: str, second: str) -> int:
    """How many days the second day is after the first; negative if before."""
    return (date.fromisoformat(second) - date.fromisoformat(first)).days


def shift_day(day: str, days: int) -> str:
    """The day that is so many days later; earlier if the number is negative."""
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()
