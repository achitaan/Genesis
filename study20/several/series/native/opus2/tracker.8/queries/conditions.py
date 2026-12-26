"""The conditions of which a query is made."""

from errors import Refusal
from project.files import Project
from project.issue import Issue, or_none
from project.ownfields import TEXT
from project.store import Store
from project.values import MOST_DIGITS, NOBODY


class Condition:
    """What issues have to fulfil; here every issue does."""

    def check(self, project: Project) -> None:
        """Refuses comparisons that the fields of the project do not allow."""

    def matches(self, issue: Issue, store: Store) -> bool:
        return True


class Comparison(Condition):
    def __init__(self, field: str, operator: str, value: str) -> None:
        self.field = field
        self.operator = operator
        self.value = value

    def check(self, project: Project) -> None:
        if self.field == "status":
            project.require_status(self.value)

    def matches(self, issue: Issue, store: Store) -> bool:
        values = field_values(self.field, issue, store)
        if self.operator == "=":
            return self.value in values
        if self.operator == "!=":
            return self.value not in values
        if self.operator == "~":
            wanted = self.value.lower()
            return any(wanted in value.lower() for value in values)
        if values[0] == NOBODY:
            return False
        # Zeros in front of numbers make the order of the texts that of the
        # numbers. Dates are longer already.
        actual = values[0].zfill(MOST_DIGITS)
        return in_order(actual, self.operator, self.value.zfill(MOST_DIGITS))


class OwnComparison(Condition):
    """A comparison of a field that only the project knows."""

    def __init__(self, field: str, operator: str, value: str) -> None:
        self.field = field
        self.operator = operator
        self.value = value

    def check(self, project: Project) -> None:
        field = project.required_field(self.field)
        if field.kind == TEXT:
            allowed = self.operator in ["=", "!=", "~"]
        elif self.value == NOBODY:
            allowed = self.operator in ["=", "!="]
        else:
            allowed = self.operator != "~" and self.value != "" and field.allows(self.value)
        if not allowed:
            raise Refusal(f"{self.field} cannot be compared with {self.operator} {self.value}")

    def matches(self, issue: Issue, store: Store) -> bool:
        actual = issue.field(self.field)
        if self.operator == "=":
            return or_none(actual) == self.value
        if self.operator == "!=":
            return or_none(actual) != self.value
        if self.operator == "~":
            return self.value.lower() in or_none(actual).lower()
        if actual == "":
            return False
        field = store.project.required_field(self.field)
        return in_order(field.order_text(actual), self.operator, field.order_text(self.value))


def in_order(actual: str, operator: str, limit: str) -> bool:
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
        return [str(issue.minutes())]
    if field == "blocked":
        return ["yes" if store.open_needs(issue) else "no"]
    return [or_none(issue.field(field))]
