#!/usr/bin/env python3
"""Run Conway's game of life on a bounded grid read from stdin."""
import sys
from collections import Counter


def step(alive, rows, cols):
    """Advance one generation; cells outside the rectangle stay dead."""
    neighbours = Counter(
        (r + dr, c + dc)
        for r, c in alive
        for dr in (-1, 0, 1)
        for dc in (-1, 0, 1)
        if (dr or dc) and 0 <= r + dr < rows and 0 <= c + dc < cols
    )
    return {
        cell
        for cell, count in neighbours.items()
        if count == 3 or (count == 2 and cell in alive)
    }


def main():
    steps, *grid = sys.stdin.read().split()
    rows = len(grid)
    cols = len(grid[0]) if grid else 0
    alive = {
        (r, c)
        for r, line in enumerate(grid)
        for c, char in enumerate(line)
        if char == "#"
    }
    for _ in range(int(steps)):
        updated = step(alive, rows, cols)
        if updated == alive:
            break
        alive = updated
    for r in range(rows):
        print("".join("#" if (r, c) in alive else "." for c in range(cols)))
    print("alive", len(alive))


if __name__ == "__main__":
    main()
