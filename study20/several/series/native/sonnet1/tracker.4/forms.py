"""The forms of values: which texts are a person, a date, a list and so on."""

LETTERS = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
NONE = "none"  # how an empty value is shown; not allowed as a name

STATUSES = ["open", "active", "done", "dropped"]
CLOSED_STATUSES = ["done", "dropped"]
PRIORITIES = ["1", "2", "3", "4", "5"]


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
