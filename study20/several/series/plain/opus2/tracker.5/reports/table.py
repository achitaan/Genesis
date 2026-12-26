"""Lays out tables of plain text."""


def table_lines(rows: list[list[str]]) -> list[str]:
    """The rows, headings included, with columns set to the left.

    Every column but the last is as wide as its longest entry.
    """
    last = len(rows[0]) - 1
    widths = [max([len(row[column]) for row in rows]) for column in range(last)]
    lines: list[str] = []
    for row in rows:
        cells = [row[column].ljust(widths[column]) for column in range(last)]
        cells.append(row[last])
        lines.append("  ".join(cells))
    return lines
