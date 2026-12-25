"""What a command line asks for."""
from field_changes import Change
from model.own_fields import OwnField
from query.nodes import Condition
from query.order import SortKey
from query.parser import everything


class Request:
    def __init__(self, command: str):
        self.command = command
        self.store = "issues"
        self.text = ""
        self.time = ""
        self.number = 0
        self.numbers: list[int] = []
        self.changes: list[Change] = []
        self.new_fields: list[OwnField] = []
        self.new_steps: list[str] = []
        self.people: list[str] = []
        self.labels: list[str] = []
        self.by = ""
        self.day = ""
        self.priority = 3
        self.owner = ""
        self.due = ""
        self.person = ""
        self.first_day = ""
        self.last_day = ""
        self.last = 0
        self.format = ""
        self.before = ""
        self.dry_run = False
        self.all = False
        self.group = "status"
        self.query: Condition = everything()
        self.sort: list[SortKey] = []
