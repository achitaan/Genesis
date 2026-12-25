"""Finding the issues of a project that a query selects."""
from trackerlib.errors import refused
from trackerlib.query import FIELDS
from trackerlib.worktime import parse_time
from trackerlib.worktime import time_text

# The operators of the own fields, by kind.
TEXT_OPERATORS = ["=", "!=", "~"]
VALUE_OPERATORS = ["=", "!=", "<", "<=", ">", ">="]


def check_own_comparison(project, node):
    """Refuse the comparison of an own field that the project does not allow."""
    field = project.own_field(node.field)
    if field.kind == "text":
        allowed = node.operator in TEXT_OPERATORS
    elif node.value == "none":
        allowed = node.operator == "=" or node.operator == "!="
    else:
        allowed = node.operator in VALUE_OPERATORS and field.accept(node.value) != ""
    if not allowed:
        raise refused(node.field + " cannot be compared with " + node.operator + " " + node.value)


def check_query(project, node):
    """Check, from left to right, what only the project tells: own fields and statuses."""
    if node.kind == "compare":
        if node.field not in FIELDS:
            check_own_comparison(project, node)
        elif node.field == "status":
            project.check_status_name(node.value)
        return
    for child in node.children:
        check_query(project, child)


def order_holds(left, operator, right):
    """An ordering operator applied to two numbers."""
    if operator == "<":
        return left < right
    if operator == "<=":
        return left <= right
    if operator == ">":
        return left > right
    return left >= right


def texts_of(project, issue, field):
    """The texts that = and ~ look at."""
    if field == "title":
        return [issue.title]
    if field == "status":
        return [issue.status]
    if field == "owner":
        return [issue.owner if issue.owner != "" else "none"]
    if field == "due":
        return [issue.due if issue.due != "" else "none"]
    if field == "label":
        return issue.labels if len(issue.labels) > 0 else ["none"]
    if field == "needs":
        return [str(number) for number in issue.needs]
    if field == "id":
        return [str(issue.number)]
    if field == "priority":
        return [str(issue.priority)]
    if field == "created":
        return [issue.created()]
    if field == "updated":
        return [issue.updated()]
    if field == "worked":
        return [time_text(issue.worked())]
    if field == "blocked":
        return ["yes" if project.is_blocked(issue) else "no"]
    text = issue.field_text(field)
    return [text if text != "" else "none"]


def own_order_holds(field, text, operator, value):
    """An ordering operator applied to the value of an own field."""
    return text != "" and order_holds_text(field.sort_text(text), operator, field.sort_text(value))


def compare_holds(node, project, issue):
    field = node.field
    operator = node.operator
    value = node.value
    if operator == "=":
        return value in texts_of(project, issue, field)
    if operator == "!=":
        return value not in texts_of(project, issue, field)
    if operator == "~":
        wanted = value.lower()
        for text in texts_of(project, issue, field):
            if wanted in text.lower():
                return True
        return False
    if field == "id":
        return order_holds(issue.number, operator, int(value))
    if field == "priority":
        return order_holds(issue.priority, operator, int(value))
    if field == "worked":
        return order_holds(issue.worked(), operator, parse_time(value))
    if field == "due":
        return issue.due != "" and order_holds_text(issue.due, operator, value)
    if field == "created":
        return order_holds_text(issue.created(), operator, value)
    if field == "updated":
        return order_holds_text(issue.updated(), operator, value)
    return own_order_holds(project.own_field(field), issue.field_text(field), operator, value)


def order_holds_text(left, operator, right):
    if operator == "<":
        return left < right
    if operator == "<=":
        return left <= right
    if operator == ">":
        return left > right
    return left >= right


def matches(node, project, issue):
    if node.kind == "compare":
        return compare_holds(node, project, issue)
    if node.kind == "not":
        return not matches(node.children[0], project, issue)
    for child in node.children:
        found = matches(child, project, issue)
        if node.kind == "or" and found:
            return True
        if node.kind == "and" and not found:
            return False
    return node.kind == "and"


def find(project, query, with_archived):
    """The issues that the query (or None) selects, by number."""
    if query is not None:
        check_query(project, query)
    found = []
    for issue in project.issues:
        if issue.archived and not with_archived:
            continue
        if query is None or matches(query, project, issue):
            found.append(issue)
    return found
