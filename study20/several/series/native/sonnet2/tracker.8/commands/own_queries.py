"""What only the store can tell about queries, sort keys and groupings."""
from request import Request
from commands.rules import Refused
from model.own_fields import OwnField, fits
from model.store import Store
from query.nodes import TEST, Condition
from query.order import KEYS

BUILT_IN_GROUPS = ["status", "priority", "owner", "label"]


def own_field(store: Store, name: str) -> OwnField:
    position = store.project.find_field(name)
    if position < 0:
        raise Refused("unknown field " + name)
    return store.project.fields[position]


def can_compare(own: OwnField, operator: str, value: str) -> bool:
    if own.kind == "text":
        return operator in ["=", "!=", "~"]
    if operator == "~":
        return False
    if value == "none":
        return operator == "=" or operator == "!="
    return fits(own, value)


def check_condition(store: Store, condition: Condition) -> None:
    """The comparisons of statuses and own fields, from left to right."""
    if condition.kind == TEST and condition.field == "status":
        if condition.value not in store.project.statuses():
            raise Refused("unknown status " + condition.value)
    if condition.kind == TEST and condition.own:
        own = own_field(store, condition.field)
        if not can_compare(own, condition.operator, condition.value):
            raise Refused(condition.field + " cannot be compared with "
                          + condition.operator + " " + condition.value)
    for part in condition.parts:
        check_condition(store, part)


def check_request(store: Store, request: Request) -> None:
    check_condition(store, request.query)
    for key in request.sort:
        if key.name not in KEYS:
            own_field(store, key.name)
    if request.command == "board" and request.group not in BUILT_IN_GROUPS:
        if own_field(store, request.group).kind != "words":
            raise Refused("cannot group by " + request.group)
