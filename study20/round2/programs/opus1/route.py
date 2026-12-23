import heapq
import sys
from collections import defaultdict


def find_route(roads, start, goal):
    """Return (minutes, path) of the best route, or None."""
    if start not in roads or goal not in roads:
        return None
    # Heap order is the preference order: minutes, stops, names.
    queue = [(0, 1, (start,))]
    done = set()
    while queue:
        minutes, stops, path = heapq.heappop(queue)
        place = path[-1]
        if place == goal:
            return minutes, path
        if place in done:
            continue
        done.add(place)
        for neighbour, cost in roads[place]:
            if neighbour not in done:
                heapq.heappush(
                    queue, (minutes + cost, stops + 1, path + (neighbour,))
                )
    return None


def main():
    roads = defaultdict(list)
    questions = []
    for line in sys.stdin:
        fields = line.split()
        if not fields:
            continue
        if fields[0] == "?":
            questions.append((fields[1], fields[2]))
        else:
            a, b, minutes = fields
            roads[a].append((b, int(minutes)))
            roads[b].append((a, int(minutes)))

    for start, goal in questions:
        route = find_route(roads, start, goal)
        if route is None:
            print("unreachable")
        else:
            minutes, path = route
            print(minutes, *path)


if __name__ == "__main__":
    main()
