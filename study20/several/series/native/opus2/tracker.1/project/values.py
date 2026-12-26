"""The forms of the values in arguments and files."""

DIGITS = "0123456789"
LETTERS = "abcdefghijklmnopqrstuvwxyz"
STATUSES = ["open", "active", "done", "dropped"]
PRIORITIES = ["1", "2", "3", "4", "5"]
NOBODY = "none"
MONTH_LENGTHS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


def normalize(text: str) -> str:
    """Drops white space at the ends and makes every run of it one space."""
    return " ".join(text.split())


def consists_of(text: str, characters: str) -> bool:
    """Whether text is not empty and made of these characters only."""
    if text == "":
        return False
    for character in text:
        if character not in characters:
            return False
    return True


def is_text(text: str) -> bool:
    """Whether text is not empty and has the normal form."""
    return text != "" and normalize(text) == text


def is_word(text: str) -> bool:
    """Whether text can be the name of a person or label."""
    return consists_of(text, LETTERS + DIGITS + "-") and text[0] in LETTERS and text != NOBODY


def is_id(text: str) -> bool:
    return consists_of(text, DIGITS) and len(text) <= 4 and text[0] != "0"


def is_date(text: str) -> bool:
    parts = text.split("-")
    if [len(part) for part in parts] != [4, 2, 2]:
        return False
    for part in parts:
        if not consists_of(part, DIGITS):
            return False
    year = int(parts[0])
    month = int(parts[1])
    day = int(parts[2])
    if year < 1 or month < 1 or month > 12 or day < 1:
        return False
    length = MONTH_LENGTHS[month - 1]
    if month == 2 and year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
        length = 29
    return day <= length


def day_number(date: str) -> int:
    """The number of the day of a DATE, counted from a fixed day."""
    year = int(date[:4])
    month = int(date[5:7])
    before = year - 1
    days = before * 365 + before // 4 - before // 100 + before // 400
    for length in MONTH_LENGTHS[:month - 1]:
        days += length
    if month > 2 and year % 4 == 0 and (year % 100 != 0 or year % 400 == 0):
        days += 1
    return days + int(date[8:10])


def split_list(text: str) -> list[str]:
    """The parts of a list with commas; an empty text is an empty list."""
    if text.strip() == "":
        return []
    return [part.strip() for part in text.split(",")]


def parse_words(text: str) -> list[str] | None:
    """The people or labels of a list in their order; None if one is wrong."""
    parts = split_list(text)
    for part in parts:
        if not is_word(part):
            return None
    return parts


def parse_ids(text: str) -> list[int] | None:
    """The sorted IDs of a list, each once; None if one is wrong."""
    ids: set[int] = set()
    for part in split_list(text):
        if not is_id(part):
            return None
        ids.add(int(part))
    return sorted(ids)
