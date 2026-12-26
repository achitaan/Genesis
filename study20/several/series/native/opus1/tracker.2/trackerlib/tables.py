"""Laying out rows of cells in columns."""


def table(rows):
    """One line per row: all columns but the last are as wide as their longest cell."""
    last = len(rows[0]) - 1
    widths = [max([len(row[column]) for row in rows]) for column in range(last)]
    lines = []
    for row in rows:
        cells = [row[column].ljust(widths[column]) for column in range(last)]
        cells.append(row[last])
        lines.append("  ".join(cells))
    return lines
