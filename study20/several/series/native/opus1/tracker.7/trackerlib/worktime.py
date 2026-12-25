"""Times such as 2h30m, and the events that record work."""
from trackerlib import values

START = "worked "


def parse_time(text):
    """The minutes of a TIME, or 0 if `text` is none."""
    hours = 0
    rest = text
    if "h" in text:
        pieces = text.split("h", 1)
        hours = values.parse_number(pieces[0])
        if hours == 0:
            return 0
        rest = pieces[1]
        if rest == "":
            return hours * 60
    if not rest.endswith("m"):
        return 0
    minutes = values.parse_number(rest[:-1])
    if minutes == 0 or minutes > 59:
        return 0
    return hours * 60 + minutes


def time_text(total):
    """A sum of minutes as reports write it."""
    hours = total // 60
    minutes = total % 60
    if hours == 0:
        return str(minutes) + "m"
    if minutes == 0:
        return str(hours) + "h"
    return str(hours) + "h" + str(minutes) + "m"


def work_event(minutes, text):
    """The text of the event for so much work; `text` may be empty."""
    event = START + time_text(minutes)
    if text != "":
        event += ": " + text
    return event


def event_minutes(event):
    """The minutes of the text of an event: 0 if it is not about work, -1 if it has a wrong form."""
    if not event.startswith(START):
        return 0
    pieces = event[len(START):].split(": ", 1)
    minutes = parse_time(pieces[0])
    if minutes == 0:
        return -1
    if len(pieces) == 2 and (pieces[1] == "" or values.normalize(pieces[1]) != pieces[1]):
        return -1
    return minutes
