"""The conditions of which a query is made."""

from errors import Refusal
from project.files import Project
from project.issue import Issue, or_none
from project.ownfields import TEXT
from project.rules import require_own_field, require_status
from project.store import Store
from project.values import NOBODY

NUMBER_WIDTH = 12  # more digits than any number has
ORDER_OPERATORS = ["<", "<=", ">", ">="]


class Condition:
    """What issues have to fulfil; here every issue does."""

    def check(self, project: Project) -> None:
        """Refuses what does not fit the project."""

    def matches(self, issue: Issue, store: Store) -> bool:
        return True


class Comparison(Condition):
    def __init__(self, field: str, operator: str, value: str) -> None:
        self.field = field
        self.operator = operator
        self.value = value

    def check(self, project: Project) -> None:
        if self.field == "status":
            require_status(project, self.value)

    def matches(self, issue: Issue, store: Store) -> bool:
        values = field_values(self.field, issue, store)
        if self.operator in ORDER_OPERATORS:
            if values[0] == NOBODY:
                return False  # there is nothing to compare
            # Zeros in front of numbers make the order of the texts that of the
            # numbers; dates all have the same length anyway.
            actual = values[0].zfill(NUMBER_WIDTH)
            return is_in_order(actual, self.operator, self.value.zfill(NUMBER_WIDTH))
        return is_among(self.value, self.operator, values)


class OwnFieldComparison(Condition):
    """A comparison with a field that only the project can define."""

    def __init__(self, name: str, operator: str, value: str) -> None:
        self.name = name
        self.operator = operator
        self.value = value

    def check(self, project: Project) -> None:
        kind = require_own_field(project, self.name).kind
        ordered = self.operator in ORDER_OPERATORS
        if kind.name == TEXT:
            fits = not ordered
        elif self.value == NOBODY:
            fits = self.operator == "=" or self.operator == "!="
        else:
            fits = self.operator != "~" and kind.accepts(self.value)
        if not fits:
            comparison = f"{self.operator} {self.value}"
            raise Refusal(f"{self.name} cannot be compared with {comparison}")

    def matches(self, issue: Issue, store: Store) -> bool:
        if self.operator not in ORDER_OPERATORS:
            return is_among(self.value, self.operator, field_values(self.name, issue, store))
        actual = issue.field(self.name)
        if actual == "":
            return False
        kind = require_own_field(store.project, self.name).kind
        return is_in_order(kind.order_text(actual), self.operator, kind.order_text(self.value))


def is_among(wanted: str, operator: str, values: list[str]) -> bool:
    """Compares the values of a field by one of = != and ~."""
    if operator == "=":
        return wanted in values
    if operator == "!=":
        return wanted not in values
    return any(wanted.lower() in value.lower() for value in values)


def is_in_order(actual: str, operator: str, limit: str) -> bool:
    """Compares texts by one of ORDER_OPERATORS."""
    if operator == "<":
        return actual < limit
    if operator == "<=":
        return actual <= limit
    if operator == ">":
        return actual > limit
    return actual >= limit


class Negation(Condition):
    def __init__(self, inner: Condition) -> None:
        self.inner = inner

    def check(self, project: Project) -> None:
        self.inner.check(project)

    def matches(self, issue: Issue, store: Store) -> bool:
        return not self.inner.matches(issue, store)


class Both(Condition):
    def __init__(self, left: Condition, right: Condition) -> None:
        self.left = left
        self.right = right

    def check(self, project: Project) -> None:
        self.left.check(project)
        self.right.check(project)

    def matches(self, issue: Issue, store: Store) -> bool:
        return self.left.matches(issue, store) and self.right.matches(issue, store)


class Either(Condition):
    def __init__(self, left: Condition, right: Condition) -> None:
        self.left = left
        self.right = right

    def check(self, project: Project) -> None:
        self.left.check(project)
        self.right.check(project)

    def matches(self, issue: Issue, store: Store) -> bool:
        return self.left.matches(issue, store) or self.right.matches(issue, store)


def field_values(field: str, issue: Issue, store: Store) -> list[str]:
    """What an issue has in a field; several values for labels and needs."""
    if field == "id":
        return [str(issue.number)]
    if field == "label":
        return issue.labels if issue.labels else [NOBODY]
    if field == "needs":
        return [str(number) for number in issue.needs]
    if field == "created":
        return [issue.created()]
    if field == "updated":
        return [issue.updated()]
    if field == "worked":
        return [str(issue.worked())]
    if field == "blocked":
        return ["yes" if store.open_needs(issue) else "no"]
    return [or_none(issue.field(field))]
