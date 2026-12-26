"""The conditions of which a query is made."""

from project.issue import Issue, or_none
from project.store import Store
from project.values import NOBODY


class Condition:
    """What issues have to fulfil; here every issue does."""

    def matches(self, issue: Issue, store: Store) -> bool:
        return True


class Comparison(Condition):
    def __init__(self, field: str, operator: str, value: str) -> None:
        self.field = field
        self.operator = operator
        self.value = value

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
            return False  # there is nothing to compare
        # Numbers have at most four digits; zeros in front of them make the
        # order of the texts that of the numbers. Dates are longer already.
        actual = values[0].zfill(4)
        limit = self.value.zfill(4)
        if self.operator == "<":
            return actual < limit
        if self.operator == "<=":
            return actual <= limit
        if self.operator == ">":
            return actual > limit
        return actual >= limit


class Negation(Condition):
    def __init__(self, inner: Condition) -> None:
        self.inner = inner

    def matches(self, issue: Issue, store: Store) -> bool:
        return not self.inner.matches(issue, store)


class Both(Condition):
    def __init__(self, left: Condition, right: Condition) -> None:
        self.left = left
        self.right = right

    def matches(self, issue: Issue, store: Store) -> bool:
        return self.left.matches(issue, store) and self.right.matches(issue, store)


class Either(Condition):
    def __init__(self, left: Condition, right: Condition) -> None:
        self.left = left
        self.right = right

    def matches(self, issue: Issue, store: Store) -> bool:
        return self.left.matches(issue, store) or self.right.matches(issue, store)


def field_values(field: str, issue: Issue, store: Store) -> list[str]:
    """What an issue has in a field; several values for labels and needs."""
    if field == "id":
        return [str(issue.number)]
    if field == "label":
        return issue.labels if issue.labels else [NOBODY]
    if field == "owner":
        return [or_none(issue.owner)]
    if field == "due":
        return [or_none(issue.due)]
    if field == "needs":
        return [str(number) for number in issue.needs]
    if field == "created":
        return [issue.created()]
    if field == "updated":
        return [issue.updated()]
    if field == "blocked":
        return ["yes" if store.open_needs(issue) else "no"]
    return [issue.field(field)]
