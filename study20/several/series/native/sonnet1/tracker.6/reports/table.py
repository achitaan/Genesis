"""Columns set to the left and separated by two spaces."""

COLUMN_GAP = "  "


def table(rows: list[list[str]]) -> list[str]:
    """A line for each row; all rows are equally long and the first is the heading."""
    last = len(rows[0]) - 1
    widths = [max([len(row[column]) for row in rows]) for column in range(last)]
    lines: list[str] = []
    for row in rows:
        parts = [row[column].ljust(widths[column]) for column in range(last)]
        parts.append(row[last])
        lines.append(COLUMN_GAP.join(parts))
    return lines
