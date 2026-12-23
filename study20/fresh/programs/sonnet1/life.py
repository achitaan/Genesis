#!/usr/bin/env python3
"""Run Conway's game of life on a bounded grid."""
import sys
from collections import Counter


def step(alive, rows, cols):
    neighbours = Counter(
        (r + dr, c + dc)
        for r, c in alive
        for dr in (-1, 0, 1)
        for dc in (-1, 0, 1)
        if (dr or dc) and 0 <= r + dr < rows and 0 <= c + dc < cols
    )
    return {cell for cell, n in neighbours.items()
            if n == 3 or (n == 2 and cell in alive)}


def main():
    lines = sys.stdin.read().split()
    steps, grid = int(lines[0]), lines[1:]
    rows = len(grid)
    cols = len(grid[0]) if grid else 0
    alive = {(r, c) for r, row in enumerate(grid)
             for c, ch in enumerate(row) if ch == "#"}

    # The board is finite, so it eventually repeats; skip whole cycles.
    seen = {}
    done = 0
    while done < steps:
        key = frozenset(alive)
        if key in seen:
            remaining = (steps - done) % (done - seen[key])
            for _ in range(remaining):
                alive = step(alive, rows, cols)
            break
        seen[key] = done
        alive = step(alive, rows, cols)
        done += 1

    for r in range(rows):
        print("".join("#" if (r, c) in alive else "." for c in range(cols)))
    print("alive", len(alive))


if __name__ == "__main__":
    main()
