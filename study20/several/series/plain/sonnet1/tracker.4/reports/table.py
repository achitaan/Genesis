"""Lays out rows in columns that are set to the left."""

COLUMN_GAP = "  "


def table(rows: list[list[str]]) -> list[str]:
    """A line per row; each column but the last as wide as its longest entry."""
    last = len(rows[0]) - 1
    widths = [max([len(row[column]) for row in rows]) for column in range(last)]
    lines: list[str] = []
    for row in rows:
        parts = [row[column].ljust(widths[column]) for column in range(last)]
        parts.append(row[last])
        lines.append(COLUMN_GAP.join(parts))
    return lines
