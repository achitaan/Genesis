"""How names, types and values are written in the three dialects."""

from schema.words import enum_words

SIMPLE_TYPES: dict[str, dict[str, str]] = {
    "sqlite": {
        "int": "INTEGER", "bigint": "INTEGER", "bool": "INTEGER",
        "text": "TEXT", "date": "TEXT", "timestamp": "TEXT",
    },
    "postgres": {
        "int": "INTEGER", "bigint": "BIGINT", "bool": "BOOLEAN",
        "text": "TEXT", "date": "DATE", "timestamp": "TIMESTAMP",
    },
    "mysql": {
        "int": "INT", "bigint": "BIGINT", "bool": "TINYINT(1)",
        "text": "TEXT", "date": "DATE", "timestamp": "DATETIME",
    },
}


def quote(name: str, dialect: str) -> str:
    if dialect == "mysql":
        return "`" + name + "`"
    return '"' + name + '"'


def quote_list(names: list[str], dialect: str) -> str:
    return "(" + ", ".join([quote(name, dialect) for name in names]) + ")"


def word_list(words: list[str]) -> str:
    """The words of an enum as texts of SQL, in parentheses."""
    return "(" + ", ".join(["'" + word + "'" for word in words]) + ")"


def sql_type(type_name: str, dialect: str) -> str:
    words = enum_words(type_name)
    if words:
        return "ENUM" + word_list(words) if dialect == "mysql" else "TEXT"
    opening = type_name.find("(")
    if opening < 0:
        return SIMPLE_TYPES[dialect][type_name]
    sizes = type_name[opening:]
    if type_name.startswith("varchar"):
        return "TEXT" if dialect == "sqlite" else "VARCHAR" + sizes
    if dialect == "sqlite":
        return "NUMERIC"
    return ("NUMERIC" if dialect == "postgres" else "DECIMAL") + sizes


def sql_value(value: str, dialect: str) -> str:
    if value == "true":
        return "TRUE" if dialect == "postgres" else "1"
    if value == "false":
        return "FALSE" if dialect == "postgres" else "0"
    return value
