import heapq
import sys
from collections import defaultdict


def find_route(roads, start, goal):
    """Return (minutes, path) of the best route, or None if there is none."""
    if start not in roads or goal not in roads:
        return None
    # Heap order is the preference order: minutes, stops, then names.
    queue = [(0, 1, [start])]
    visited = set()
    while queue:
        minutes, stops, path = heapq.heappop(queue)
        place = path[-1]
        if place == goal:
            return minutes, path
        if place in visited:
            continue
        visited.add(place)
        for neighbour, cost in roads[place]:
            if neighbour not in visited:
                entry = (minutes + cost, stops + 1, path + [neighbour])
                heapq.heappush(queue, entry)
    return None


def main():
    roads = defaultdict(list)
    questions = []
    for line in sys.stdin:
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "?":
            questions.append((parts[1], parts[2]))
        else:
            a, b, minutes = parts[0], parts[1], int(parts[2])
            roads[a].append((b, minutes))
            roads[b].append((a, minutes))

    for start, goal in questions:
        route = find_route(roads, start, goal)
        if route is None:
            print("unreachable")
        else:
            minutes, path = route
            print(minutes, *path)


if __name__ == "__main__":
    main()
