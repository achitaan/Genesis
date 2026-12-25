"""What differs between the SQL of the databases."""

TYPE_NAMES = {
    "sqlite": {"int": "INTEGER", "bigint": "INTEGER", "bool": "INTEGER", "text": "TEXT",
               "varchar": "TEXT", "decimal": "NUMERIC", "date": "TEXT", "timestamp": "TEXT",
               "enum": "TEXT"},
    "postgres": {"int": "INTEGER", "bigint": "BIGINT", "bool": "BOOLEAN", "text": "TEXT",
                 "varchar": "VARCHAR", "decimal": "NUMERIC", "date": "DATE",
                 "timestamp": "TIMESTAMP", "enum": "TEXT"},
    "mysql": {"int": "INT", "bigint": "BIGINT", "bool": "TINYINT(1)", "text": "TEXT",
              "varchar": "VARCHAR", "decimal": "DECIMAL", "date": "DATE",
              "timestamp": "DATETIME", "enum": "ENUM"},
}


def quote(dialect, name):
    mark = "`" if dialect == "mysql" else '"'
    return mark + name + mark


def word_list(words):
    """The words of an enum as SQL writes them: `('new', 'paid')`."""
    return "(" + ", ".join(["'" + word + "'" for word in words]) + ")"


def type_name(dialect, ctype):
    name = TYPE_NAMES[dialect][ctype.base]
    if dialect == "mysql" and ctype.base == "enum":
        return name + word_list(ctype.words)
    if dialect != "sqlite":
        if ctype.base == "varchar":
            return name + "(" + str(ctype.size) + ")"
        if ctype.base == "decimal":
            return name + "(" + str(ctype.size) + "," + str(ctype.scale) + ")"
    return name


def value_text(dialect, value):
    if value == "true":
        return "TRUE" if dialect == "postgres" else "1"
    if value == "false":
        return "FALSE" if dialect == "postgres" else "0"
    return value
