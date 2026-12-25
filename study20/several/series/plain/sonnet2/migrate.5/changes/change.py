"""A single change of a schema."""

from schema.model import Column, Index, Table


class Change:
    """One change; the text form shows action, what, name and detail.

    The other parts are for the SQL: the table (for a dropped index or table
    the old one, else the new one), the column concerned, for an alter the
    column before, whether its reference changed and the table's indexes that
    stay, for a dropped column whether it was in the old key, and the index.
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
        self.reference_changed = False
        self.was_in_key = False
