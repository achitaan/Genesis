"""Times spent: how they are written and the events that record them."""
import re

# Hours 1 to 9999, minutes 1 to 59, no leading zeros, at least one of the two.
TIME = re.compile("(?:([1-9][0-9]{0,3})h)?(?:([1-9]|[1-5][0-9])m)?")
WORKED = "worked "


def parse_time(text: str) -> int | None:
    """The minutes of a TIME, or None if the text is not one."""
    match = TIME.fullmatch(text)
    if text == "" or match is None:
        return None
    return int(match.group(1) or 0) * 60 + int(match.group(2) or 0)


def format_time(minutes: int) -> str:
    """A sum, with as many hours as needed; no time at all is 0m."""
    hours, rest = divmod(minutes, 60)
    text = str(hours) + "h" if hours > 0 else ""
    if rest > 0 or hours == 0:
        text += str(rest) + "m"
    return text


def work_event(time: str, text: str) -> str:
    return WORKED + time + (": " + text if text != "" else "")


def event_minutes(event: str) -> int | None:
    """The minutes of an event with work; None for any other event."""
    if not event.startswith(WORKED):
        return None
    return parse_time(event[len(WORKED):].partition(": ")[0])
