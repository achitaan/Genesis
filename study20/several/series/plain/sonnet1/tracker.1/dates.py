"""Calculating with days written as in forms.is_date."""

from datetime import date


def days_between(first: str, second: str) -> int:
    """How many days the second day is after the first; negative if before."""
    return (date.fromisoformat(second) - date.fromisoformat(first)).days
