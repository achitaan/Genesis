"""The fields that a project defines for its issues itself."""

from project.dates import is_date
from project.values import DIGITS, consists_of, is_word, normalize, parse_words

RESERVED_WORDS = [
    "id", "title", "status", "priority", "owner", "due", "label", "labels", "needs",
    "blocked", "created", "updated", "events", "worked", "minutes",
    "and", "or", "not",
]
TEXT = "text"
NUMBER = "number"
DAY = "day"
CHOICE = "choice"
NUMBER_LENGTH = 6  # the most digits of a number


class OwnField:
    """A field; the choices are the values of a field of the kind CHOICE."""

    def __init__(self, name: str, kind: str, choices: list[str]) -> None:
        self.name = name
        self.kind = kind
        self.choices = choices

    def kind_text(self) -> str:
        """The kind as it is written in the project file."""
        return ", ".join(self.choices) if self.kind == CHOICE else self.kind

    def allows(self, value: str) -> bool:
        """Whether a value that is not empty fits the kind."""
        if self.kind == NUMBER:
            return is_own_number(value)
        if self.kind == DAY:
            return is_date(value)
        if self.kind == CHOICE:
            return value in self.choices
        return True

    def order_text(self, value: str) -> str:
        """A text whose order is that of the values; no value comes last."""
        if value == "":
            return "1"
        if self.kind == NUMBER:
            return "0" + value.zfill(NUMBER_LENGTH)
        if self.kind == CHOICE:
            return "0" + str(self.choices.index(value)).zfill(NUMBER_LENGTH)
        return "0" + value.lower()

    def tidied(self, value: str) -> str:
        return normalize(value) if self.kind == TEXT else value


def is_own_number(text: str) -> bool:
    if not consists_of(text, DIGITS) or len(text) > NUMBER_LENGTH:
        return False
    return text == "0" or text[0] != "0"


def is_own_name(text: str) -> bool:
    """Whether a field that a project defines can have this name."""
    return is_word(text) and not text.endswith("-") and text not in RESERVED_WORDS


def parse_own_field(name: str, kind: str) -> OwnField | None:
    """The field with this name and KIND; None if one of them is wrong."""
    if not is_own_name(name):
        return None
    if kind in [TEXT, NUMBER, DAY]:
        return OwnField(name, kind, [])
    choices = parse_words(kind)
    if choices is None or len(choices) < 2 or len(set(choices)) != len(choices):
        return None
    return OwnField(name, CHOICE, choices)
