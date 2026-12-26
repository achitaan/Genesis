"""Fields that a project has of its own: their names, kinds and values.

A value is kept as the text that stands in the files; empty means no value.
"""

from dataclasses import dataclass, field

from forms import is_date, is_name, is_number, normalize, split_list

SIMPLE_KINDS = ["text", "number", "day"]
CHOICE = "choice"  # the kind of a field with a list of words
RESERVED_NAMES = [
    "id", "title", "status", "priority", "owner", "due", "label", "labels",
    "needs", "blocked", "created", "updated", "events", "and", "or", "not",
    "worked", "minutes",
]


def is_field_name(text: str) -> bool:
    return is_name(text) and not text.endswith("-") and text not in RESERVED_NAMES


@dataclass
class CustomField:
    name: str
    kind: str  # one of SIMPLE_KINDS, or CHOICE
    words: list[str] = field(default_factory=list)  # of a CHOICE, in their order

    def definition(self) -> str:
        """The kind as it stands in project.txt."""
        return ", ".join(self.words) if self.kind == CHOICE else self.kind

    def fit(self, value: str) -> str | None:
        """The value as it is kept, or None if it does not fit the kind."""
        if self.kind == "text":
            return normalize(value)
        if not value:
            return value
        if self.kind == "number":
            fits = is_number(value)
        elif self.kind == "day":
            fits = is_date(value)
        else:
            fits = value in self.words
        return value if fits else None

    def order_key(self, value: str) -> int | str:
        """What puts a value of this field into its order among the others."""
        if self.kind == "number":
            return int(value)
        if self.kind == CHOICE:
            return self.words.index(value)
        if self.kind == "text":
            return value.lower()
        return value


def read_kind(name: str, kind: str) -> CustomField | None:
    """The field with this kind, given as on the command line; None if it is none."""
    if kind in SIMPLE_KINDS:
        return CustomField(name, kind)
    words = split_list(kind)
    if len(words) < 2 or len(set(words)) != len(words) or not all(is_name(word) for word in words):
        return None
    return CustomField(name, CHOICE, words)
