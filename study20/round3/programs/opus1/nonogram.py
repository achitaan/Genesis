"""Print a picture as a nonogram with its row and column clues."""

import sys


def clue(cells):
    """Return the lengths of the filled runs, or [0] if there are none."""
    return [len(run) for run in "".join(cells).split(".") if run] or [0]


def main():
    rows = sys.stdin.read().split()
    row_clues = [" ".join(map(str, clue(row))) for row in rows]
    column_clues = [clue(column) for column in zip(*rows)]

    width = max(map(len, row_clues))
    height = max(map(len, column_clues))

    # Pad the column clues at the top so that they are bottom-aligned.
    padded = [[""] * (height - len(c)) + c for c in column_clues]
    for numbers in zip(*padded):
        print(" " * width + " |" + "".join(f"{n:>3}" for n in numbers))

    for text, row in zip(row_clues, rows):
        print(f"{text:>{width}} |" + "".join(f"{cell:>3}" for cell in row))


if __name__ == "__main__":
    main()
