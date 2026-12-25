"""One change from a schema to another."""
from schema.model import Column, Table


def values_differ(old: Column, new: Column) -> bool:
    return old.kind != new.kind or old.null != new.null or old.default != new.default


class Change:
    """What the text and json forms say, and what the SQL needs.

    `table` is the table the change is made to (the new form where there is
    one), `column` the column as it is afterwards.
    """

    def __init__(self, action: str, what: str, name: str, detail: str, table: Table):
        self.action = action
        self.what = what
        self.name = name
        self.detail = detail
        self.table = table
        self.column = Column("", "", 0)
        self.previous = Column("", "", 0)
        self.reference_differs = False  # of an altered column
        self.was_key = False  # whether a dropped column was in the key
        self.old_name = ""
        self.index_position = 0


def change_line(change: Change) -> str:
    if change.action == "rename":
        return "~ " + change.what + " " + change.name + " -> " + change.detail
    if change.action == "alter":
        return "* " + change.what + " " + change.name + ": " + change.detail
    sign = "+" if change.action == "add" else "-"
    line = sign + " " + change.what + " " + change.name
    return line + ": " + change.detail if change.what == "key" else line
