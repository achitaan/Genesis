"""The fields that a project defines itself."""
from model.dates import day_number, is_date
from model.values import all_digits, is_name, normalize_text

SIMPLE_KINDS = ["text", "number", "day"]
RESERVED = ["id", "title", "status", "priority", "owner", "due", "label",
            "labels", "needs", "blocked", "created", "updated", "events",
            "and", "or", "not", "worked", "minutes"]


class OwnField:
    """A field with a kind of SIMPLE_KINDS, or `words` with its values."""

    def __init__(self, name: str, kind: str, words: list[str]):
        self.name = name
        self.kind = kind
        self.words = words


def is_field_name(word: str) -> bool:
    return is_name(word) and not word.endswith("-") and word not in RESERVED


def make_field(name: str, parts: list[str]) -> OwnField:
    """The field with the KIND of these parts; the parts must be a KIND."""
    if len(parts) == 1:
        return OwnField(name, parts[0], [])
    return OwnField(name, "words", parts)


def is_kind(parts: list[str]) -> bool:
    if len(parts) == 1:
        return parts[0] in SIMPLE_KINDS
    for part in parts:
        if not is_name(part):
            return False
    return len(parts) >= 2 and len(set(parts)) == len(parts)


def kind_text(own: OwnField) -> str:
    """The KIND as written in project.txt."""
    return ", ".join(own.words) if own.kind == "words" else own.kind


def is_number(value: str) -> bool:
    if not all_digits(value) or len(value) > 6:
        return False
    return value == "0" or value[0] != "0"


def fits(own: OwnField, value: str) -> bool:
    """Whether a value, tidied if it is a text, may be stored."""
    if own.kind == "text":
        return value != "" and value == normalize_text(value)
    if own.kind == "number":
        return is_number(value)
    if own.kind == "day":
        return is_date(value)
    return value in own.words


def rank(own: OwnField, value: str) -> int:
    """The place of a value in the order of a field that is not a text."""
    if own.kind == "number":
        return int(value)
    if own.kind == "day":
        return day_number(value)
    return own.words.index(value)
