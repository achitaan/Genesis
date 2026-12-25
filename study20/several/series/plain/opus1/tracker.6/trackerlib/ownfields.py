"""The fields that a project defines for itself: their names, kinds and values."""
from trackerlib import values

RESERVED_WORDS = [
    "id", "title", "status", "priority", "owner", "due", "label", "labels", "needs",
    "blocked", "created", "updated", "events", "worked", "minutes", "and", "or", "not",
]
# The kinds that are not a list of words.
SIMPLE_KINDS = ["text", "number", "day"]


def is_field_name(text):
    return values.is_name(text) and not text.endswith("-") and text not in RESERVED_WORDS


class OwnField:
    """`kind` is text, number, day or words; only the last has `words`."""

    def __init__(self, name, kind, words):
        self.name = name
        self.kind = kind
        self.words = words

    def kind_text(self):
        """The kind as project.txt writes it."""
        return ", ".join(self.words) if self.kind == "words" else self.kind

    def tidied(self, value):
        """A value (not empty) in the form of the files, or None if it does not fit."""
        if self.kind == "text":
            return values.normalize(value)
        if self.kind == "number":
            fits = values.is_count(value)
        elif self.kind == "day":
            fits = values.is_date(value)
        else:
            fits = value in self.words
        return value if fits else None

    def rank(self, value):
        """A value (not empty) as something that sorts in the order of the kind."""
        if self.kind == "text":
            return value.lower()
        if self.kind == "number":
            return int(value)
        if self.kind == "words":
            return self.words.index(value)
        return value

    def allows_comparison(self, operator, value):
        """Whether a query may compare this field in this way."""
        if self.kind == "text":
            return operator in ["=", "!=", "~"]
        if operator == "~":
            return False
        if value == "none":
            return operator in ["=", "!="]
        return value != "" and self.tidied(value) is not None

    def json_value(self, value):
        return int(value) if self.kind == "number" and value != "" else value


def parse_kind(name, text):
    """The field `name` of the kind that `text` describes, or None."""
    if text in SIMPLE_KINDS:
        return OwnField(name, text, [])
    words = values.parse_names(text)
    if words is None or len(words) < 2 or len(set(words)) != len(words):
        return None
    return OwnField(name, "words", words)
