#!/usr/bin/env python3
"""Find a shortest path from S to E on a grid."""
import sys
from collections import deque


def shortest_path(grid, start, end):
    """Return the cells from start to end inclusive, or None."""
    parents = {start: None}
    queue = deque([start])
    while queue:
        cell = queue.popleft()
        if cell == end:
            path = []
            while cell is not None:
                path.append(cell)
                cell = parents[cell]
            return path[::-1]
        r, c = cell
        for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if (0 <= nr < len(grid) and 0 <= nc < len(grid[nr])
                    and grid[nr][nc] != "#" and (nr, nc) not in parents):
                parents[nr, nc] = cell
                queue.append((nr, nc))
    return None


def main():
    lines = sys.stdin.read().split("\n")
    rows = int(lines[0].split()[0])
    grid = [list(line.rstrip("\r")) for line in lines[1:rows + 1]]
    marks = {ch: (r, c) for r, row in enumerate(grid)
             for c, ch in enumerate(row) if ch in "SE"}
    path = shortest_path(grid, marks["S"], marks["E"])
    if path is None:
        print("no path")
        return
    print(len(path) - 1)
    for r, c in path[1:-1]:
        grid[r][c] = "*"
    for row in grid:
        print("".join(row))


if __name__ == "__main__":
    main()
