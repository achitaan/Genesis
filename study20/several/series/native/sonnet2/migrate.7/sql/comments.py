"""The statements and lines that carry notes."""

from sql.dialects import quote


def comment_on_table(table: str, note: str, dialect: str) -> str:
    """postgres; an empty note takes the comment away."""
    return f"COMMENT ON TABLE {quote(table, dialect)} IS {note or 'NULL'};"


def comment_on_column(table: str, column: str, note: str, dialect: str) -> str:
    """postgres; an empty note takes the comment away."""
    name = quote(table, dialect) + "." + quote(column, dialect)
    return f"COMMENT ON COLUMN {name} IS {note or 'NULL'};"


def changed_table_note(table: str, note: str, dialect: str) -> str:
    """What is written for a kept table with another note."""
    if dialect == "postgres":
        return comment_on_table(table, note, dialect)
    if dialect == "mysql":
        empty = "''"
        return f"ALTER TABLE {quote(table, dialect)} COMMENT {note or empty};"
    return f"-- note of {table}: {note or 'none'}"
