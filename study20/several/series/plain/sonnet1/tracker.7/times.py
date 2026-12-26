"""Spans of time such as `2h`, `45m` or `2h30m`, counted in minutes."""

from forms import is_id

MINUTES_PER_HOUR = 60


def parse_time(text: str) -> int | None:
    """The minutes of a TIME, or None if the text is not one."""
    hours, h, rest = text.partition("h")
    if not h:
        hours, rest = "", text
    elif not is_id(hours):
        return None
    total = int(hours or 0) * MINUTES_PER_HOUR
    if not rest:
        return total if h else None
    minutes = rest[:-1]
    if not rest.endswith("m") or not is_id(minutes) or int(minutes) >= MINUTES_PER_HOUR:
        return None
    return total + int(minutes)


def time_text(minutes: int) -> str:
    """How a sum of time is written."""
    hours, rest = divmod(minutes, MINUTES_PER_HOUR)
    if not hours:
        return f"{rest}m"
    return f"{hours}h{rest}m" if rest else f"{hours}h"
