"""Print a picture as a nonogram with its row and column clues."""
import sys


def clue(cells):
    """Return the lengths of the filled runs as strings, or ["0"] if none."""
    runs = "".join(cells).replace(".", " ").split()
    return [str(len(run)) for run in runs] or ["0"]


def format_line(label, width, cells):
    return f"{label:>{width}} |" + "".join(f"{cell:>3}" for cell in cells)


def main():
    rows = [line.strip() for line in sys.stdin if line.strip()]
    row_clues = [" ".join(clue(row)) for row in rows]
    column_clues = [clue(column) for column in zip(*rows)]

    width = max(map(len, row_clues))
    height = max(map(len, column_clues))

    # Pad each column clue at the top so that the numbers sit at the bottom.
    padded = [[""] * (height - len(c)) + c for c in column_clues]
    for numbers in zip(*padded):
        print(format_line("", width, numbers))
    for label, row in zip(row_clues, rows):
        print(format_line(label, width, row))


if __name__ == "__main__":
    main()
