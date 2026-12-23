#!/usr/bin/env python3
"""Turn a picture of # and . cells into a nonogram puzzle with clues."""
import sys

CELL_WIDTH = 3


def clue(cells):
    runs = [len(run) for run in "".join(cells).split(".") if run]
    return runs or [0]


def main():
    picture = [line.strip() for line in sys.stdin.read().splitlines() if line.strip()]
    row_clues = [" ".join(map(str, clue(row))) for row in picture]
    column_clues = [clue(column) for column in zip(*picture)]

    margin = max(map(len, row_clues))
    height = max(map(len, column_clues))

    for level in range(height):
        cells = []
        for numbers in column_clues:
            offset = level - (height - len(numbers))  # bottom-aligned
            text = str(numbers[offset]) if offset >= 0 else ""
            cells.append(text.rjust(CELL_WIDTH))
        print(" " * margin + " |" + "".join(cells))

    for text, row in zip(row_clues, picture):
        print(text.rjust(margin) + " |" + "".join(c.rjust(CELL_WIDTH) for c in row))


if __name__ == "__main__":
    main()
