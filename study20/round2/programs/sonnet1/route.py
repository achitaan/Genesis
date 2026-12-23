import heapq
import sys


def shortest(graph, start, goal):
    if start not in graph or goal not in graph:
        return None
    # Entries order by minutes, then stops, then the list of names.
    queue = [(0, 1, [start])]
    seen = set()
    while queue:
        cost, stops, path = heapq.heappop(queue)
        node = path[-1]
        if node == goal:
            return cost, path
        if node in seen:
            continue
        seen.add(node)
        for neighbour, weight in graph[node]:
            if neighbour not in seen:
                heapq.heappush(queue, (cost + weight, stops + 1, path + [neighbour]))
    return None


def main():
    graph = {}
    questions = []
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "?":
            questions.append((parts[1], parts[2]))
        else:
            a, b, weight = parts[0], parts[1], int(parts[2])
            graph.setdefault(a, []).append((b, weight))
            graph.setdefault(b, []).append((a, weight))

    for start, goal in questions:
        result = shortest(graph, start, goal)
        if result is None:
            print("unreachable")
        else:
            cost, path = result
            print(cost, *path)


if __name__ == "__main__":
    main()
