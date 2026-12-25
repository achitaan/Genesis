"""The changes that `set` is asked to make: FIELD=VALUE, FIELD+=VALUE, FIELD-=VALUE."""
from trackerlib import values
from trackerlib.errors import refused

# The fields that += and -= work on.
ADJUSTABLE_FIELDS = ["labels", "needs", "priority", "due"]


class Assignment:
    """A field with its new value. Only the slot of the field is used."""

    def __init__(self, field):
        self.field = field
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

    def resolved(self, project, issue):
        """The assignment in full, for the values that `issue` has now."""
        return self


class Adjustment:
    """A change relative to the present value. `sign` is 1 or -1.

    `parts` are the labels or numbers of a list, `amount` belongs to
    priority and due."""

    def __init__(self, field, sign, parts, amount):
        self.field = field
        self.sign = sign
        self.parts = parts
        self.amount = amount

    def combined(self, present):
        if self.sign > 0:
            return sorted(set(present) | set(self.parts))
        return [part for part in present if part not in self.parts]

    def resolved(self, project, issue):
        change = Assignment(self.field)
        if self.field == "labels":
            change.names = self.combined(issue.labels)
        elif self.field == "needs":
            change.numbers = self.combined(issue.needs)
        elif self.field == "priority":
            change.text = str(min(5, max(1, issue.priority + self.sign * self.amount)))
        else:
            if issue.due == "":
                raise refused("#" + str(issue.number) + " has no due date")
            change.text = values.shifted_date(issue.due, self.sign * self.amount)
        return change


class OwnAssignment:
    """NAME=VALUE for a field that only the project can know."""

    def __init__(self, field, value):
        self.field = field
        self.value = value

    def resolved(self, project, issue):
        field = project.field(self.field)
        if field is None:
            raise refused("unknown field " + self.field)
        change = Assignment(self.field)
        if self.value != "":
            change.text = field.tidied(self.value)
            if change.text is None:
                raise refused(self.field + " cannot be " + self.value)
        return change
