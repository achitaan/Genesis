"""What the fields of a query mean and which operators they allow."""

import operator

from values import NONE, parse_date, parse_number, parse_status

ORDER = {
    "=": operator.eq,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}
EQUAL = {"=": operator.eq}
TEXT = {"=": operator.eq, "~": lambda text, part: part.lower() in text.lower()}


def _parse_yes_no(text):
    if text not in ("yes", "no"):
        raise ValueError(f"not yes or no: {text!r}")
    return text


def _blocked(tracker, issue):
    return ["yes" if tracker.open_needs(issue) else "no"]


# For each field: its operators except `!=`, how to read a value, and which
# values an issue has. A comparison is true if it is true for one of these.
FIELDS = {
    "id": (ORDER, parse_number, lambda tracker, issue: [issue.id]),
    "title": (TEXT, str, lambda tracker, issue: [issue.title]),
    "status": (EQUAL, parse_status, lambda tracker, issue: [issue.status]),
    "priority": (ORDER, parse_number, lambda tracker, issue: [issue.priority]),
    "owner": (TEXT, str, lambda tracker, issue: [issue.owner or NONE]),
    "label": (TEXT, str, lambda tracker, issue: issue.labels or [NONE]),
    "needs": (EQUAL, parse_number, lambda tracker, issue: issue.needs),
    "created": (ORDER, parse_date, lambda tracker, issue: [issue.created]),
    "updated": (ORDER, parse_date, lambda tracker, issue: [issue.updated]),
    "blocked": (EQUAL, _parse_yes_no, _blocked),
}


def make_comparison(field, sign, text):
    """Returns the condition `field sign text`; raises ValueError."""
    if field not in FIELDS:
        raise ValueError(f"unknown field {field}")
    operators, parse, values_of = FIELDS[field]
    negated = sign == "!="
    compare = operators.get("=" if negated else sign)
    if compare is None:
        raise ValueError(f"{field} does not allow {sign}")
    wanted = parse(text)

    def condition(tracker, issue):
        found = any(compare(value, wanted) for value in values_of(tracker, issue))
        return found != negated

    return condition
