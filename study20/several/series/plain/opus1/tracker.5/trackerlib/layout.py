"""Shapes of output that several reports share: json and tables."""
import json


def as_json(value):
    return json.dumps(value, indent=2, ensure_ascii=False)


def or_none(text):
    return text if text != "" else "none"


def table(rows):
    """Lines with the cells of each row in columns, the last one not padded."""
    last = len(rows[0]) - 1
    widths = [max([len(row[column]) for row in rows]) for column in range(last)]
    lines = []
    for row in rows:
        cells = [row[column].ljust(widths[column]) for column in range(last)]
        cells.append(row[last])
        lines.append("  ".join(cells))
    return lines
