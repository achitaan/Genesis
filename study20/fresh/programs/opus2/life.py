"""Run Conway's game of life on a bounded grid read from stdin."""

import sys
from collections import Counter


def step(alive, rows, cols):
    neighbours = Counter(
        (r + dr, c + dc)
        for r, c in alive
        for dr in (-1, 0, 1)
        for dc in (-1, 0, 1)
        if dr or dc
    )
    return {
        (r, c)
        for (r, c), count in neighbours.items()
        if 0 <= r < rows
        and 0 <= c < cols
        and (count == 3 or (count == 2 and (r, c) in alive))
    }


def main():
    steps, *grid = sys.stdin.read().split()
    rows = len(grid)
    cols = len(grid[0]) if grid else 0
    alive = {
        (r, c) for r, row in enumerate(grid) for c, cell in enumerate(row) if cell == "#"
    }
    for _ in range(int(steps)):
        alive = step(alive, rows, cols)
    for r in range(rows):
        print("".join("#" if (r, c) in alive else "." for c in range(cols)))
    print("alive", len(alive))


if __name__ == "__main__":
    main()
