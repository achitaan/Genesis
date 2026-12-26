"""Turning a list of changes into lines of SQL."""

from itertools import groupby

from changes.model import (
    AddColumn, AddIndex, AddTable, AlterColumn, DropColumn, DropIndex, DropTable, RenameColumn,
    RenameTable,
)


def sql_lines(changes, dialect):
    added_indexes = {change.index for change in changes if isinstance(change, AddIndex)}
    lines = []
    for (kind, _), group in groupby(changes, key=_group):
        group = list(group)
        if kind is AlterColumn:
            table = group[0].table
            kept_indexes = [index for index in table.indexes if index not in added_indexes]
            lines += dialect.alter_columns(table, group, kept_indexes)
        else:
            for change in group:
                lines += _WRITERS[kind](change, dialect)
    return lines


def _group(change):
    """The alterations of one table follow each other and are written together."""
    return type(change), change.table.name if isinstance(change, AlterColumn) else None


def _rename_column(change, dialect):
    old, new = dialect.quoted(change.old_name), dialect.quoted(change.new_name)
    return [f"{_alter_table(change, dialect)} RENAME COLUMN {old} TO {new};"]


def _drop_column(change, dialect):
    return [f"{_alter_table(change, dialect)} DROP COLUMN {dialect.quoted(change.column.name)};"]


def _add_column(change, dialect):
    column = change.column
    lines = [f"{_alter_table(change, dialect)} ADD COLUMN {dialect.definition(column)};"]
    if not column.null and column.default is None:
        lines.insert(0, f"-- {change.name} needs a value in every row")
    return lines


def _alter_table(change, dialect):
    return f"ALTER TABLE {dialect.quoted(change.table.name)}"


_WRITERS = {
    DropIndex: lambda change, dialect: [dialect.drop_index(change.index)],
    RenameTable: lambda change, dialect: [dialect.rename_table(change.old_name, change.new_name)],
    AddTable: lambda change, dialect: dialect.create_table(change.table),
    RenameColumn: _rename_column,
    DropColumn: _drop_column,
    AddColumn: _add_column,
    AddIndex: lambda change, dialect: [dialect.create_index(change.index)],
    DropTable: lambda change, dialect: [dialect.drop_table(change.table.name)],
}
