"""The kinds of changes that lead from one schema to another."""

from schema.model import Column, Index, Table

MISSING = "none"  # stands for no default and no reference


class Change:
    """One change, described by the words of its text and JSON forms.

    `name` is the changed thing. `detail` is the new name for a renaming and
    what differs for an altered column.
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


class DropKey(Change):
    """`columns` have their new names if they are kept."""

    def __init__(self, table_name: str, columns: list[str]) -> None:
        super().__init__("drop", "key", table_name, ", ".join(columns))


class DropColumn(Change):
    def __init__(self, table_name: str, column_name: str, was_in_key: bool) -> None:
        super().__init__("drop", "column", f"{table_name}.{column_name}", "")
        self.table_name = table_name
        self.column_name = column_name
        self.was_in_key = was_in_key


class AddColumn(Change):
    def __init__(self, table_name: str, column: Column) -> None:
        super().__init__("add", "column", f"{table_name}.{column.name}", "")
        self.table_name = table_name
        self.column = column


class AlterColumn(Change):
    """`table` and `new` are in the form after the change.

    `old_reference` is what the column referred to, in the names after the change.
    """

    def __init__(
        self, table: Table, old: Column, new: Column, old_reference: str, kept_indexes: list[Index]
    ) -> None:
        detail = "; ".join(column_differences(old, new, old_reference))
        super().__init__("alter", "column", f"{table.name}.{new.name}", detail)
        self.table = table
        self.old = old
        self.new = new
        self.old_reference = old_reference
        self.kept_indexes = kept_indexes  # those of the table that stay


class AddKey(Change):
    """`table` is in the form after the change."""

    def __init__(self, table: Table, kept_indexes: list[Index]) -> None:
        super().__init__("add", "key", table.name, ", ".join(table.key_columns()))
        self.table = table
        self.kept_indexes = kept_indexes  # those of the table that stay


class AddIndex(Change):
    def __init__(self, index: Index) -> None:
        super().__init__("add", "index", index.name(), "")
        self.index = index


class DropTable(Change):
    def __init__(self, table_name: str) -> None:
        super().__init__("drop", "table", table_name, "")


def _null_word(column: Column) -> str:
    return "null" if column.is_null else "not null"


def column_differences(old: Column, new: Column, old_reference: str) -> list[str]:
    """What an alter change has to change; empty if nothing differs."""
    result: list[str] = []
    if old.type != new.type:
        result.append(f"type {old.type} -> {new.type}")
    if old.is_null != new.is_null:
        result.append(f"{_null_word(old)} -> {_null_word(new)}")
    if old.default != new.default:
        result.append(f"default {old.default or MISSING} -> {new.default or MISSING}")
    if old_reference != new.reference():
        result.append(f"reference {old_reference or MISSING} -> {new.reference() or MISSING}")
    return result
