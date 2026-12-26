"""Ways to print an area: each view gets a Table and returns lines."""

import json
from dataclasses import dataclass

from refs import COLUMNS


@dataclass
class Entry:
    cell: object
    content: str      # as written in the file, "" for an empty cell
    value: str        # as shown
    right: bool       # numbers stand on the right


@dataclass
class Table:
    rows: list             # rows of Entry
    formulas: bool = False

    def text(self, entry):
        return entry.content if self.formulas else entry.value

    def headings(self):
        return [COLUMNS[entry.cell.column] for entry in self.rows[0]]


def grid(table):
    lines = [[""] + table.headings()]
    lines += [[str(row[0].cell.row)] + [table.text(entry) for entry in row] for row in table.rows]
    widths = [max(len(line[i]) for line in lines) for i in range(len(lines[0]))]
    result = ["  ".join(text.ljust(width) for text, width in zip(lines[0], widths)).rstrip()]
    for line, row in zip(lines[1:], table.rows):
        parts = [line[0].ljust(widths[0])]
        for text, width, entry in zip(line[1:], widths[1:], row):
            right = entry.right and not table.formulas
            parts.append(text.rjust(width) if right else text.ljust(width))
        result.append("  ".join(parts).rstrip())
    return result


def csv(table):
    def field(text):
        return '"' + text.replace('"', '""') + '"' if "," in text or '"' in text else text
    return [",".join(field(table.text(entry)) for entry in row) for row in table.rows]


def json_list(table):
    data = [{"cell": str(entry.cell), "content": entry.content, "value": entry.value}
            for row in table.rows for entry in row if entry.content]
    return json.dumps(data, indent=2).split("\n")


VIEWS = {"grid": grid, "csv": csv, "json": json_list}
