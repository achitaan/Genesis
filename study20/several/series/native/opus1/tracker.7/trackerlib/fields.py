"""The fields that a project defines for its issues."""
from trackerlib import values

RESERVED = [
    "id", "title", "status", "priority", "owner", "due", "label", "labels", "needs",
    "blocked", "created", "updated", "worked", "minutes", "events", "and", "or", "not",
]
SIMPLE_KINDS = ["text", "number", "day"]


class Field:
    """`kind` is text, number, day or choice; only a choice has words."""

    def __init__(self, name, kind, words):
        self.name = name
        self.kind = kind
        self.words = words

    def kind_text(self):
        """The kind as project.txt writes it."""
        if self.kind == "choice":
            return ", ".join(self.words)
        return self.kind

    def accept(self, value):
        """The value as it is stored, or an empty text if it does not fit the kind."""
        if self.kind == "text":
            return values.normalize(value)
        if self.kind == "number":
            fits = values.is_count(value)
        elif self.kind == "day":
            fits = values.is_date(value)
        else:
            fits = value in self.words
        return value if fits else ""

    def sort_text(self, value):
        """A text that sorts as the value does in this field."""
        if self.kind == "text":
            return value.lower()
        if self.kind == "number":
            return value.zfill(6)
        if self.kind == "day":
            return value
        return str(self.words.index(value)).zfill(6)


def is_field_name(text):
    return values.is_name(text) and not text.endswith("-") and text not in RESERVED


def parse_field(name, kind):
    """The field that has this name and this KIND, or None."""
    if not is_field_name(name):
        return None
    if kind in SIMPLE_KINDS:
        return Field(name, kind, [])
    words = values.parse_names(kind)
    if words is None or len(words) < 2 or len(set(words)) != len(words):
        return None
    return Field(name, "choice", words)
