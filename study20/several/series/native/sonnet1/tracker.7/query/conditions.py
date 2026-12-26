"""The conditions a query is made of; each can be asked about an issue."""

from dates import is_date
from errors import Refused, UsageError
from fields import TEXT, OwnField, is_field_name
from forms import NONE, is_id, is_name
from model import Issue, Project
from worktime import NO_TIME, parse_time

ORDER_OPERATORS = ["<", "<=", ">", ">="]
NUMBER_FIELDS = ["id", "priority", "needs"]
DATE_FIELDS = ["created", "updated"]
TEXT_FIELDS = ["title", "owner", "label"]
ORDERED_FIELDS = ["id", "priority", "created", "updated", "due", "worked"]
FIELDS = NUMBER_FIELDS + DATE_FIELDS + TEXT_FIELDS + ["status", "blocked", "due", "worked"]


class Condition:
    def check(self, project: Project) -> None:
        """Raises Refused if the project's own fields do not allow the condition."""

    def holds(self, issue: Issue, project: Project) -> bool:
        raise NotImplementedError


class Everything(Condition):
    """What a missing query stands for."""

    def holds(self, issue: Issue, project: Project) -> bool:
        return True


class Not(Condition):
    def __init__(self, inner: Condition) -> None:
        self.inner = inner

    def check(self, project: Project) -> None:
        self.inner.check(project)

    def holds(self, issue: Issue, project: Project) -> bool:
        return not self.inner.holds(issue, project)


class AllOf(Condition):
    def __init__(self, parts: list[Condition]) -> None:
        self.parts = parts

    def check(self, project: Project) -> None:
        for part in self.parts:
            part.check(project)

    def holds(self, issue: Issue, project: Project) -> bool:
        return all(part.holds(issue, project) for part in self.parts)


class AnyOf(Condition):
    def __init__(self, parts: list[Condition]) -> None:
        self.parts = parts

    def check(self, project: Project) -> None:
        for part in self.parts:
            part.check(project)

    def holds(self, issue: Issue, project: Project) -> bool:
        return any(part.holds(issue, project) for part in self.parts)


def _is_ordered(operator: str, order: int) -> bool:
    """Whether an order (negative, 0 or positive) fits the operator."""
    if operator == "<":
        return order < 0
    if operator == "<=":
        return order <= 0
    if operator == ">":
        return order > 0
    return order >= 0


def _order(left: str, right: str) -> int:
    return int(left > right) - int(left < right)


class Comparison(Condition):
    """FIELD OP VALUE; raises UsageError if the three do not fit together."""

    def __init__(self, field: str, operator: str, value: str) -> None:
        self.field = field
        self.operator = operator
        self.value = value
        self.number = 0  # the value of a field with numbers
        self._check()
        if field in NUMBER_FIELDS:
            self.number = int(value)
        elif field == "worked":
            self.number = parse_time(value)  # 0 for `0m`

    def _check(self) -> None:
        if self.field not in FIELDS:
            raise UsageError(f"unknown field {self.field!r}")
        if self.operator == "~" and self.field not in TEXT_FIELDS:
            raise UsageError(f"~ does not go with {self.field}")
        if self.operator in ORDER_OPERATORS and self.field not in ORDERED_FIELDS:
            raise UsageError(f"{self.operator} does not go with {self.field}")
        if not self._is_value_allowed():
            raise UsageError(f"{self.value!r} does not go with {self.field}")

    def check(self, project: Project) -> None:
        if self.field == "status" and self.value not in project.statuses():
            raise Refused(f"unknown status {self.value}")

    def _is_value_allowed(self) -> bool:
        if self.field in NUMBER_FIELDS:
            return is_id(self.value)
        if self.field in DATE_FIELDS:
            return is_date(self.value)
        if self.field == "due":
            if self.value == NONE:
                return self.operator not in ORDER_OPERATORS
            return is_date(self.value)
        if self.field == "worked":
            return self.value == NO_TIME or parse_time(self.value) > 0
        if self.field == "status":
            return is_name(self.value)
        if self.field == "blocked":
            return self.value in ("yes", "no")
        return True

    def holds(self, issue: Issue, project: Project) -> bool:
        if self.operator in ORDER_OPERATORS:
            if self.field == "due" and not issue.due:
                return False
            return _is_ordered(self.operator, self._issue_order(issue))
        if self.operator == "~":
            wanted = self.value.lower()
            return any(wanted in text.lower() for text in self._texts(issue))
        return self._equals(issue, project) == (self.operator == "=")

    def _issue_order(self, issue: Issue) -> int:
        """How the field of the issue stands to the value."""
        if self.field == "id":
            return issue.number - self.number
        if self.field == "priority":
            return issue.priority - self.number
        if self.field == "worked":
            return issue.minutes() - self.number
        if self.field == "created":
            return _order(issue.created(), self.value)
        if self.field == "due":
            return _order(issue.due, self.value)
        return _order(issue.updated(), self.value)

    def _equals(self, issue: Issue, project: Project) -> bool:
        if self.field == "due":
            return (issue.due or NONE) == self.value
        if self.field in ORDERED_FIELDS:
            return self._issue_order(issue) == 0
        if self.field == "needs":
            return self.number in issue.needs
        if self.field == "blocked":
            is_blocked = len(project.open_needs(issue)) > 0
            return is_blocked == (self.value == "yes")
        return self.value in self._texts(issue)

    def _texts(self, issue: Issue) -> list[str]:
        """The texts of the field, one of which has to fit."""
        if self.field == "title":
            return [issue.title]
        if self.field == "status":
            return [issue.status]
        if self.field == "owner":
            return [issue.owner_or_none()]
        return issue.labels_or_none()


class OwnComparison(Condition):
    """A comparison that names an own field, which only the store knows."""

    def __init__(self, field: str, operator: str, value: str) -> None:
        self.field = field
        self.operator = operator
        self.value = value

    def check(self, project: Project) -> None:
        if not project.has_field(self.field):
            raise Refused(f"unknown field {self.field}")
        if not self._fits(project.field(self.field)):
            raise Refused(f"{self.field} cannot be compared with {self.operator} {self.value}")

    def _fits(self, field: OwnField) -> bool:
        if field.kind == TEXT:
            return self.operator not in ORDER_OPERATORS
        if self.operator == "~":
            return False
        if self.value == NONE:
            return self.operator not in ORDER_OPERATORS
        return self.value != "" and field.tidied(self.value) == self.value

    def holds(self, issue: Issue, project: Project) -> bool:
        text = issue.values.get(self.field, "")
        if self.operator in ORDER_OPERATORS:
            if not text:
                return False
            field = project.field(self.field)
            rank = field.rank(text)
            wanted = field.rank(self.value)
            order = int(rank > wanted) - int(rank < wanted)
            return _is_ordered(self.operator, order)
        shown = text or NONE
        if self.operator == "~":
            return self.value.lower() in shown.lower()
        return (shown == self.value) == (self.operator == "=")


def comparison(field: str, operator: str, value: str) -> Condition:
    """The condition `FIELD OP VALUE`; raises UsageError if it is surely wrong."""
    if field not in FIELDS and is_field_name(field):
        return OwnComparison(field, operator, value)
    return Comparison(field, operator, value)
