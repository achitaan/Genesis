"""Times like `2h30m`, and the events that record work."""
from trackerlib import values

PREFIX = "worked "


def part_of(text, most):
    """The number in front of `h` or `m`, or 0 if it does not fit."""
    number = values.parse_number(text)
    return number if number <= most else 0


def parse_time(text):
    """The minutes of a TIME, or 0 if it is none."""
    hours_text, has_hours, rest = text.partition("h")
    hours = part_of(hours_text, 9999) if has_hours else 0
    if has_hours and (hours == 0 or rest == ""):
        return hours * 60
    minutes_text = rest if has_hours else text
    minutes = part_of(minutes_text[:-1], 59) if minutes_text.endswith("m") else 0
    return hours * 60 + minutes if minutes > 0 else 0


def time_text(minutes):
    """A sum of minutes, written like a TIME; `0m` for nothing."""
    hours, rest = divmod(minutes, 60)
    text = str(hours) + "h" if hours > 0 else ""
    if rest > 0 or hours == 0:
        text += str(rest) + "m"
    return text


def event_text(minutes, comment):
    return PREFIX + time_text(minutes) + (": " + comment if comment != "" else "")


def is_work(text):
    return text.startswith(PREFIX)


def event_minutes(text):
    """The minutes that an event records: 0 if it is about something else."""
    if not is_work(text):
        return 0
    return parse_time(text[len(PREFIX):].partition(": ")[0])


def is_valid_event(text):
    """Whether the event is not about work, or records it in the right form."""
    if not is_work(text):
        return True
    time, colon, comment = text[len(PREFIX):].partition(": ")
    if parse_time(time) == 0:
        return False
    return colon == "" or (comment != "" and values.normalize(comment) == comment)
