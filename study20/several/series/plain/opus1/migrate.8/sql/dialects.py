"""How the three databases write names, types and values."""

from schema.model import Column
from schema.words import enum_words

SQLITE = "sqlite"
POSTGRES = "postgres"
MYSQL = "mysql"
DIALECTS = [SQLITE, POSTGRES, MYSQL]

# The names of the types; brackets of the schema type take the place of a `*`.
# An enum of mysql has its own form, see type_name.
TYPE_NAMES = {
    SQLITE: {
        "int": "INTEGER",
        "bigint": "INTEGER",
        "bool": "INTEGER",
        "text": "TEXT",
        "enum": "TEXT",
        "varchar": "TEXT",
        "decimal": "NUMERIC",
        "date": "TEXT",
        "timestamp": "TEXT",
    },
    POSTGRES: {
        "int": "INTEGER",
        "bigint": "BIGINT",
        "bool": "BOOLEAN",
        "text": "TEXT",
        "enum": "TEXT",
        "varchar": "VARCHAR*",
        "decimal": "NUMERIC*",
        "date": "DATE",
        "timestamp": "TIMESTAMP",
    },
    MYSQL: {
        "int": "INT",
        "bigint": "BIGINT",
        "bool": "TINYINT(1)",
        "text": "TEXT",
        "varchar": "VARCHAR*",
        "decimal": "DECIMAL*",
        "date": "DATE",
        "timestamp": "DATETIME",
    },
}


def quote(name: str, dialect: str) -> str:
    return f"`{name}`" if dialect == MYSQL else f'"{name}"'


def quoted_words(schema_type: str) -> str:
    """The words of an enum as SQL writes them."""
    return ", ".join([f"'{word}'" for word in enum_words(schema_type)])


def type_name(schema_type: str, dialect: str) -> str:
    if dialect == MYSQL and enum_words(schema_type):
        return f"ENUM({quoted_words(schema_type)})"
    base, bracket, rest = schema_type.partition("(")
    return TYPE_NAMES[dialect][base].replace("*", bracket + rest)


def default_value(column: Column, dialect: str) -> str:
    if column.default == "true":
        return "TRUE" if dialect == POSTGRES else "1"
    if column.default == "false":
        return "FALSE" if dialect == POSTGRES else "0"
    return column.default
