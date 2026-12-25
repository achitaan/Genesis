"""The fields that a project defines for itself."""

import re
from dataclasses import dataclass

import values

RESERVED = {"id", "title", "status", "priority", "owner", "due", "label", "labels", "needs",
            "blocked", "created", "updated", "events", "and", "or", "not"}
AMOUNT = re.compile(r"0|[1-9][0-9]{0,5}")


def field_name(raw):
    """The name of an own field; `severity-=...` must not look like one."""
    name = values.name(raw)
    if name in RESERVED or name.endswith("-"):
        raise ValueError(raw)
    return name


def _amount(raw):
    if not AMOUNT.fullmatch(raw):
        raise ValueError(raw)
    return int(raw)


READERS = {"text": values.text, "number": _amount, "day": values.day}


@dataclass
class Field:
    name: str
    kind: str               # text, number, day or list
    words: tuple = ()       # of a list

    def read(self, raw):
        """The value in raw, None for an empty text; ValueError if it does not fit."""
        if not raw.strip():
            return None
        if self.words:
            if raw not in self.words:
                raise ValueError(raw)
            return raw
        return READERS[self.kind](raw)

    def show(self):
        return ", ".join(self.words) if self.words else self.kind


def kind(raw):
    """Read a KIND into (kind, words)."""
    if raw in READERS:
        return raw, ()
    words = values.names(raw)
    if len(words) < 2:
        raise ValueError(raw)
    return "list", tuple(words)
