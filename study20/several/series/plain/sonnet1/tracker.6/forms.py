"""The forms of values: which texts are a person, a date, a list and so on."""

LETTERS = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
NONE = "none"  # how an empty value is shown; not allowed as a name

STATUSES = ["open", "active", "done", "dropped"]
CLOSED_STATUSES = ["done", "dropped"]
PRIORITIES = ["1", "2", "3", "4", "5"]

DAYS_IN_MONTH = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def normalize(text: str) -> str:
    """The text without white space at its ends and with single spaces."""
    return " ".join(text.split())


def split_list(text: str) -> list[str]:
    """The parts of a list with commas; an empty text is an empty list."""
    if not text.strip():
        return []
    return [part.strip() for part in text.split(",")]


def _consists_of(text: str, characters: str) -> bool:
    return all(char in characters for char in text)


def is_name(text: str) -> bool:
    """Whether the text may be the name of a person or a label."""
    if not text or text == NONE or text[0] not in LETTERS:
        return False
    return _consists_of(text, LETTERS + DIGITS + "-")


def is_id(text: str) -> bool:
    """Whether the text is a number from 1 to 9999 without leading zeros."""
    return 1 <= len(text) <= 4 and text[0] != "0" and _consists_of(text, DIGITS)


def _days_in_month(year: int, month: int) -> int:
    is_leap_year = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    if month == 2 and is_leap_year:
        return 29
    return DAYS_IN_MONTH[month - 1]


def is_date(text: str) -> bool:
    """Whether the text is an existing day such as 2026-03-09."""
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    if not _consists_of(text[:4] + text[5:7] + text[8:], DIGITS):
        return False
    year = int(text[:4])
    month = int(text[5:7])
    day = int(text[8:])
    return year >= 1 and 1 <= month <= 12 and 1 <= day <= _days_in_month(year, month)


def is_number(text: str) -> bool:
    """Whether the text is a number from 0 to 999999 without leading zeros."""
    if not 1 <= len(text) <= 6 or not _consists_of(text, DIGITS):
        return False
    return text == "0" or text[0] != "0"
