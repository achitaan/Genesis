"""Find a shortest path from S to E in a grid read from stdin."""

import sys
from collections import deque


def find(grid, target):
    for r, row in enumerate(grid):
        for c, cell in enumerate(row):
            if cell == target:
                return r, c
    raise ValueError(f"grid has no {target}")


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
        r, c = cell
        for neighbour in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            nr, nc = neighbour
            if (
                0 <= nr < len(grid)
                and 0 <= nc < len(grid[nr])
                and grid[nr][nc] != "#"
                and neighbour not in previous
            ):
                previous[neighbour] = cell
                queue.append(neighbour)
    return None


def main():
    lines = sys.stdin.read().splitlines()
    rows = int(lines[0].split()[0])
    grid = [list(line.strip()) for line in lines[1 : rows + 1]]
    path = shortest_path(grid, find(grid, "S"), find(grid, "E"))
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
