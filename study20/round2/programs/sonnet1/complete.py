import os
import sys
from collections import Counter


def common_prefix(words):
    """Longest prefix of two different words, alphabetically first on ties."""
    ordered = sorted(words)
    # The longest shared prefix always occurs between neighbours in sorted order.
    prefixes = [os.path.commonprefix(pair) for pair in zip(ordered, ordered[1:])]
    return min(prefixes, key=lambda p: (-len(p), p), default="")


def main():
    weights = Counter()
    for line in sys.stdin.read().splitlines():
        parts = line.split()
        if not parts:
            continue
        command = parts[0]
        if command == "add":
            weights[parts[1]] += int(parts[2])
        elif command == "find":
            prefix, k = parts[1], int(parts[2])
            matches = [word for word in weights if word.startswith(prefix)]
            matches.sort(key=lambda word: (-weights[word], word))
            print(" ".join(matches[:k]) or "-")
        elif command == "common":
            print(common_prefix(weights) or "-")


if __name__ == "__main__":
    main()
