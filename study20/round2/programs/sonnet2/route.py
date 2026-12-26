import heapq
import sys
from collections import defaultdict


def shortest(graph, start, goal):
    if start not in graph or goal not in graph:
        return None
    # ordering by (minutes, stops, path) gives the required tie breaks
    queue = [(0, 1, [start])]
    done = set()
    while queue:
        cost, stops, path = heapq.heappop(queue)
        node = path[-1]
        if node == goal:
            return cost, path
        if node in done:
            continue
        done.add(node)
        for neighbour, minutes in graph[node]:
            if neighbour not in done:
                heapq.heappush(queue, (cost + minutes, stops + 1, path + [neighbour]))
    return None


def main():
    graph = defaultdict(list)
    questions = []
    for line in sys.stdin:
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "?":
            questions.append((parts[1], parts[2]))
        else:
            a, b, minutes = parts[0], parts[1], int(parts[2])
            graph[a].append((b, minutes))
            graph[b].append((a, minutes))

    for start, goal in questions:
        result = shortest(graph, start, goal)
        if result is None:
            print("unreachable")
        else:
            cost, path = result
            print(cost, *path)


if __name__ == "__main__":
    main()
