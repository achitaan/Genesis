"""Tables of numbers as aligned text or CSV."""


def text_table(headings, rows):
    grid = [headings] + [list(map(str, row)) for row in rows]
    widths = [max(map(len, column)) for column in zip(*grid)]
    return [" ".join(cell.rjust(width) for cell, width in zip(row, widths))
            for row in grid]


def csv_table(headings, rows):
    return [",".join(map(str, row)) for row in [headings, *rows]]


FORMATS = {"text": text_table, "csv": csv_table}
