"""The DEFINITION of a column and CREATE TABLE."""

from schema.model import Column, Table
from schema.words import enum_words
from sql.dialects import check_condition, quote, quote_list, sql_type, sql_value


def plain_definition(column: Column, as_key: bool, dialect: str) -> str:
    """The definition without what the column refers to and without its note."""
    text = quote(column.name, dialect) + " " + sql_type(column.type, dialect)
    if as_key:
        text += " PRIMARY KEY"
    elif not column.null:
        text += " NOT NULL"
    if column.default != "":
        text += " DEFAULT " + sql_value(column.default, dialect)
    return text


def references(column: Column, dialect: str) -> str:
    reference = column.reference
    if reference is None:
        return ""
    target = quote(reference.column, dialect)
    return f" REFERENCES {quote(reference.table, dialect)} ({target})"


def column_check(column: Column, dialect: str) -> str:
    """mysql has a type for an enum; the others check the words."""
    if dialect == "mysql" or not enum_words(column.type):
        return ""
    return " " + check_condition(column.name, column.type, dialect)


def column_comment(column: Column, dialect: str) -> str:
    """Only mysql keeps the note of a column in its definition."""
    if dialect == "mysql" and column.note != "":
        return " COMMENT " + column.note
    return ""


def definition(column: Column, as_key: bool, dialect: str) -> str:
    return (plain_definition(column, as_key, dialect) + references(column, dialect)
            + column_check(column, dialect) + column_comment(column, dialect))


def create_table(table: Table, name: str, dialect: str) -> list[str]:
    """The lines of CREATE TABLE for a table under the given name."""
    parts = [definition(column, column.key, dialect) for column in table.columns]
    for key_line in table.key_lines:
        parts.append("PRIMARY KEY " + quote_list(key_line.columns, dialect))
    lines = [f"CREATE TABLE {quote(name, dialect)} ("]
    last = len(parts) - 1
    for number, part in enumerate(parts):
        comma = "," if number < last else ""
        lines.append("  " + part + comma)
    end = ");"
    if dialect == "mysql" and table.note != "":
        end = f") COMMENT {table.note};"
    lines.append(end)
    return lines
