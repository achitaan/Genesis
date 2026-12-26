"""The grid, csv and json forms of an area."""
from address import COLUMNS, Area, cell_of_key
from calculate import value_at
from document import Document
from values import NUMBER, Value, show


def entry(document: Document, values: dict[int, Value], key: int,
          formulas: bool) -> str:
    if formulas:
        return document.cells.get(key, "")
    return show(value_at(values, key), document.decimals_of(key % 100))


def grid(document: Document, values: dict[int, Value], area: Area,
         formulas: bool) -> str:
    rows = list(range(area.top, area.bottom + 1))
    columns: list[list[str]] = []
    label_width = len(str(area.bottom))
    columns.append([""] + [str(row).ljust(label_width) for row in rows])
    for column in range(area.left, area.right + 1):
        texts: list[str] = [COLUMNS[column - 1]]
        right: list[bool] = [False]
        for row in rows:
            key = row * 100 + column
            texts.append(entry(document, values, key, formulas))
            right.append(not formulas and value_at(values, key).kind == NUMBER)
        width = max([len(text) for text in texts])
        padded: list[str] = []
        for index in range(len(texts)):
            if right[index]:
                padded.append(texts[index].rjust(width))
            else:
                padded.append(texts[index].ljust(width))
        columns.append(padded)
    columns[0][0] = " " * label_width
    result = ""
    for index in range(len(rows) + 1):
        line = "  ".join([column_texts[index] for column_texts in columns])
        result += line.rstrip(" ") + "\n"
    return result


def csv_field(text: str) -> str:
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def csv(document: Document, values: dict[int, Value], area: Area,
        formulas: bool) -> str:
    result = ""
    for row in range(area.top, area.bottom + 1):
        fields: list[str] = []
        for column in range(area.left, area.right + 1):
            fields.append(csv_field(entry(document, values, row * 100 + column, formulas)))
        result += ",".join(fields) + "\n"
    return result


def json_string(text: str) -> str:
    result = '"'
    for char in text:
        if char == '"' or char == "\\":
            result += "\\" + char
        elif char == "\n":
            result += "\\n"
        elif char == "\r":
            result += "\\r"
        elif char == "\t":
            result += "\\t"
        elif char == "\b":
            result += "\\b"
        elif char == "\f":
            result += "\\f"
        elif ord(char) < 32:
            code = ord(char)
            result += "\\u00" + "0123456789abcdef"[code // 16] + "0123456789abcdef"[code % 16]
        else:
            result += char
    return result + '"'


def json(document: Document, values: dict[int, Value], area: Area) -> str:
    elements: list[str] = []
    for key in sorted(document.cells.keys()):
        cell = cell_of_key(key)
        if not area.contains(cell.column, cell.row):
            continue
        members = [
            '    "cell": ' + json_string(cell.name()),
            '    "content": ' + json_string(document.cells[key]),
            '    "value": ' + json_string(entry(document, values, key, False)),
        ]
        elements.append("  {\n" + ",\n".join(members) + "\n  }")
    if len(elements) == 0:
        return "[]\n"
    return "[\n" + ",\n".join(elements) + "\n]\n"
