"""The formats in which `calc` shows an area."""

import json

from calculation import Results
from places import Area, Cell, cell_name, column_letter
from values import NUMBER

COLUMN_GAP = "  "


def _entry(results: Results, cell: Cell, formulas: bool) -> str:
    if formulas:
        return results.document.contents.get(cell, "")
    return results.shown(cell)


def _is_right_aligned(results: Results, cell: Cell, formulas: bool) -> bool:
    return not formulas and results.value(cell).kind == NUMBER


def format_grid(results: Results, area: Area, formulas: bool) -> list[str]:
    rows = range(area.top, area.bottom + 1)
    columns = range(area.left, area.right + 1)
    number_width = len(str(area.bottom))
    heading = [" " * number_width]
    widths: list[int] = []
    for column in columns:
        width = 1
        for row in rows:
            width = max(width, len(_entry(results, (row, column), formulas)))
        widths.append(width)
        heading.append(column_letter(column).ljust(width))
    lines = [COLUMN_GAP.join(heading).rstrip(" ")]
    for row in rows:
        number = str(row)
        parts = [number.ljust(number_width) if formulas else number.rjust(number_width)]
        for column in columns:
            entry = _entry(results, (row, column), formulas)
            width = widths[column - area.left]
            if _is_right_aligned(results, (row, column), formulas):
                parts.append(entry.rjust(width))
            else:
                parts.append(entry.ljust(width))
        lines.append(COLUMN_GAP.join(parts).rstrip(" "))
    return lines


def _csv_field(text: str) -> str:
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def format_csv(results: Results, area: Area, formulas: bool) -> list[str]:
    lines: list[str] = []
    for row in range(area.top, area.bottom + 1):
        fields: list[str] = []
        for column in range(area.left, area.right + 1):
            fields.append(_csv_field(_entry(results, (row, column), formulas)))
        lines.append(",".join(fields))
    return lines


def format_json(results: Results, area: Area) -> list[str]:
    items: list[dict[str, str]] = []
    for cell in area.cells():
        if cell in results.document.contents:
            items.append(
                {
                    "cell": cell_name(cell),
                    "content": results.document.contents[cell],
                    "value": results.shown(cell),
                }
            )
    return [json.dumps(items, indent=2, ensure_ascii=False)]
