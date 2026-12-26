"""How the three databases write names, types and values."""


class Dialect:
    def __init__(self, name: str):
        self.name = name

    def quote(self, name: str) -> str:
        if self.name == "mysql":
            return "`" + name + "`"
        return '"' + name + '"'

    def quote_list(self, names: list[str]) -> str:
        return ", ".join([self.quote(name) for name in names])

    def type_name(self, kind: str) -> str:
        sized = kind.startswith("varchar")
        exact = kind.startswith("decimal")
        if self.name == "sqlite":
            if kind in ["int", "bigint", "bool"]:
                return "INTEGER"
            return "NUMERIC" if exact else "TEXT"
        mysql = self.name == "mysql"
        if sized:
            return "VARCHAR" + kind[7:]
        if exact:
            return ("DECIMAL" if mysql else "NUMERIC") + kind[7:]
        if kind == "int":
            return "INT" if mysql else "INTEGER"
        if kind == "bool":
            return "TINYINT(1)" if mysql else "BOOLEAN"
        if kind == "timestamp" and mysql:
            return "DATETIME"
        return kind.upper()

    def value(self, value: str) -> str:
        if value != "true" and value != "false":
            return value
        if self.name == "postgres":
            return value.upper()
        return "1" if value == "true" else "0"
