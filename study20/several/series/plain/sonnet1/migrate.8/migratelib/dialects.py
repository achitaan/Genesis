"""What differs between the SQL of the databases."""

TYPE_NAMES = {
    "sqlite": {"int": "INTEGER", "bigint": "INTEGER", "bool": "INTEGER", "text": "TEXT",
               "varchar": "TEXT", "decimal": "NUMERIC", "date": "TEXT", "timestamp": "TEXT"},
    "postgres": {"int": "INTEGER", "bigint": "BIGINT", "bool": "BOOLEAN", "text": "TEXT",
                 "varchar": "VARCHAR", "decimal": "NUMERIC", "date": "DATE",
                 "timestamp": "TIMESTAMP"},
    "mysql": {"int": "INT", "bigint": "BIGINT", "bool": "TINYINT(1)", "text": "TEXT",
              "varchar": "VARCHAR", "decimal": "DECIMAL", "date": "DATE",
              "timestamp": "DATETIME"},
}


def quote(dialect, name):
    mark = "`" if dialect == "mysql" else '"'
    return mark + name + mark


def word_list(words):
    """`'new', 'paid'`, the words of an enum in SQL."""
    return ", ".join(["'" + word + "'" for word in words])


def type_name(dialect, ctype):
    if ctype.base == "enum":
        return "ENUM(" + word_list(ctype.words) + ")" if dialect == "mysql" else "TEXT"
    name = TYPE_NAMES[dialect][ctype.base]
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
