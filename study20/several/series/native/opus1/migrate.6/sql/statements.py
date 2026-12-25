"""Writes the SQL statements of a list of changes."""

from changes.kinds import Change
from sql.dialects import MYSQL, POSTGRES
from sql.mysql import MysqlWriter
from sql.postgres import PostgresWriter
from sql.sqlite import SqliteWriter


def changes_as_sql(changes: list[Change], dialect: str) -> list[str]:
    if dialect == POSTGRES:
        return PostgresWriter().write(changes)
    if dialect == MYSQL:
        return MysqlWriter().write(changes)
    return SqliteWriter().write(changes)
