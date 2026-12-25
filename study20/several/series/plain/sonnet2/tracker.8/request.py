"""What one command line asks for, after it has been checked."""
from model.custom import FieldDef
from query.nodes import Condition
from query.order import SortKey
from query.parser import everything


SET_FIELDS = ["title", "priority", "owner", "labels", "status", "needs", "due"]


GROUPINGS = ["status", "priority", "owner", "label"]
HOUR_GROUPINGS = ["person", "issue", "label", "month"]


class Change:
    """One FIELD=VALUE, FIELD+=VALUE or FIELD-=VALUE of `set`, already checked."""

    def __init__(self, field: str, operator: str, text: str, names: list[str],
                 ids: list[int]):
        self.field = field
        self.operator = operator
        self.text = text
        self.names = names
        self.ids = ids


class Request:
    def __init__(self, command: str):
        self.command = command
        self.store = "issues"
        self.text = ""
        self.number = 0
        self.numbers: list[int] = []
        self.changes: list[Change] = []
        self.people: list[str] = []
        self.labels: list[str] = []
        self.by = ""
        self.day = ""
        self.priority = 3
        self.due = ""
        self.owner = ""
        self.format = ""
        self.group = "status"
        self.time = ""
        self.steps: list[str] = []
        self.before = ""
        self.dry_run = False
        self.include_archived = False
        self.query: Condition = everything()
        self.sort: list[SortKey] = []
        self.person = ""
        self.first_day = ""
        self.last_day = ""
        self.last = 0
        self.definition = FieldDef("", "", [])
