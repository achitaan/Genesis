"""One comparison: a field, an operator and a value."""
import operator

from .. import values
from ..errors import UsageError
from ..model import is_blocked

_ORDER = {"<": operator.lt, "<=": operator.le,
          ">": operator.gt, ">=": operator.ge}


def _yes_no(value):
    if value not in ("yes", "no"):
        raise values.Invalid("yes or no")
    return value


def _anything(value):
    return value


# field: (value parser, operators besides = and !=, the issue's values)
FIELDS = {
    "id": (values.number, "order", lambda i, all_: [i.id]),
    "priority": (values.number, "order", lambda i, all_: [i.priority]),
    "needs": (values.number, "", lambda i, all_: i.needs),
    "title": (_anything, "contains", lambda i, all_: [i.title]),
    "owner": (_anything, "contains", lambda i, all_: [i.owner or "none"]),
    "label": (_anything, "contains", lambda i, all_: i.labels or ["none"]),
    "status": (values.status, "", lambda i, all_: [i.status]),
    "created": (values.date, "order", lambda i, all_: [i.created]),
    "updated": (values.date, "order", lambda i, all_: [i.updated]),
    "blocked": (_yes_no, "",
                lambda i, all_: ["yes" if is_blocked(i, all_) else "no"]),
}


def comparison(field, op, value):
    """A function of (issue, issues) telling whether the issue matches."""
    if field not in FIELDS:
        raise UsageError("unknown field " + field)
    parse, more, get = FIELDS[field]
    try:
        wanted = parse(value)
    except values.Invalid as error:
        raise UsageError(str(error))
    if op == "=":
        return lambda i, all_: wanted in get(i, all_)
    if op == "!=":
        return lambda i, all_: wanted not in get(i, all_)
    if op == "~" and more == "contains":
        part = wanted.lower()
        return lambda i, all_: any(part in v.lower() for v in get(i, all_))
    if op in _ORDER and more == "order":
        compare = _ORDER[op]
        return lambda i, all_: compare(get(i, all_)[0], wanted)
    raise UsageError("%s does not work with %s" % (op, field))
