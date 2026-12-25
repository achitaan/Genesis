"""Times that people work, such as 2h30m, and the events that record them."""

from project.values import DIGITS, consists_of

WORK_START = "worked "
MINUTES_OF_DAY = 24 * 60
NO_TIME = "0m"


def format_time(minutes: int) -> str:
    hours = minutes // 60
    rest = minutes % 60
    if minutes == 0:
        return NO_TIME
    return (f"{hours}h" if hours > 0 else "") + (f"{rest}m" if rest > 0 else "")


def parse_time(text: str) -> int:
    """The minutes of a TIME; 0 if it does not have the right form."""
    hours = 0
    rest = text
    end = text.find("h")
    if end >= 0:
        hours = parse_part(text[:end], 9999)
        rest = text[end + 1:]
        if hours == 0 or rest == "":
            return hours * 60
    if not rest.endswith("m"):
        return 0
    minutes = parse_part(rest[:-1], 59)
    return hours * 60 + minutes if minutes > 0 else 0


def parse_part(text: str, most: int) -> int:
    """A number from 1 to most without leading zeros, or 0."""
    if not consists_of(text, DIGITS) or len(text) > 4 or text[0] == "0":
        return 0
    number = int(text)
    return number if number <= most else 0


def work_event(minutes: int, text: str) -> str:
    """The text of an event with work; text may be empty."""
    return WORK_START + format_time(minutes) + (": " + text if text != "" else "")


def event_minutes(event: str) -> int:
    """The minutes of an event; 0 if it has no work or a wrong form."""
    if not event.startswith(WORK_START):
        return 0
    time = event[len(WORK_START):]
    colon = time.find(": ")
    if colon >= 0:
        time = time[:colon]
    return parse_time(time)
