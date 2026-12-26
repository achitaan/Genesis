"""The SQL for changes, in several dialects."""

from sql.mysql import MySql
from sql.postgres import Postgres
from sql.sqlite import Sqlite

DIALECTS = {"sqlite": Sqlite(), "postgres": Postgres(), "mysql": MySql()}


def sql_lines(changes, dialect):
    return DIALECTS[dialect].lines(changes)
