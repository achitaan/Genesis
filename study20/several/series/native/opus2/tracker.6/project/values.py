"""The forms of the values in arguments and files."""

DIGITS = "0123456789"
LETTERS = "abcdefghijklmnopqrstuvwxyz"
STATUSES = ["open", "active", "done", "dropped"]
PRIORITIES = ["1", "2", "3", "4", "5"]
NOBODY = "none"
MOST_DIGITS = 9  # of numbers that are compared as texts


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


def parse_number_ranges(text: str) -> list[int] | None:
    """The sorted IDs of a list like `3,7-9`, each once; None if it is wrong."""
    ids: set[int] = set()
    for part in text.split(","):
        ends = part.strip().split("-")
        if len(ends) > 2 or not is_id(ends[0]) or not is_id(ends[-1]):
            return None
        first = int(ends[0])
        last = int(ends[-1])
        if first > last:
            return None
        ids.update(range(first, last + 1))
    return sorted(ids)
