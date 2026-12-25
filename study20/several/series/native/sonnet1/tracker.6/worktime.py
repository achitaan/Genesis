"""Times of work such as `2h30m`, and the events that record them."""

from forms import DIGITS

MINUTES_PER_HOUR = 60
NO_TIME = "0m"
WORKED = "worked "  # how the event of a time of work begins


def _count(text: str, highest: int) -> int:
    """A number from 1 to `highest` without leading zeros, or 0 if it is none."""
    if not 1 <= len(text) <= 4 or text[0] == "0":
        return 0
    if not all(char in DIGITS for char in text):
        return 0
    number = int(text)
    return number if number <= highest else 0


def parse_time(text: str) -> int:
    """The minutes of a TIME such as `2h`, `45m` or `2h30m`, or 0 if it is none."""
    hours_text, h, minutes_text = text.partition("h")
    if not h:
        hours_text = ""
        minutes_text = text
    hours = 0
    if h:
        hours = _count(hours_text, 9999)
        if not hours:
            return 0
    minutes = 0
    if minutes_text:
        if not minutes_text.endswith("m"):
            return 0
        minutes = _count(minutes_text[:-1], MINUTES_PER_HOUR - 1)
        if not minutes:
            return 0
    return hours * MINUTES_PER_HOUR + minutes


def format_time(minutes: int) -> str:
    """A sum of minutes, written like a TIME; no time at all is `0m`."""
    hours = minutes // MINUTES_PER_HOUR
    rest = minutes % MINUTES_PER_HOUR
    text = f"{hours}h" if hours else ""
    if rest:
        text += f"{rest}m"
    return text or NO_TIME


def work_event(time: str, note: str) -> str:
    """The event for a TIME of work, with a note or an empty text."""
    return f"{WORKED}{time}: {note}" if note else f"{WORKED}{time}"


def minutes_of_event(event_text: str) -> int:
    """The minutes of work that an event records; 0 for any other event.

    An event that begins like work but has not its form gives 0 as well.
    """
    if not event_text.startswith(WORKED):
        return 0
    time, colon, note = event_text[len(WORKED) :].partition(": ")
    if colon and not note:
        return 0
    return parse_time(time)
