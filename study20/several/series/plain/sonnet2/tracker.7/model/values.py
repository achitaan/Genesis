"""The kinds of value of the specification and how they are read."""

DIGITS = "0123456789"
LETTERS = "abcdefghijklmnopqrstuvwxyz"
FIXED_STATUSES = ["open", "done", "dropped"]
DEFAULT_STEPS = ["active"]


def all_digits(text: str) -> bool:
    if text == "":
        return False
    for char in text:
        if char not in DIGITS:
            return False
    return True


def normalize_text(text: str) -> str:
    """Runs of white space become one space; may give the empty text."""
    return " ".join(text.split())


def is_name(word: str) -> bool:
    """A person or a label."""
    if word == "" or word == "none" or word[0] not in LETTERS:
        return False
    for char in word:
        if char not in LETTERS and char not in DIGITS and char != "-":
            return False
    return True


def is_step(word: str) -> bool:
    return is_name(word) and word not in FIXED_STATUSES


def are_steps(words: list[str]) -> bool:
    """Whether these can be the steps of a project."""
    return (len(words) > 0 and len(set(words)) == len(words)
            and all([is_step(word) for word in words]))


def is_id(text: str) -> bool:
    return all_digits(text) and len(text) <= 4 and text[0] != "0"


def is_priority(text: str) -> bool:
    return text in ["1", "2", "3", "4", "5"]


def is_date(text: str) -> bool:
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    if not all_digits(text[0:4] + text[5:7] + text[8:10]):
        return False
    year = int(text[0:4])
    month = int(text[5:7])
    day = int(text[8:10])
    if year < 1 or month < 1 or month > 12 or day < 1:
        return False
    lengths = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    longest = lengths[month - 1]
    if month == 2 and year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
        longest = 29
    return day <= longest


def split_list(text: str) -> list[str]:
    """The parts of a comma separated list; an empty text is an empty list."""
    if text.strip() == "":
        return []
    return [part.strip() for part in text.split(",")]


def unique_names(names: list[str]) -> list[str]:
    return sorted(set(names))


def unique_ids(ids: list[int]) -> list[int]:
    return sorted(set(ids))
