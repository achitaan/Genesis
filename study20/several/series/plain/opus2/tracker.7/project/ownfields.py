"""The fields that a project defines itself, and their values."""

from project.values import DIGITS, consists_of, is_date, is_text, is_word, normalize, parse_words

RESERVED_WORDS = [
    "id", "title", "status", "priority", "owner", "due", "label", "labels", "needs", "blocked",
    "created", "updated", "worked", "minutes", "events", "and", "or", "not",
]
TEXT = "text"
NUMBER = "number"
DAY = "day"
CHOICE = "choice"  # one of a list of words
SIMPLE_KINDS = [TEXT, NUMBER, DAY]
MOST_DIGITS = 6


class Kind:
    """Which values a field can have."""

    def __init__(self, name: str, choices: list[str]) -> None:
        self.name = name
        self.choices = choices  # in their order; empty unless it is CHOICE

    def as_text(self) -> str:
        """The kind as it stands in the project file."""
        return ", ".join(self.choices) if self.name == CHOICE else self.name

    def read_value(self, text: str) -> str | None:
        """The value in the form of the files; None if it does not fit."""
        value = normalize(text) if self.name == TEXT else text
        return value if self.accepts(value) else None

    def accepts(self, value: str) -> bool:
        if self.name == TEXT:
            return is_text(value)
        if self.name == NUMBER:
            return is_whole_number(value)
        if self.name == DAY:
            return is_date(value)
        return value in self.choices


    def order_text(self, value: str) -> str:
        """A text whose order is the order of the values of this kind."""
        if self.name == NUMBER:
            return value.zfill(MOST_DIGITS)
        if self.name == CHOICE:
            return str(self.choices.index(value)).zfill(MOST_DIGITS)
        return value.lower()


class OwnField:
    def __init__(self, name: str, kind: Kind) -> None:
        self.name = name
        self.kind = kind


def is_whole_number(text: str) -> bool:
    if not consists_of(text, DIGITS) or len(text) > MOST_DIGITS:
        return False
    return text == "0" or text[0] != "0"


def is_field_name(text: str) -> bool:
    """Whether a project can define a field with this name."""
    return is_word(text) and not text.endswith("-") and text not in RESERVED_WORDS


def parse_kind(text: str) -> Kind | None:
    """The kind that a text describes, or None if it describes none."""
    if text in SIMPLE_KINDS:
        return Kind(text, [])
    choices = parse_words(text)
    if choices is None or len(choices) < 2 or len(set(choices)) != len(choices):
        return None
    return Kind(CHOICE, choices)
