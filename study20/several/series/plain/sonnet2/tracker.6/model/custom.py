"""The fields that a project defines for itself."""
from model.values import all_digits, is_date, is_name, normalize_text

SIMPLE_KINDS = ["text", "number", "day"]
RESERVED = ["id", "title", "status", "priority", "owner", "due", "label", "labels",
            "needs", "blocked", "created", "updated", "events", "and", "or", "not",
            "worked", "minutes"]


class FieldDef:
    """An own field; `kind` is one of SIMPLE_KINDS, or empty for a list of words."""

    def __init__(self, name: str, kind: str, words: list[str]):
        self.name = name
        self.kind = kind
        self.words = words

    def kind_text(self) -> str:
        return self.kind if self.kind != "" else ", ".join(self.words)

    def tidy(self, value: str) -> str:
        """The form in which a value is kept."""
        return normalize_text(value) if self.kind == "text" else value

    def operators(self) -> list[str]:
        """The operators that a query may use for this field."""
        if self.kind == "text":
            return ["=", "!=", "~"]
        return ["=", "!=", "<", "<=", ">", ">="]

    def comparable(self, operator: str, value: str) -> bool:
        if operator not in self.operators():
            return False
        if self.kind == "text":
            return True
        if value == "none":
            return operator in ["=", "!="]
        return self.fits(value)

    def rank(self, value: str) -> tuple[int, str]:
        """Orders values of this kind; texts without regard to case."""
        if self.kind == "number":
            return (int(value), "")
        if self.kind == "":
            return (self.words.index(value), "")
        return (0, value.lower())

    def fits(self, value: str) -> bool:
        """Whether a tidied value, not empty, is one of this kind."""
        if self.kind == "text":
            return value != "" and value == normalize_text(value)
        if self.kind == "number":
            return all_digits(value) and len(value) <= 6 and (value == "0" or value[0] != "0")
        if self.kind == "day":
            return is_date(value)
        return value in self.words


def is_field_name(name: str) -> bool:
    return is_name(name) and not name.endswith("-") and name not in RESERVED


def define_field(name: str, parts: list[str]) -> FieldDef | None:
    """The field of this name and the parts of KIND; None if they make no kind."""
    if len(parts) == 1 and parts[0] in SIMPLE_KINDS:
        return FieldDef(name, parts[0], [])
    if len(parts) < 2 or len(set(parts)) != len(parts):
        return None
    if not all([is_name(part) for part in parts]):
        return None
    return FieldDef(name, "", parts)
