"""Columns separated by two spaces and set to the left."""


def columns(rows: list[list[str]]) -> str:
    """One line per row; the last column is not padded."""
    last = len(rows[0]) - 1
    widths = [max([len(row[column]) for row in rows]) for column in range(last)]
    text = ""
    for row in rows:
        cells = [row[column].ljust(widths[column]) for column in range(last)]
        cells.append(row[last])
        text += "  ".join(cells) + "\n"
    return text
