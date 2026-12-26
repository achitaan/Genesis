"""The fields of a query and what their comparisons mean.

A comparison is built once, checking its value, and gives a condition: a function of the
project and an issue.
"""

import operator

from errors import UsageError
from values import NONE, parse_date, parse_number, parse_status

_ORDERINGS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}


def _any_text(text):
    return text


def _yes_or_no(text):
    if text not in ("yes", "no"):
        raise ValueError(f"{text!r} is neither yes nor no")
    return text


def _single(name):
    return lambda project, issue: [getattr(issue, name)]


# For each field how its VALUE is read, which operators it has besides = and !=, and the
# list of values an issue has for it, of which one must fit.
_FIELDS = {
    "id": (parse_number, _ORDERINGS, _single("id")),
    "title": (_any_text, "~", _single("title")),
    "status": (parse_status, (), _single("status")),
    "priority": (parse_number, _ORDERINGS, _single("priority")),
    "owner": (_any_text, "~", lambda project, issue: [issue.owner or NONE]),
    "label": (_any_text, "~", lambda project, issue: issue.labels or [NONE]),
    "needs": (parse_number, (), lambda project, issue: issue.needs),
    "created": (parse_date, _ORDERINGS, _single("created")),
    "updated": (parse_date, _ORDERINGS, _single("updated")),
    "blocked": (_yes_or_no, (), lambda project, issue: ["yes" if project.open_needs(issue) else "no"]),
}


def build_comparison(field, sign, text):
    if field not in _FIELDS:
        raise UsageError(f"unknown field {field} in the query")
    parse, more_operators, values_of = _FIELDS[field]
    if sign not in ("=", "!=") and sign not in more_operators:
        raise UsageError(f"{field} has no operator {sign}")
    try:
        value = parse(text)
    except ValueError as error:
        raise UsageError(f"wrong value for {field}: {error}") from None

    if sign == "!=":
        return lambda project, issue: value not in values_of(project, issue)
    if sign == "=":
        return lambda project, issue: value in values_of(project, issue)
    if sign == "~":
        part = value.lower()
        return lambda project, issue: any(part in own.lower() for own in values_of(project, issue))
    fits = _ORDERINGS[sign]
    return lambda project, issue: any(fits(own, value) for own in values_of(project, issue))
