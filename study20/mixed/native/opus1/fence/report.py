"""A report as text, csv or json.

Each command builds its rows of fields once; the text lines are its own.
"""

TEXT = "text"
CSV = "csv"
JSON = "json"
FORMATS = [TEXT, CSV, JSON]


class Field:
    """One value: how it is written in csv and in json."""

    def __init__(self, csv: str, json: str) -> None:
        self.csv = csv
        self.json = json


def string_field(value: str) -> Field:
    return Field(value, '"' + value + '"')


def number_field(value: int) -> Field:
    return Field(str(value), str(value))


def flag_field(value: bool) -> Field:
    return Field("yes", "true") if value else Field("no", "false")


def list_field(values: list[int]) -> Field:
    texts = [str(value) for value in values]
    return Field(" ".join(texts), "[" + ",".join(texts) + "]")


class Report:
    def __init__(self, style: str, keys: list[str]) -> None:
        self.style = style
        self.keys = keys
        self.lines: list[str] = []
        if style == CSV:
            self.lines.append(",".join(keys))

    def add(self, text: str, fields: list[Field]) -> None:
        """One entry; the fields are in the order of the keys."""
        if self.style == TEXT:
            self.lines.append(text)
        elif self.style == CSV:
            self.lines.append(",".join([field.csv for field in fields]))
        else:
            pairs: list[str] = []
            for index, field in enumerate(fields):
                pairs.append('"' + self.keys[index] + '":' + field.json)
            self.lines.append("{" + ",".join(pairs) + "}")

    def finish(self, text: str) -> str:
        """Adds the last line, which only the text format has, and returns the report."""
        if self.style == TEXT:
            self.lines.append(text)
        return "".join([line + "\n" for line in self.lines])
