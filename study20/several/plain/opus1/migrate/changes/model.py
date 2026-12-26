"""The kinds of changes.

Each has the action, the kind of thing (`what`), its name and the detail that
the reports show; the other fields are what the SQL is made of.
"""

from dataclasses import dataclass

from schema.model import Column, Index, Table


class Change:
    action = what = name = detail = ""


@dataclass
class DropIndex(Change):
    index: Index
    action, what = "drop", "index"

    @property
    def name(self):
        return self.index.name


@dataclass
class AddIndex(Change):
    index: Index
    action, what = "add", "index"

    @property
    def name(self):
        return self.index.name


@dataclass
class RenameTable(Change):
    old: str
    new: str
    action, what = "rename", "table"

    @property
    def name(self):
        return self.old

    @property
    def detail(self):
        return self.new


@dataclass
class AddTable(Change):
    table: Table
    action, what = "add", "table"

    @property
    def name(self):
        return self.table.name


@dataclass
class DropTable(Change):
    table: Table
    action, what = "drop", "table"

    @property
    def name(self):
        return self.table.name


@dataclass
class RenameColumn(Change):
    table: Table  # in all changes of columns this is the new form
    old: str
    new: str
    action, what = "rename", "column"

    @property
    def name(self):
        return f"{self.table.name}.{self.old}"

    @property
    def detail(self):
        return self.new


@dataclass
class DropColumn(Change):
    table: Table
    column: Column
    action, what = "drop", "column"

    @property
    def name(self):
        return f"{self.table.name}.{self.column.name}"


@dataclass
class AddColumn(Change):
    table: Table
    column: Column
    action, what = "add", "column"

    @property
    def name(self):
        return f"{self.table.name}.{self.column.name}"


@dataclass
class AlterColumn(Change):
    table: Table
    old: Column
    new: Column
    kept_indexes: list  # the indexes of the table that stay as they are
    action, what = "alter", "column"

    @property
    def name(self):
        return f"{self.table.name}.{self.new.name}"

    @property
    def type_differs(self):
        return self.old.type != self.new.type

    @property
    def null_differs(self):
        return self.old.null != self.new.null

    @property
    def default_differs(self):
        return self.old.default != self.new.default

    @property
    def differs(self):
        return self.type_differs or self.null_differs or self.default_differs

    @property
    def detail(self):
        parts = []
        if self.type_differs:
            parts.append(f"type {self.old.type} -> {self.new.type}")
        if self.null_differs:
            parts.append(" -> ".join(
                "null" if column.null else "not null" for column in (self.old, self.new)
            ))
        if self.default_differs:
            parts.append("default " + " -> ".join(
                "none" if column.default is None else column.default
                for column in (self.old, self.new)
            ))
        return "; ".join(parts)
