"""The kinds of changes that lead from one schema to another."""

from schema.model import Column, Index, Table

NOTHING = "none"


class Change:
    """One change, described by the words of its text and JSON forms.

    `name` is the changed thing. `detail` is the new name for a renaming,
    what differs for an altered column and the columns for a key.
    """

    def __init__(self, action: str, what: str, name: str, detail: str) -> None:
        self.action = action
        self.what = what
        self.name = name
        self.detail = detail


class DropIndex(Change):
    def __init__(self, index: Index) -> None:
        super().__init__("drop", "index", index.name(), "")
        self.index = index


class RenameTable(Change):
    def __init__(self, old_name: str, new_name: str) -> None:
        super().__init__("rename", "table", old_name, new_name)


class AddTable(Change):
    def __init__(self, table: Table) -> None:
        super().__init__("add", "table", table.name, "")
        self.table = table


class RenameColumn(Change):
    def __init__(self, table_name: str, old_name: str, new_name: str) -> None:
        super().__init__("rename", "column", f"{table_name}.{old_name}", new_name)
        self.table_name = table_name
        self.old_name = old_name


class DropColumn(Change):
    def __init__(self, table_name: str, column_name: str, was_key: bool) -> None:
        super().__init__("drop", "column", f"{table_name}.{column_name}", "")
        self.table_name = table_name
        self.column_name = column_name
        self.was_key = was_key  # alone or with others


class AddColumn(Change):
    def __init__(self, table_name: str, column: Column) -> None:
        super().__init__("add", "column", f"{table_name}.{column.name}", "")
        self.table_name = table_name
        self.column = column

    def needs_value(self) -> bool:
        """Whether rows that exist already have no value for the column."""
        return not self.column.is_null and not self.column.default


class AlterColumn(Change):
    """`table` and `new` are in the form after the change.

    `old` has the form before it, but refers to the new names.
    """

    def __init__(self, table: Table, old: Column, new: Column, kept_indexes: list[Index]) -> None:
        detail = "; ".join(column_differences(old, new))
        super().__init__("alter", "column", f"{table.name}.{new.name}", detail)
        self.table = table
        self.old = old
        self.new = new
        self.kept_indexes = kept_indexes  # those of the table that stay


class AlterTable(Change):
    """Another note; `table` is in the form after the change."""

    def __init__(self, old_note: str, table: Table) -> None:
        super().__init__("alter", "table", table.name, note_difference(old_note, table.note))
        self.table = table


class DropKey(Change):
    def __init__(self, table_name: str, columns: list[str]) -> None:
        super().__init__("drop", "key", table_name, ", ".join(columns))


class AddKey(Change):
    """`table` is in the form after the change.

    `is_new_rule` tells whether rows could be equal in these columns before.
    """

    def __init__(self, table: Table, kept_indexes: list[Index], is_new_rule: bool) -> None:
        super().__init__("add", "key", table.name, ", ".join(table.key()))
        self.table = table
        self.kept_indexes = kept_indexes  # those of the table that stay
        self.is_new_rule = is_new_rule


class AddIndex(Change):
    """`is_new_rule` tells whether old rows may be against a unique index."""

    def __init__(self, index: Index, is_new_rule: bool) -> None:
        super().__init__("add", "index", index.name(), "")
        self.index = index
        self.is_new_rule = is_new_rule


class DropTable(Change):
    def __init__(self, table_name: str) -> None:
        super().__init__("drop", "table", table_name, "")


def _null_word(column: Column) -> str:
    return "null" if column.is_null else "not null"


def note_difference(old: str, new: str) -> str:
    return f"note {old or NOTHING} -> {new or NOTHING}"


def differs_in_definition(old: Column, new: Column) -> bool:
    """Whether type, null or default differ."""
    return old.type != new.type or old.is_null != new.is_null or old.default != new.default


def column_differences(old: Column, new: Column) -> list[str]:
    """What an alter change has to change; empty if nothing differs."""
    result: list[str] = []
    if old.type != new.type:
        result.append(f"type {old.type} -> {new.type}")
    if old.is_null != new.is_null:
        result.append(f"{_null_word(old)} -> {_null_word(new)}")
    if old.default != new.default:
        result.append(f"default {old.default or NOTHING} -> {new.default or NOTHING}")
    if old.reference() != new.reference():
        result.append(f"reference {old.reference() or NOTHING} -> {new.reference() or NOTHING}")
    if old.note != new.note:
        result.append(note_difference(old.note, new.note))
    return result
