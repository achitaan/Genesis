"""Rows of text laid out in columns."""


def columns(rows: list[list[str]]) -> str:
    """Two spaces between columns, set to the left; the last one is not padded."""
    widths = [max([len(row[column]) for row in rows]) for column in range(len(rows[0]) - 1)]
    text = ""
    for row in rows:
        cells = [row[column].ljust(width) for column, width in enumerate(widths)]
        cells.append(row[-1])
        text += "  ".join(cells) + "\n"
    return text
