"""Times like `2h30m`, and the events that record work."""

from project.values import DIGITS, consists_of, is_id, is_text

WORK_START = "worked "
NO_TIME = "0m"
MINUTES_IN_HOUR = 60


def parse_time(text: str) -> int | None:
    """The minutes of a TIME, or None if it does not have the form of one."""
    if "h" not in text:
        return parse_minutes(text)
    hours, rest = text.split("h", 1)
    if not is_id(hours):  # numbers of hours have the same form
        return None
    minutes = 0 if rest == "" else parse_minutes(rest)
    return None if minutes is None else int(hours) * MINUTES_IN_HOUR + minutes


def parse_minutes(text: str) -> int | None:
    number = text[:-1]
    if not text.endswith("m") or not consists_of(number, DIGITS) or len(number) > 2:
        return None
    if number[0] == "0" or int(number) >= MINUTES_IN_HOUR:
        return None
    return int(number)


def format_time(minutes: int) -> str:
    """A sum of times, without a part that is 0."""
    if minutes == 0:
        return NO_TIME
    hours, rest = divmod(minutes, MINUTES_IN_HOUR)
    return (f"{hours}h" if hours > 0 else "") + (f"{rest}m" if rest > 0 else "")


def work_event_text(minutes: int, comment: str) -> str:
    """The text of an event that records work; the comment may be empty."""
    return WORK_START + format_time(minutes) + (": " + comment if comment != "" else "")


def is_work(event_text: str) -> bool:
    return event_text.startswith(WORK_START)


def parse_work(event_text: str) -> int | None:
    """The minutes that an event records, or None if its form is wrong."""
    time, colon, comment = event_text[len(WORK_START):].partition(": ")
    if colon != "" and not is_text(comment):
        return None
    return parse_time(time)
