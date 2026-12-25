"""Spans of time written `2h30m`."""
from model.values import all_digits


def read_count(text: str, largest: int) -> int:
    """A number from 1 to largest without leading zeros, or -1."""
    if not all_digits(text) or len(text) > 4 or text[0] == "0":
        return -1
    count = int(text)
    return count if count <= largest else -1


def time_minutes(text: str) -> int:
    """The minutes of a TIME, or -1 if it is not one."""
    hours = 0
    rest = text
    mark = text.find("h")
    if mark >= 0:
        hours = read_count(text[:mark], 9999)
        if hours < 0:
            return -1
        rest = text[mark + 1:]
        if rest == "":
            return hours * 60
    if not rest.endswith("m"):
        return -1
    minutes = read_count(rest[:-1], 59)
    if minutes < 0:
        return -1
    return hours * 60 + minutes


def time_text(total: int) -> str:
    """A sum of minutes, written like a TIME; nothing is `0m`."""
    hours = total // 60
    minutes = total % 60
    text = ""
    if hours > 0:
        text += str(hours) + "h"
    if minutes > 0 or hours == 0:
        text += str(minutes) + "m"
    return text
