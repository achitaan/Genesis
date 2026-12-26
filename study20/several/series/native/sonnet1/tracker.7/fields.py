"""The fields that a project has of its own: their names, kinds and values."""

from dataclasses import dataclass

from dates import is_date
from forms import DIGITS, is_name, normalize

TEXT = "text"
NUMBER = "number"
DAY = "day"
WORDS = "words"  # one of a list of words
SIMPLE_KINDS = [TEXT, NUMBER, DAY]

RESERVED_WORDS = [
    "id",
    "title",
    "status",
    "priority",
    "owner",
    "due",
    "label",
    "labels",
    "needs",
    "blocked",
    "created",
    "updated",
    "events",
    "worked",
    "minutes",
    "and",
    "or",
    "not",
]
LONGEST_NUMBER = 6


@dataclass
class OwnField:
    name: str
    kind: str
    words: list[str]  # in their order; empty unless the kind is WORDS

    def kind_text(self) -> str:
        """The kind as it stands in project.txt."""
        return ", ".join(self.words) if self.kind == WORDS else self.kind

    def rank(self, value: str) -> tuple[int, str]:
        """Where a value of this field stands among the others."""
        if self.kind == NUMBER:
            return (int(value), "")
        if self.kind == WORDS:
            return (self.words.index(value), "")
        if self.kind == TEXT:
            return (0, value.lower())
        return (0, value)

    def tidied(self, value: str) -> str:
        """The value as it stands in the files; empty if it does not fit."""
        if self.kind == TEXT:
            return normalize(value)
        if self.kind == NUMBER:
            return value if _is_number(value) else ""
        if self.kind == DAY:
            return value if is_date(value) else ""
        return value if value in self.words else ""


def _is_number(text: str) -> bool:
    """A whole number from 0 to 999999 without leading zeros."""
    if not 1 <= len(text) <= LONGEST_NUMBER:
        return False
    if len(text) > 1 and text[0] == "0":
        return False
    return all(char in DIGITS for char in text)


def is_field_name(text: str) -> bool:
    """Whether the text may be the name of an own field."""
    return is_name(text) and not text.endswith("-") and text not in RESERVED_WORDS


def are_words(words: list[str]) -> bool:
    """Whether the words may be the values of a field."""
    return (
        len(words) >= 2
        and all(is_name(word) for word in words)
        and len(set(words)) == len(words)
    )
