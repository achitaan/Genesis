import heapq
import os
import sys


def common_prefix(words):
    """Longest prefix shared by two different words, alphabetically first."""
    ordered = sorted(words)
    best = ""
    # the longest shared prefix always occurs between sorted neighbours
    for a, b in zip(ordered, ordered[1:]):
        prefix = os.path.commonprefix([a, b])
        if len(prefix) > len(best):
            best = prefix
    return best or "-"


def main():
    weights = {}
    for line in sys.stdin:
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "add":
            word = parts[1]
            weights[word] = weights.get(word, 0) + int(parts[2])
        elif parts[0] == "find":
            prefix, k = parts[1], int(parts[2])
            matches = (w for w in weights if w.startswith(prefix))
            top = heapq.nsmallest(k, matches, key=lambda w: (-weights[w], w))
            print(" ".join(top) or "-")
        elif parts[0] == "common":
            print(common_prefix(weights))


if __name__ == "__main__":
    main()
