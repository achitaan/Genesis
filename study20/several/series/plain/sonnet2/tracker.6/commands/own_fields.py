"""The checks of a query, KEYs and grouping that need the project's own fields."""
from commands.checks import Refused
from model.custom import FieldDef
from model.store import Store
from query.nodes import comparisons
from query.order import KEYS
from query.parser import FIELDS as BUILT_IN_FIELDS
from request import GROUPINGS, Request


def existing_field(store: Store, name: str) -> FieldDef:
    definition = store.project.find_field(name)
    if definition is None:
        raise Refused("unknown field " + name)
    return definition


def check_own_fields(store: Store, request: Request) -> None:
    """The query first, then the KEYs or the grouping."""
    for test in comparisons(request.query):
        if test.field in BUILT_IN_FIELDS:
            continue
        definition = existing_field(store, test.field)
        if not definition.comparable(test.operator, test.value):
            raise Refused(test.field + " cannot be compared with "
                          + test.operator + " " + test.value)
        test.definition = definition
    for key in request.sort:
        if key.name not in KEYS:
            existing_field(store, key.name)
    if request.command == "board" and request.group not in GROUPINGS:
        if existing_field(store, request.group).kind != "":
            raise Refused("cannot group by " + request.group)
