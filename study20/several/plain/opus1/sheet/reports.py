"""Shows an area of the results as a grid, csv or json."""

import json

from addresses import COLUMNS, Cell


def _entry(results, cell, formulas):
    return results.content(cell) if formulas else results.shown(cell)


def _grid(results, area, formulas):
    """Columns of pairs: a text and whether it is set to the right."""
    columns = [[("", False), *((str(row), not formulas) for row in area.rows)]]
    for column in area.columns:
        entries = [(COLUMNS[column], False)]
        for row in area.rows:
            cell = Cell(row, column)
            to_right = not formulas and results.is_number(cell)
            entries.append((_entry(results, cell, formulas), to_right))
        columns.append(entries)
    padded = [_pad(entries) for entries in columns]
    return ["  ".join(line).rstrip(" ") for line in zip(*padded)]


def _pad(entries):
    width = max(len(text) for text, _ in entries)
    return [
        text.rjust(width) if to_right else text.ljust(width)
        for text, to_right in entries
    ]


def _csv(results, area, formulas):
    return [
        ",".join(
            _csv_field(_entry(results, Cell(row, column), formulas))
            for column in area.columns
        )
        for row in area.rows
    ]


def _csv_field(text):
    if "," in text or '"' in text:
        return '"' + text.replace('"', '""') + '"'
    return text


def _json(results, area, formulas):
    """Always has both contents and values."""
    data = [
        {
            "cell": str(cell),
            "content": results.content(cell),
            "value": results.shown(cell),
        }
        for cell in area.cells()
        if results.content(cell)
    ]
    return json.dumps(data, indent=2, ensure_ascii=False).split("\n")


FORMATS = {"grid": _grid, "csv": _csv, "json": _json}


def report_lines(results, area, form, formulas):
    return FORMATS[form](results, area, formulas)


def cell_line(results, cell):
    if not results.content(cell):
        return f"{cell} empty"
    return f"{cell} = {results.shown(cell)}"
