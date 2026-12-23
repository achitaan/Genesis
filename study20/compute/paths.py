"""Shortest paths on a generated grid with a heap."""
import heapq

W = 300
INF = 10**18


def cost(x, y):
    return (x * 7919 + y * 104729) % 97 + 1


def solve():
    dist = {(0, 0): 0}
    heap = [(0, 0, 0)]
    done = set()
    while heap:
        d, x, y = heapq.heappop(heap)
        if (x, y) in done:
            continue
        done.add((x, y))
        for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1)):
            u, v = x + dx, y + dy
            if 0 <= u < W and 0 <= v < W:
                e = d + cost(u, v)
                if e < dist.get((u, v), INF):
                    dist[(u, v)] = e
                    heapq.heappush(heap, (e, u, v))
    return dist.get((W - 1, W - 1), -1), len(done)


print(*solve())
