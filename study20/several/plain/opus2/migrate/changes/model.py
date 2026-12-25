"""The kinds of changes.

Each has the four parts that reports show: action, what, name and detail.
"""

from dataclasses import dataclass
from typing import ClassVar

from schema.model import Column, Index, Table


@dataclass
class Change:
    action: ClassVar[str]
    what: ClassVar[str]

    @property
    def name(self):
        raise NotImplementedError

    @property
    def detail(self):
        return ""


@dataclass
class _IndexChange(Change):
    what = "index"
    index: Index

    @property
    def name(self):
        return self.index.name


class AddIndex(_IndexChange):
    action = "add"


class DropIndex(_IndexChange):
    action = "drop"


@dataclass
class _TableChange(Change):
    what = "table"
    table: Table

    @property
    def name(self):
        return self.table.name


class AddTable(_TableChange):
    action = "add"


class DropTable(_TableChange):
    action = "drop"


@dataclass
class RenameTable(Change):
    action = "rename"
    what = "table"
    old_name: str
    new_name: str

    @property
    def name(self):
        return self.old_name

    @property
    def detail(self):
        return self.new_name


@dataclass
class _ColumnChange(Change):
    what = "column"
    table: Table  # in its new form
    column: Column

    @property
    def name(self):
        return f"{self.table.name}.{self.column.name}"


class AddColumn(_ColumnChange):
    action = "add"


class DropColumn(_ColumnChange):
    action = "drop"


@dataclass
class RenameColumn(Change):
    action = "rename"
    what = "column"
    table: Table  # in its new form
    old_name: str
    new_name: str

    @property
    def name(self):
        return f"{self.table.name}.{self.old_name}"

    @property
    def detail(self):
        return self.new_name


@dataclass
class AlterColumn(_ColumnChange):
    action = "alter"
    old_column: Column

    @property
    def type_differs(self):
        return self.old_column.type != self.column.type

    @property
    def null_differs(self):
        return self.old_column.null != self.column.null

    @property
    def default_differs(self):
        return self.old_column.default != self.column.default

    @property
    def is_needed(self):
        return self.type_differs or self.null_differs or self.default_differs

    @property
    def detail(self):
        old, new = self.old_column, self.column
        parts = []
        if self.type_differs:
            parts.append(f"type {old.type} -> {new.type}")
        if self.null_differs:
            parts.append("not null -> null" if new.null else "null -> not null")
        if self.default_differs:
            parts.append(f"default {_shown_default(old)} -> {_shown_default(new)}")
        return "; ".join(parts)


def _shown_default(column):
    return "none" if column.default is None else column.default
