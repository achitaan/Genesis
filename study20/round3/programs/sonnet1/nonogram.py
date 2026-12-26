#!/usr/bin/env python3
"""Turn a picture of '#' and '.' into a nonogram puzzle with clues."""
import sys


def clue(cells):
    runs = [len(run) for run in "".join(cells).split(".") if run]
    return runs or [0]


def main():
    picture = [line.strip() for line in sys.stdin.read().splitlines() if line.strip()]
    row_clues = [" ".join(map(str, clue(row))) for row in picture]
    column_clues = [clue(column) for column in zip(*picture)]
    margin = max(map(len, row_clues))
    height = max(map(len, column_clues))

    # Bottom-align the column clues by padding them at the top.
    padded = [[""] * (height - len(c)) + c for c in column_clues]
    for level in zip(*padded):
        print(" " * margin + " |" + "".join(f"{n:>3}" for n in level))
    for text, row in zip(row_clues, picture):
        print(f"{text:>{margin}} |" + "".join(f"{cell:>3}" for cell in row))


if __name__ == "__main__":
    main()
