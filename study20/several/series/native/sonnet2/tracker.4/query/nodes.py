"""The tree of a query and its evaluation."""
from model.issue import Issue

AND = "and"
OR = "or"
NOT = "not"
TEST = "test"


class Condition:
    """One node; a TEST compares `field` with `value` by `operator`."""

    def __init__(self, kind: str, field: str, operator: str, value: str,
                 parts: list["Condition"]):
        self.kind = kind
        self.field = field
        self.operator = operator
        self.value = value
        self.parts = parts


def is_blocked(issue: Issue, issues: list[Issue]) -> bool:
    for number in issue.needs:
        if 1 <= number <= len(issues) and not issues[number - 1].closed():
            return True
    return False


def texts_of(field: str, issue: Issue) -> list[str]:
    """The texts that `=` and `~` look at."""
    if field == "title":
        return [issue.title]
    if field == "owner":
        return [issue.owner if issue.owner != "" else "none"]
    if field == "label":
        return issue.labels if len(issue.labels) > 0 else ["none"]
    if field == "status":
        return [issue.status]
    if field == "created":
        return [issue.created()]
    if field == "due":
        return [issue.due if issue.due != "" else "none"]
    return [issue.updated()]


def date_of(field: str, issue: Issue) -> str:
    """The date that `<` and the like compare; empty if there is none."""
    if field == "created":
        return issue.created()
    if field == "updated":
        return issue.updated()
    return issue.due


def ordered(operator: str, order: int) -> bool:
    if operator == "<":
        return order < 0
    if operator == "<=":
        return order <= 0
    if operator == ">":
        return order > 0
    return order >= 0


def equals(condition: Condition, issue: Issue, issues: list[Issue]) -> bool:
    field = condition.field
    value = condition.value
    if field == "id":
        return issue.number == int(value)
    if field == "priority":
        return issue.priority == int(value)
    if field == "needs":
        return int(value) in issue.needs
    if field == "blocked":
        return is_blocked(issue, issues) == (value == "yes")
    return value in texts_of(field, issue)


def test(condition: Condition, issue: Issue, issues: list[Issue]) -> bool:
    operator = condition.operator
    field = condition.field
    if operator == "=":
        return equals(condition, issue, issues)
    if operator == "!=":
        return not equals(condition, issue, issues)
    if operator == "~":
        wanted = condition.value.lower()
        for text in texts_of(field, issue):
            if wanted in text.lower():
                return True
        return False
    if field == "id" or field == "priority":
        actual = issue.number if field == "id" else issue.priority
        return ordered(operator, actual - int(condition.value))
    day = date_of(field, issue)
    if day == "":
        return False
    order = 0
    if day < condition.value:
        order = -1
    elif day > condition.value:
        order = 1
    return ordered(operator, order)


def matches(condition: Condition, issue: Issue, issues: list[Issue]) -> bool:
    if condition.kind == TEST:
        return test(condition, issue, issues)
    if condition.kind == NOT:
        return not matches(condition.parts[0], issue, issues)
    wanted = condition.kind == OR
    for part in condition.parts:
        if matches(part, issue, issues) == wanted:
            return wanted
    return not wanted
