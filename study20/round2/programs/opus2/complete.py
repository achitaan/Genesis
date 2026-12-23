import sys
from collections import defaultdict
from os.path import commonprefix


def find(weights, prefix, limit):
    matches = [word for word in weights if word.startswith(prefix)]
    matches.sort(key=lambda word: (-weights[word], word))
    return matches[:limit]


def longest_common_prefix(words):
    """Longest prefix shared by two words, alphabetically first on ties."""
    # Words sharing the longest prefix are neighbours in sorted order.
    ordered = sorted(words)
    best = ""
    for pair in zip(ordered, ordered[1:]):
        prefix = commonprefix(pair)
        if len(prefix) > len(best):
            best = prefix
    return best


def main():
    weights = defaultdict(int)
    for line in sys.stdin:
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "add":
            weights[parts[1]] += int(parts[2])
        elif parts[0] == "find":
            print(" ".join(find(weights, parts[1], int(parts[2]))) or "-")
        elif parts[0] == "common":
            print(longest_common_prefix(weights) or "-")


if __name__ == "__main__":
    main()
