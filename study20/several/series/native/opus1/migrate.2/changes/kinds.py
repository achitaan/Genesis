"""The kinds of changes that lead from one schema to another."""

from schema.model import Column, Index, Table

NO_DEFAULT = "none"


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


class DropColumn(Change):
    def __init__(self, table_name: str, column_name: str) -> None:
        super().__init__("drop", "column", f"{table_name}.{column_name}", "")
        self.table_name = table_name
        self.column_name = column_name


class AddColumn(Change):
    def __init__(self, table_name: str, column: Column) -> None:
        super().__init__("add", "column", f"{table_name}.{column.name}", "")
        self.table_name = table_name
        self.column = column


class AlterColumn(Change):
    """`table` and `new` are in the form after the change."""

    def __init__(self, table: Table, old: Column, new: Column, kept_indexes: list[Index]) -> None:
        detail = "; ".join(column_differences(old, new))
        super().__init__("alter", "column", f"{table.name}.{new.name}", detail)
        self.table = table
        self.old = old
        self.new = new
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


def column_differences(old: Column, new: Column) -> list[str]:
    """What an alter change has to change; empty if nothing differs."""
    result: list[str] = []
    if old.type != new.type:
        result.append(f"type {old.type} -> {new.type}")
    if old.is_null != new.is_null:
        result.append(f"{_null_word(old)} -> {_null_word(new)}")
    if old.default != new.default:
        old_default = old.default or NO_DEFAULT
        new_default = new.default or NO_DEFAULT
        result.append(f"default {old_default} -> {new_default}")
    return result
