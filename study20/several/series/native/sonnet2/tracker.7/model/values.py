"""The kinds of value of the specification and how they are read."""

DIGITS = "0123456789"
LETTERS = "abcdefghijklmnopqrstuvwxyz"
# The statuses that no project can have as a step.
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


def is_id(text: str) -> bool:
    return all_digits(text) and len(text) <= 4 and text[0] != "0"


def is_priority(text: str) -> bool:
    return text in ["1", "2", "3", "4", "5"]


def split_list(text: str) -> list[str]:
    """The parts of a comma separated list; an empty text is an empty list."""
    if text.strip() == "":
        return []
    return [part.strip() for part in text.split(",")]


def unique_names(names: list[str]) -> list[str]:
    return sorted(set(names))


def unique_ids(ids: list[int]) -> list[int]:
    return sorted(set(ids))


def is_step_list(steps: list[str]) -> bool:
    """One or more steps, none named twice and none a fixed status."""
    for step in steps:
        if not is_name(step) or step in FIXED_STATUSES:
            return False
    return len(steps) > 0 and len(set(steps)) == len(steps)
