"""The FIELD=VALUE, FIELD+=VALUE and FIELD-=VALUE of the command set."""
from trackerlib import values
from trackerlib.errors import refused


class Assignment:
    """One change of `set`. Only the slot of its field is used."""

    def __init__(self, field, operator):
        self.field = field
        self.operator = operator
        self.text = ""
        self.names = []
        self.numbers = []

    def written(self):
        """The new value as the files write it."""
        if self.field == "labels":
            return ", ".join(self.names)
        if self.field == "needs":
            return values.number_list(self.numbers)
        return self.text


def moved(value, operator, amount):
    return value + amount if operator == "+=" else value - amount


def merged_labels(old, operator, parts):
    kept = [name for name in old if name not in parts]
    if operator == "+=":
        kept.extend(parts)
    return sorted(kept)


def merged_needs(old, operator, parts):
    kept = [number for number in old if number not in parts]
    if operator == "+=":
        kept.extend(parts)
    return sorted(kept)


def in_full(change, issue):
    """The change with `=` that does the same to `issue` as it is now."""
    if change.operator == "=":
        return change
    full = Assignment(change.field, "=")
    if change.field == "labels":
        full.names = merged_labels(issue.labels, change.operator, change.names)
    elif change.field == "needs":
        full.numbers = merged_needs(issue.needs, change.operator, change.numbers)
    elif change.field == "priority":
        priority = moved(issue.priority, change.operator, int(change.text))
        full.text = str(min(5, max(1, priority)))
    else:
        if issue.due == "":
            raise refused("#" + str(issue.number) + " has no due date")
        full.text = values.shift_date(issue.due, moved(0, change.operator, int(change.text)))
    return full
