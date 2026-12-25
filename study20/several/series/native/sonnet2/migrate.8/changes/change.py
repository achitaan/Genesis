"""A single change of a schema."""

from schema.model import Column, Index, Table


class Change:
    """One change; the text form shows action, what, name and detail.

    The other parts are for the SQL: the table (for a dropped index or table
    the old one, else the new one), the column concerned, for an alter the
    column before and whether its reference and note change, for an alter and a new
    key the table's indexes that stay, the columns of a key, and the index.
    """

    def __init__(self, action: str, what: str, name: str, detail: str, table: Table) -> None:
        self.action = action
        self.what = what
        self.name = name
        self.detail = detail
        self.table = table
        self.column: Column | None = None
        self.before: Column | None = None
        self.index: Index | None = None
        self.kept_indexes: list[Index] = []
        self.new_reference = False
        self.new_note = False
        self.in_old_key = False
        self.key_columns: list[str] = []
