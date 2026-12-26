#!/usr/bin/env python3
"""Find and draw a shortest path from S to E in a grid read on stdin."""
import sys
from collections import deque


def shortest_path(grid, start, end):
    """Return the cells from start to end inclusive, or None."""
    previous = {start: None}
    queue = deque([start])
    while queue:
        cell = queue.popleft()
        if cell == end:
            path = []
            while cell is not None:
                path.append(cell)
                cell = previous[cell]
            return path[::-1]
        row, col = cell
        for r, c in ((row - 1, col), (row + 1, col), (row, col - 1), (row, col + 1)):
            if (
                0 <= r < len(grid)
                and 0 <= c < len(grid[r])
                and grid[r][c] != "#"
                and (r, c) not in previous
            ):
                previous[r, c] = cell
                queue.append((r, c))
    return None


def main():
    lines = sys.stdin.read().splitlines()
    rows, _ = map(int, lines[0].split())
    grid = [list(line) for line in lines[1 : rows + 1]]
    marks = {
        char: (r, c)
        for r, row in enumerate(grid)
        for c, char in enumerate(row)
        if char in "SE"
    }
    path = shortest_path(grid, marks["S"], marks["E"])
    if path is None:
        print("no path")
        return
    for r, c in path[1:-1]:
        grid[r][c] = "*"
    print(len(path) - 1)
    for row in grid:
        print("".join(row))


if __name__ == "__main__":
    main()
